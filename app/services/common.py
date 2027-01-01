"""What every service module shares: the one by-id lookup, the user-row lock, the duplicate guard,
and the small checks and conversions the write functions all need.

Own data only. owned() is the only way any service reads a row by its id. It filters on the
person's user_id and, unless asked for a restore, on deleted_at IS NULL. An id that belongs to
someone else, a soft-deleted row and an id that does not exist all come back as None, and every
caller turns None into not_found(kind): the same dict, word for word, whichever it was.

One write at a time per person. lock_user() is the first statement of every write. On Postgres it
is SELECT ... FOR UPDATE on the user row. SQLite has no row locks, so there it is an UPDATE that
changes nothing: it takes SQLite's write lock, which the transaction holds until it ends. Either
way a second write for the same person waits until the first has committed, so two retries of the
same message run one after the other and the duplicate guard sees the first. It must come before
any read in the transaction: a SQLite connection that has already read cannot wait for the write
lock, and fails at once instead.

The write limit. check_write_limit() runs in every write right after lock_user, before any other
read or work. Every call through MCP or the web writes its call-log row before the service runs
(error_code "in_progress", completed afterwards), so this call's own row is already counted. The
rule: more than WRITE_LIMIT write rows started in the last WRITE_WINDOW_MINUTES, this call's own
row among them, is refused (count > WRITE_LIMIT), web and Claude together. Nothing is saved and the
error says how many minutes to wait. delete_account and set_claude_can are exempt: the person must
always be able to leave, and to turn Claude down. A call that reaches the services with no row of its own (a
direct service call, as in the tests) therefore gets one more allowed write than a call through MCP
or the web.

A call of several entries counts each of them (counted, COUNTED), in memory and on its row, but its limit is asked once (app/items.py). Refused by the rows for that limit it counts as 1 in both. A yes or a
no to a weigh-in that waits has YES_ROOM writes more, so the call that asked never shuts out its answer (room_for).

An import call (import_entries) is one write, whatever it carries. Its rows have their own cap, IMPORT_LIMIT
imported rows created in any IMPORT_WINDOW_HOURS, which app.services.imports checks.

The read throttle. check_read_limit() counts one read function's rows the same way (find_food: more
than READ_LIMIT in WRITE_WINDOW_MINUTES is too_many_reads). It takes no lock: a read writes nothing.

The read limit. check_reads() counts every read-level function's rows together, the same way: more than
READS_LIMIT in WRITE_WINDOW_MINUTES is too_many_reads. The MCP wrapper runs it before any read-level
function's work, in its own short session; find_food keeps its own READ_LIMIT as well. A conversation makes
a handful of reads, so READS_LIMIT is only ever reached by a loop.

The counts in memory (security part 2, D1 to D4). One Admission per app holds the call slots and the sliding windows.
The MCP wrapper and the web count each account's writes, and the wrapper its reads and find_food's own limit, in
those windows after the gate has found the account and before the call's row is started, so a call that never
reaches a service is counted too; the refusals keep the words above. The database counts in the services stay as
the floor after a restart, and leave out a suspended account's refused rows (D4).

The erase resets nothing (D5). The windows end only by time. account.purge carries the times of the imported rows and
feedback notes it erases into the Admission before its transaction commits (carry, dropped again by uncarry if the
commit fails), and the import and feedback caps count them with their own rows (carried).

The re-check under the lock (D6). A write that came through MCP or a web post carries what its door checked (Call,
Needs). lock_user() checks it again, after the look-up of the write's key and before its key row is made: a
suspended account, a delete started or a box taken back since the door raises AccountChanged, and nothing is written.

The duplicate guard. dedupe_key() is a SHA-256 of an entry's defining values, normalised.
find_duplicate() looks for a live entry of the same person with the same date and key, created in
the last DUPLICATE_MINUTES. A stored key is what an entry was written under: an import's keeps it
through an edit, and a set of foods can lose some of its foods. So the key finds the candidates, and for
a food, a weigh-in, a measurement and a cardio entry, the entry as it stands now decides (holds). It reads the
entry's own created_at, and runs for the web and for Claude alike.

A write's own key (contract idempotency.md). A caller may send a key with any write. The MCP wrapper and
the web run such a write through keyed(), which puts the call's claim in the context: the key, the
function's name, a fingerprint of what was sent, and the id of its write_key row once there is one.
lock_user() reads the claim. With the person's row held it looks for their row for that key, older than
KEY_HOURS counting as absent. A live row raises KeyKept: nothing else runs and the transaction rolls back.
No row: it writes one with an empty answer, in the write's own transaction, so the key is there if and
only if the write committed, and two sends at once cannot both pass. With no claim in the context
lock_user() does what it always did. Afterwards settle() keeps the first answer on the row, or deletes the
row of a refusal or a preview. A key sent again gets that answer back (keyed), key_reused when the call is
another one, and already_done when the first answer was not kept. A row with no answer yet is waited for, up
to ANSWER_WAIT, while it is younger than ANSWER_LOST: an older one is already_done at the first look, before
the work and the lock. A row whose answer is too large to keep is made that old at once (D10). Every read and delete of write_key names the person's id.

An entry's versions (contract edit-history.md). An edit keeps the row as it stood: keep_version() writes it to
fitness_revision, or to the kind's own history (OWN_HISTORY), in the edit's own transaction, before the row changes,
and drops the entry's versions beyond the newest VERSIONS_KEPT, of those an undo can read (UNDOABLE) and of the others. Every change moves the entry
to its next revision, which sets the time of the change (turn). put_back() is the one way back
(restore_entry with undo_edit, through newest_version and read_version). A version older than VERSION_DAYS is
never put back. Every read and delete of a version names the person's id. entry_changed() refuses a web
edit form drawn before the entry's last change.

Units (contract units.md). units_note() is the one question about units: a write that sent a weight in lb, or a
distance or speed in miles, while the person has not chosen that unit, carries it (R7). pair() widens a before and
an after in the shown unit.
"""

import hashlib
import json
import logging
import math
import re
import threading
import time
from collections import Counter, deque
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from functools import partial
from typing import NamedTuple

from sqlalchemy import Date, and_, case, delete, func, insert, or_, select, tuple_, update
from sqlalchemy.orm import Session

from app import db, details, fitness_store, formatting, measure_store, rules, short_list, thing_store, users, weight_store
from app.calllog import KEY_HOURS, REQUEST_ID, VERSION_DAYS
from app.fitness_store import ActivitySession as LiftSession, ActivitySet as LiftSet
from app.models import CALLERS, STATUSES, CallLog, Exercise, ExerciseAlias, User, WriteKey
from app.rules import as_sent, error, keep, quote, span, to_float
from migrations import guess_v1, things_v1
from migrations.notes_v1 import TABLES as NOTED_LATER

log = logging.getLogger("spotter.common")
GAINED_NOTES = (*NOTED_LATER, "day_fact")  # the tables whose notes are in an answer and a version only with text

DUPLICATE_MINUTES = 10
KEY_SHAPE = re.compile(r"[A-Za-z0-9_-]{8,64}")  # a write's key: 8 to 64 letters, digits, - or _
ANSWER_MAX = 65_536  # bytes of UTF-8: a first answer larger than this is not kept
ANSWER_WAIT = 2.0  # seconds a key sent again waits for a first send that has written and not yet kept its answer
ANSWER_EVERY = 0.1  # seconds between its looks
ANSWER_LOST = 60  # seconds: a kept row older than this with no answer lost it, so no send waits for it
# The read that shows what a write did, named in already_done's fix. Any other write: get_log. A delete or a
# restore takes a saved food, a routine and the program too, which get_log does not show.
ENTRY_OR_FOOD = "read_log, find_food for a saved food, or get_routines for a routine or the program"
READ_BACK = {"set_goal": "get_figures, with show goals", "update_settings": "whoami", "save_food": "find_food",
             "save_routine": "get_routines", "save_program": "get_routines", "delete_entry": ENTRY_OR_FOOD,
             "restore_entry": ENTRY_OR_FOOD}
# No read shows a note (contract feedback.md), so already_done's fix for send_feedback names none.
# Nor does one show a look (contract own-look.md): its own answer does.
SEND_AGAIN = "Send it again with a new key. The same note within 10 minutes is saved once."
NO_READ = {"send_feedback": SEND_AGAIN, "set_look": "Send it again with a new key. The same choices twice change nothing."}
# The claim of the call running: {key, function, fingerprint, row}. keyed() puts it in the context of the thread
# the work runs in, and lock_user sets row to the id of the write_key row it wrote.
_CLAIM: ContextVar[dict | None] = ContextVar("spotter_write_claim", default=None)
KEPT = (WriteKey.function, WriteKey.fingerprint, WriteKey.answer, WriteKey.created_at)  # what a look reads of a row

# How each kind is named in messages, and where Claude finds its ids.
KIND_LABELS = {
    # The five log kinds name no function of their own: a chat holds log or the five, and both read this
    # (log-and-guide.md, row 11).
    "lift_session": ("lift session", "the id that logging it returned, or one from read_log"),
    "bodyweight": ("weigh-in", "the id that logging it returned, or one from read_log"),
    "measurement": ("measurement", "the id that logging it returned, or one from read_log"),
    "food_entry": ("food entry", "an id that logging it returned, or one from read_log"),
    "cardio_entry": ("cardio entry", "the id that logging it returned, or one from read_log"),
    "climb": ("climb", "the id that recording it returned"),
    "day": ("kind of day", "the id that logging it returned, or one from read_log"),
    "event": ("logged event", "the id that logging it returned, or one from read_log"),
    "number": ("logged number", "the id that logging it returned, or one from read_log"),
    "taken": ("something you took or did", "the id that logging it returned"),
    "thing": ("something you track", "the id that an answer to write_log gave"),
    "exercise": ("exercise", "an id from an earlier result"),
    "saved_food": ("saved food", "the id that save_food returned, or one from find_food"),
    "routine": ("routine", "the id that save_routine returned, or one from get_routines"),
    "program": ("program", "the id that save_program returned, or one from get_routines"),
    "goal": ("goal", "the id that set_goal returned, or a goal_id from get_figures, with show goals"),
}

# Every write, by the name its call-log rows carry (the MCP name, which the web uses too).
# Two writes are exempt on purpose, the person's own way out and their own switch: delete_account
# and set_claude_can. Their call-log rows are written but do not count, and they are never refused.
WRITE_FUNCTIONS = ("log", "log_lifts", "log_bodyweight", "log_measurement", "log_food", "save_food", "save_routine",
                   "save_program", "log_cardio", "set_goal", "update_settings", "edit_entry", "delete_entry",
                   "restore_entry", "import_entries", "send_feedback", "set_look")
WRITE_LIMIT = 120
WRITE_WINDOW_MINUTES = 10
READ_LIMIT = 120  # a throttled read (find_food): its own rows in the same 10 minutes
READS_LIMIT = 300  # every read-level function through MCP, together, in the same 10 minutes
# The import's own cap, beside the write limit: one import_entries call is one call-log row, so one write of the
# 120 however many rows it carries, a dry run too. So the rows themselves are capped here: at most IMPORT_LIMIT
# rows with logged_by "import" created in any IMPORT_WINDOW_HOURS (app.services.imports), the owner's word (2026-12-20).
IMPORT_LIMIT = 50_000
IMPORT_WINDOW_HOURS = 24
SUSPENDED_STATUS = STATUSES[1]  # a suspended account's status
SUSPENDED_CODE = "account_suspended"  # the code a suspended account's calls are answered with (D4)
# D3: the two limit refusals, whose sparse rows (calllog.refused_row: no caller) the database count leaves out
LIMIT_CODES = ("too_many_writes", "too_many_reads")
# A call that holds several things in a list of its own counts each of them against its limit, in memory and on the
# call's row: the list, by function, and the most of it a call may hold. One list a call. A list that is one thing
# written, such as save_food's items (a meal's parts), is not here.
COUNTED: dict[str, dict[str, int]] = {
    "get_data": {"queries": 5}, "get_figures": {"show": 10},
    "log": {"items": 20}, "edit_entry": {"items": 20}, "restore_entry": {"items": 20}}
YES_ROOM = 10  # writes over WRITE_LIMIT that only a yes or a no to an entry that waits may use (room_for)
LIMIT_ASKED = "write_limit_asked"  # in a session's info: the limit was asked once for the whole call (app/items.py)

def not_found(kind: str) -> dict:
    """The one "not found" for a kind. It never repeats the id and never says why, so it reads the
    same for a missing id, someone else's id and a deleted entry."""
    name, source = KIND_LABELS.get(kind, (kind.replace("_", " "), "an id from an earlier result"))
    return error("not_found", f"No {name} with that id.",
                 f"Check the id and the kind: use {source}.")


def no_account() -> dict:
    return error("no_account", "This account no longer exists.", "Sign in again, then retry.")


def check_by(by) -> dict | None:
    if by not in CALLERS:
        return error("invalid_by", f"by must be one of {', '.join(CALLERS)}.",
                     "This is a server problem, not something to retry differently.")
    return None


def check_data(data) -> tuple[dict, dict | None]:
    """The data argument as a dict. None means empty."""
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return {}, error("invalid_field", "data must be an object of named fields.",
                         "Send the fields by name, as the function's schema lists them.")
    return data, None


def truthy(value) -> bool:
    """A yes from a web form ("1", "on", "true", "yes") or from Claude (True)."""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return value is True or value == 1


MAX_ID = 2 ** 31 - 1  # the largest id an integer column holds on both databases
ID_DIGITS = len(str(MAX_ID))


def entry_id(value) -> int | None:
    """A row id as an int, or None for anything that cannot be one. Accepted: an int, or a string of
    at most 10 ASCII digits, from 1 to 2**31 - 1. Refused: bools, fractions, other digit
    characters ("²", "１"), and anything out of range."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not (value.isascii() and value.isdigit() and len(value) <= ID_DIGITS):
            return None
        value = int(value)
    if not isinstance(value, int):
        return None
    return value if 1 <= value <= MAX_ID else None


def owned(s: Session, model, user_id: int, raw_id, *, deleted: bool = False):
    """The one by-id lookup. The row, only if it belongs to this person; else None.

    deleted=False (every read, edit and delete): a soft-deleted row is None too.
    deleted=True (restore only): the row whether or not it is deleted.
    """
    number = entry_id(raw_id)
    if number is None:
        return None
    query = select(model).where(model.id == number, model.user_id == user_id)
    if not deleted and "deleted_at" in model.__table__.c:
        query = query.where(model.deleted_at.is_(None))
    return s.scalar(query)


def lock_statement(dialect: str, user_id: int):
    """The statement that locks the user row: an UPDATE that changes nothing on SQLite, else
    SELECT ... FOR UPDATE."""
    if dialect == "sqlite":
        return (update(User).where(User.id == user_id).values(claude_can=User.claude_can)
                .execution_options(synchronize_session=False))
    return select(User.id).where(User.id == user_id).with_for_update()


def lock_user(s: Session, user_id: int, *, checked: bool = True) -> User | None:
    """Lock this person's row for the rest of the transaction, then return it. None if there is no
    such account. Call it first, before anything else reads in this session (see the module notes).
    With a claim in the context that has no row yet, the call's key is claimed here, under the lock:
    KeyKept when the person's row for that key is already there. The row is read again under the lock, so one
    this session loaded before it keeps none of its old fields (D6's re-check and D16's held post read it).
    checked False: the caller has a kept answer of its own to look for first, and then asks recheck itself
    (weight.atomic)."""
    if s is db.reads.get():
        raise RuntimeError("A write through a read, which would go on without it.")
    locked = s.info.get("locked_account")
    if locked is not None:
        if locked.id != user_id:
            raise AccountChanged("consent_required")
        return locked
    dialect = s.get_bind().dialect.name
    if dialect == "sqlite":
        if s.execute(lock_statement(dialect, user_id)).rowcount != 1:
            return None
    elif s.scalar(lock_statement(dialect, user_id)) is None:
        return None
    weight_store.verify(s.connection())
    # The lock statement flushed what the session held; the row is now read as it is under the lock
    user = s.get(User, user_id, populate_existing=True)
    # D6: a key sent again keeps its answer (the look-up first, which raises KeyKept), then the re-check of what the
    # door checked, then the call's own key row: a call the re-check refuses leaves no key behind.
    claim = _CLAIM.get()
    claiming = claim is not None and claim["row"] is None
    if claiming:
        _look_up_key(s, user_id, claim)
    if checked:
        recheck(s, user_id)
    if claiming:
        _write_key(s, user_id, claim)
    return user


# ---------------------------------------------------------------- the re-check under the lock (D6)

class Needs(NamedTuple):
    """What a door required of an account (D6), checked again under the lock: active (not suspended), no_delete (no
    delete started), boxes (the consent boxes given at the current version)."""
    active: bool
    no_delete: bool
    boxes: tuple


NO_NEEDS = Needs(False, False, ())


def needing(needs: Needs | None, active: bool = False, no_delete: bool = False, boxes: tuple = ()) -> Needs:
    """needs with more added: what an outer gate requires on top of the gates inside it."""
    base = needs or NO_NEEDS
    return Needs(base.active or active, base.no_delete or no_delete, tuple(dict.fromkeys((*base.boxes, *boxes))))


class Call(NamedTuple):
    """The call running, for the re-check under the lock (D6): the account its door let in and what that door
    required. needs None: nothing is checked again."""
    function: str
    caller: str
    account_id: int
    needs: Needs | None


# The MCP wrapper and the web's logged_write set it for a write's work, and reset it in a finally. None: a direct
# service call, which is never checked again.
CALL: ContextVar[Call | None] = ContextVar("spotter_call", default=None)


class AccountChanged(Exception):
    """lock_user's re-check (D6): the account changed between the door and the lock, so the write writes nothing.
    code: account_suspended or consent_required, the answers the door itself would have given."""

    def __init__(self, code: str) -> None:
        super().__init__()
        self.code = code


def recheck(s: Session, user_id: int) -> None:
    """What the running call's door checked, asked again under the lock. A call with no door is never asked."""
    call = CALL.get()
    if call is not None and call.needs is not None and call.account_id == user_id:
        _recheck(s, user_id, call.needs)


def _recheck(s: Session, user_id: int, needs: Needs) -> None:
    """Under the lock, only what the door checked, read in this session: the status, no delete started, the boxes."""
    user = s.get(User, user_id)
    if needs.active and user.status == SUSPENDED_STATUS:
        raise AccountChanged(SUSPENDED_CODE)
    if needs.no_delete and user.delete_started_at is not None:
        raise AccountChanged("consent_required")
    if needs.boxes:
        from app.services import consent  # here: consent imports this module

        given = consent.state(user_id, s)
        if any(given[box] is None for box in needs.boxes):
            raise AccountChanged("consent_required")


# ---------------------------------------------------------------- the app's in-memory counts (D1, D2, D3)

# The app's Admission while a call or a page runs: the MCP wrapper and the web's route wrapper set it. A service run
# with none (a direct call, a test, the close command) keeps the behaviour from before: no window in memory.
ADMISSION: ContextVar = ContextVar("spotter_admission", default=None)

SLOT_POLL = 0.05  # seconds between two looks for a free slot
WINDOWS_SWEEP_AT = 1000  # memory only: windows held before the ones with nothing recent are dropped
# D2: calls in flight. One person's MCP calls (keyed on the token's subject) and web posts (keyed on the account id as
# the cookie holds it) each have their own number of slots; together they are fewer than the app's, so one person
# never holds every slot. The app's slots: the pool and its overflow, less the exports that may run at once (each
# holds a connection while its file is written), less RESERVED_SLOTS.
MCP_SLOTS = 4  # 5 calls in one turn is the most seen in 500 recorded runs: the fifth waits its turn
WEB_SLOTS = 1  # a person's writes run one at a time under the account's lock: a second post waits
RESERVED_SLOTS = 2  # connections no call or post can take, shared by the routes that take no slot and the clean-up
SLOT_REFUSAL_LOG_SECONDS = 60  # one warning line a minute while slots are refused
SPARSE_ROW_SECONDS = 60  # D3: a refused call's row, at most one a minute per door, account, function and code
# D16: seconds a delete this process made is remembered, so a sign-in held before it cannot make the account again. The
# same as web.HELD_SECONDS, the most a hold is used: a test holds that it is never shorter.
DELETES_REMEMBERED = 60 * 60


def person_slots(app: int) -> tuple[int, int, bool]:
    """D2: one person's (MCP, web) slots for an app of `app` slots, and whether together they stay under it. Cut from
    MCP_SLOTS and WEB_SLOTS when the pool is set smaller, never below 1 a door: the web's to at most the app's less 2,
    then MCP's to at most the app's less 1 less the web's. With fewer than 3 app slots they cannot stay under it
    (False), and create_app logs that."""
    web = max(1, min(WEB_SLOTS, app - 2))
    mcp = max(1, min(MCP_SLOTS, app - 1 - web))
    return mcp, web, mcp + web < app


def app_slots(pool: int, overflow: int, exports: int) -> int:
    """The app's call slots (D2): pool plus overflow, less the exports at once, less RESERVED_SLOTS; at least 1."""
    return max(1, pool + overflow - exports - RESERVED_SLOTS)


def admission_clock() -> float:
    """The Admission's clock, in seconds. Tests replace it."""
    return time.monotonic()


class Admission:
    """One app's in-memory counts (D1), built once in create_app and handed to web.routes, build_server, the lifespan
    and the clean-up: the call slots (D2), the sliding windows (D3, D4, D13, and the erase's own count of D12), the USDA
    budgets (D9, windows kept by app.services.usda), the times an erase carries (D5), the deletes this process made
    (D16), and the web's sign-in gates with its sign-up book (gates: web.SignInGates, D18 to D20; None where no web
    sign-in is served). Per process: a second process has its own, and all of it starts empty at a restart."""

    def __init__(self, ceiling: int, wait: float, gates=None) -> None:
        self.ceiling, self.wait = ceiling, wait  # the whole app's slots, seconds a call waits for one
        self.gates = gates  # the web's sign-in gates (D1): the exchanges, the address count and the sign-up book
        mcp, web, _ = person_slots(ceiling)  # D2: cut to stay under the app's slots when the pool is small
        self.per = {"mcp": mcp, "web": web}  # one person's slots on each door
        self._lock = threading.Lock()
        self._held: dict = {}
        self._all = 0
        self.refusals = {"mcp": 0, "web": 0}  # slot refusals, counted here: a refusal writes no row (D2)
        self._refusal_logged: dict = {}
        self._times: dict = {}
        self._spans: dict = {}
        self._carried: dict = {}  # D5: (kind, account) -> the times of rows an erase removed, still counted
        self._deleted: dict = {}  # D16: a deleted account's subject -> when this process deleted it (time.time)
        self._runner = False  # P6: the import runner's one slot, counted in _all while held

    def count(self, kind: str, key, limit: int, seconds: float, n: int = 1):
        """Count one more in the (kind, key) window of `seconds` and return None; or, with `limit` already in it,
        count nothing and return (the count with this one, minutes until the oldest leaves, at least 1). n: count n
        at once, all or none (get_data's queries: each counts as one read)."""
        now = admission_clock()
        with self._lock:
            q = self._times.setdefault((kind, key), deque())
            self._spans[(kind, key)] = seconds
            while q and q[0] <= now - seconds:
                q.popleft()
            if len(q) + n > limit:
                return len(q) + n, max(1, math.ceil((q[0] + seconds - now) / 60)) if q else 1
            q.extend([now] * n)
            self._sweep(now)
            return None

    def give_back(self, kind: str, key, n: int) -> None:
        """The newest n times of the (kind, key) window taken out again: a call memory let in as n and the rows then
        refused counts as one. The window holds times and no names, so with two calls at one moment the times that go
        may be the other's, which differ by milliseconds at most."""
        with self._lock:
            q = self._times.get((kind, key), ())
            for _ in range(min(n, len(q))):
                q.pop()

    def _sweep(self, now: float) -> None:
        """Under the lock: once more than WINDOWS_SWEEP_AT windows are held, the ones whose newest time has left them
        go."""
        if len(self._times) > WINDOWS_SWEEP_AT:
            self._times = {k: v for k, v in self._times.items() if v and v[-1] > now - self._spans[k]}
            self._spans = {k: self._spans[k] for k in self._times}

    def count_both(self, kind: str, first, first_limit: int, second, second_limit: int, seconds: float):
        """D9: one more in both the (kind, first) and the (kind, second) windows of `seconds`, under the one lock: None
        when both fit, and both are counted; else which is full, "first" (looked at first) or "second", and nothing is
        counted in either. Nothing is counted and then given back, so no other caller ever meets a count that is about
        to go."""
        now = admission_clock()
        with self._lock:
            windows = []
            for key in (first, second):
                q = self._times.setdefault((kind, key), deque())
                self._spans[(kind, key)] = seconds
                while q and q[0] <= now - seconds:
                    q.popleft()
                windows.append(q)
            if len(windows[0]) >= first_limit:
                return "first"
            if len(windows[1]) >= second_limit:
                return "second"
            for q in windows:
                q.append(now)
            self._sweep(now)
            return None

    def carry(self, kind: str, key, times, since=None) -> None:
        """D5: the times of rows an erase removes (kind "import" or "feedback", key the account), kept so the import
        and feedback caps still count them. Called before the erase commits; uncarry() drops them if it fails. since:
        the start of the cap's window; the times carried before that are dropped now, so erases with no read of the
        caps between them do not grow the list, and every other account's times of this kind go once the newest has
        left the window, so an idle or deleted account's do not stay until a restart."""
        with self._lock:
            kept = self._carried.get((kind, key), [])
            if since is not None:
                kept = [t for t in kept if t >= since]
                self._carried = {k: v for k, v in self._carried.items() if k[0] != kind or (v and max(v) >= since)}
            kept.extend(times)
            if kept:
                self._carried[(kind, key)] = kept
            else:  # nothing to carry: no entry is kept
                self._carried.pop((kind, key), None)

    def uncarry(self, kind: str, key, times) -> None:
        """D5: the times carry() took for an erase whose commit failed, dropped again (each once)."""
        with self._lock:
            kept = self._carried.get((kind, key), [])
            for t in times:
                if t in kept:
                    kept.remove(t)
            if not kept:
                self._carried.pop((kind, key), None)

    def carried(self, kind: str, key, since) -> list:
        """D5: the carried times of (kind, key) at or after since, oldest first; the older ones are dropped."""
        with self._lock:
            kept = sorted(t for t in self._carried.get((kind, key), []) if t >= since)
            if kept:
                self._carried[(kind, key)] = kept
            else:
                self._carried.pop((kind, key), None)
            return list(kept)

    def remember_delete(self, subject: str, forget_after: float) -> float | None:
        """D16: this process is deleting the account of this subject now, remembered (wall-clock seconds, as a
        sign-in's time is) before the delete commits. Deletes older than forget_after seconds are dropped first.
        Stamped no earlier than a second after the subject's last remembered delete, as D21 stamps a sign-out: a
        sign-in after that delete is stamped a whole second past it (web), so a second delete in the same second still
        refuses a hold made between the two. Returns what was remembered for the subject before, for forget_delete."""
        now = time.time()
        with self._lock:
            self._deleted = {k: v for k, v in self._deleted.items() if now - v < forget_after}
            before = self._deleted.get(subject)
            self._deleted[subject] = now if before is None else max(now, before + 1)
            return before

    def forget_delete(self, subject: str, before: float | None) -> None:
        """D16: a delete whose commit failed is not remembered: the subject goes back to what remember_delete found."""
        with self._lock:
            if before is None:
                self._deleted.pop(subject, None)
            else:
                self._deleted[subject] = before

    def deleted_at(self, subject: str, forget_after: float) -> float | None:
        """D16: when this process last deleted an account of this subject, within forget_after seconds; else None.
        Older deletes are dropped."""
        now = time.time()
        with self._lock:
            self._deleted = {k: v for k, v in self._deleted.items() if now - v < forget_after}
            return self._deleted.get(subject)

    def sparse(self, door: str, account_id: int, function: str, code: str) -> bool:
        """D3: True when a refused call may write its sparse row now: one a minute per door, account, function and
        error code."""
        return self.count("sparse", (door, account_id, function, code), 1, SPARSE_ROW_SECONDS) is None

    def _try(self, key) -> bool:
        """key: (door, who), door "mcp" (who: the token's subject) or "web" (who: the account id)."""
        with self._lock:
            if self._held.get(key, 0) >= self.per[key[0]] or self._all >= self.ceiling:
                return False
            self._held[key] = self._held.get(key, 0) + 1
            self._all += 1
            return True

    def refused_slot(self, door: str) -> None:
        """A slot refusal (D2): counted here, and one warning line a minute for each door. No row, no address."""
        now = admission_clock()
        with self._lock:
            self.refusals[door] = self.refusals.get(door, 0) + 1
            logged = self._refusal_logged.get(door)
            if logged is not None and now - logged < SLOT_REFUSAL_LOG_SECONDS:
                return
            self._refusal_logged[door] = now
            count = self.refusals[door]
        log.warning("Call slots full: %s refused on %s since start", count, door)

    async def slot(self, key) -> bool:
        """Take one of this person's slots on its door (key: (door, who)), waiting up to self.wait for one; False
        when none came free. free() gives it back."""
        import anyio

        until = admission_clock() + self.wait
        while not self._try(key):
            if admission_clock() >= until:
                return False
            await anyio.sleep(SLOT_POLL)
        return True

    def free(self, key) -> None:
        with self._lock:
            self._held[key] = self._held.get(key, 1) - 1
            if self._held[key] <= 0:
                self._held.pop(key, None)
            self._all -= 1

    def runner_slot(self) -> bool:
        """The import runner's one slot (P6, section 6.8), counted in the app's slots under the same lock as _try:
        taken only when nothing else runs or 2 call slots stay free after it, so people's calls come first. False when
        it is held already or there is no room."""
        with self._lock:
            if getattr(self, "_runner", False):
                return False
            if self._all and self.ceiling - (self._all + 1) < 2:
                return False
            self._runner = True
            self._all += 1
            return True

    def free_runner(self) -> None:
        """The runner's slot given back (called in a finally); nothing when it is not held."""
        with self._lock:
            if getattr(self, "_runner", False):
                self._runner = False
                self._all -= 1


# ---------------------------------------------------------------- a write's own key

class KeyKept(Exception):
    """lock_user's signal: this person's row for the call's key is already there. It carries that row's function,
    fingerprint, answer and created_at. No service catches it: it reaches keyed(), and the transaction rolls back."""

    def __init__(self, function: str, fingerprint: str, answer: str | None, created_at: datetime) -> None:
        super().__init__()
        self.kept = (function, fingerprint, answer, created_at)


def invalid_key() -> dict:
    return error("invalid_key", "key must be 8 to 64 letters, digits, - or _.",
                 "Send 8 to 64 letters, digits, - or _, or leave the key out.")


def key_missing() -> dict:
    """invalid_key for a yes or a no that came with no key: its fix says to send one, not to leave it out."""
    return {**invalid_key(), "fix": "Send the same call with a key of 8 to 64 letters, digits, - or _."}


def key_reused() -> dict:
    return error("key_reused", "This key was used for another call.", "Send a new key for a new write.")


def already_done(function: str) -> dict:
    return error("already_done", "This call already ran. Its answer was not kept.",
                 NO_READ.get(function) or
                 f"Read it back with {READ_BACK.get(function, 'read_log')}. Send a new key for a new write.")


def is_key(value) -> bool:
    return isinstance(value, str) and KEY_SHAPE.fullmatch(value) is not None


def fingerprint(function: str, sent) -> str:
    """SHA-256 of the function's name and the arguments as sent, without the key, as canonical JSON."""
    plain = {k: v for k, v in sent.items() if k != "key"} if isinstance(sent, dict) else {}
    text = json.dumps([function, plain], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def new_claim(function: str, key: str, mark: str) -> dict:
    """The claim of a call that sent this key: mark is its fingerprint."""
    return {"key": key, "function": function, "fingerprint": mark, "row": None}


def _claim_key(s: Session, user_id: int, claim: dict) -> None:
    """Under the person's lock: an expired row for the key is deleted, a live one raises KeyKept, and with none
    the call's own row is written, its answer empty. It commits with the write or not at all."""
    _look_up_key(s, user_id, claim)
    _write_key(s, user_id, claim)


def _look_up_key(s: Session, user_id: int, claim: dict) -> None:
    """_claim_key's first half: an expired row for the key is deleted, a live one raises KeyKept."""
    mine = (WriteKey.user_id == user_id, WriteKey.key == claim["key"])
    s.execute(delete(WriteKey).where(*mine, WriteKey.created_at < db.utcnow() - timedelta(hours=KEY_HOURS))
              .execution_options(synchronize_session=False))
    kept = s.execute(select(*KEPT).where(*mine)).first()
    if kept is not None:
        raise KeyKept(*kept)


def _write_key(s: Session, user_id: int, claim: dict) -> None:
    """_claim_key's second half: the call's own row, its answer empty."""
    row = WriteKey(user_id=user_id, key=claim["key"], function=claim["function"], fingerprint=claim["fingerprint"])
    s.add(row)
    s.flush()
    claim["row"] = row.id


def _kept(user_id: int, key: str):
    """This person's live row for the key, as (function, fingerprint, answer, created_at), or None. No lock."""
    with db.new_session() as s:
        return s.execute(select(*KEPT).where(
            WriteKey.user_id == user_id, WriteKey.key == key,
            WriteKey.created_at >= db.utcnow() - timedelta(hours=KEY_HOURS))).first()


def _answer(claim: dict, kept) -> tuple[dict | None, str | None] | None:
    """What a kept row answers this call: key_reused for another call, the first answer for the same one, and
    already_done when it has no answer and is older than ANSWER_LOST. None when there is no row, or a younger one
    with no answer on it yet."""
    if kept is None:
        return None
    function, mark, answer, created_at = kept
    if (function, mark) != (claim["function"], claim["fingerprint"]):
        return key_reused(), None
    if answer is not None:
        return None, answer
    lost = db.utcnow() - created_at > timedelta(seconds=ANSWER_LOST)
    return (already_done(function), None) if lost else None


def _waited(user_id: int, claim: dict, kept) -> tuple[dict | None, str | None] | None:
    """After lock_user's signal. The first send may sit between its commit and keeping its answer, so a young row
    is read again, with no lock, every ANSWER_EVERY for up to ANSWER_WAIT: still empty then is already_done. A row
    older than ANSWER_LOST is not waited for. None when the row has gone: the first send was refused, and its key
    is free."""
    until = time.monotonic() + ANSWER_WAIT
    while kept is not None:
        found = _answer(claim, kept)
        if found is not None:
            return found
        if time.monotonic() >= until:
            return already_done(claim["function"]), None
        time.sleep(ANSWER_EVERY)
        kept = _kept(user_id, claim["key"])
    return None


def keyed(user_id: int, claim: dict, work) -> tuple[dict | None, str | None]:
    """Run a write that carries a key, in the worker thread: (the work's result, None), or (None, the first
    answer's text) for the same call sent again, or (key_reused or already_done, None). First one look with no
    lock, which answers a kept key at once, before any of the work. Then the work, where lock_user decides. The
    work runs once more when the first send was refused while this one waited."""
    held = _CLAIM.set(claim)
    try:
        found = _answer(claim, _kept(user_id, claim["key"]))
        for _ in range(2):
            if found is not None:
                return found
            try:
                return work(), None
            except KeyKept as signal:
                found = _waited(user_id, claim, signal.kept)
        return found or (already_done(claim["function"]), None)
    finally:
        _CLAIM.reset(held)


def settle(user_id: int, claim: dict, result: dict, text: str | None) -> None:
    """After the work, when this call claimed its key's row. A typed error or a preview frees the key: the row is
    deleted. A good result keeps its answer: text, the reply as it is sent, when that is at most ANSWER_MAX
    bytes. Larger, or None because the reply failed, the answer stays empty and the row's time moves back by
    ANSWER_LOST (D10), so the next send is already_done at once, never waiting ANSWER_WAIT for an answer that will
    not come. Its own short transaction. A failure is logged by type and swallowed."""
    if claim["row"] is None:
        return
    mine = (WriteKey.id == claim["row"], WriteKey.user_id == user_id)
    if "error" in result or "errors" in result or result.get("dry_run") is True:
        change = delete(WriteKey).where(*mine)
    elif text is not None and len(text.encode("utf-8")) <= ANSWER_MAX:
        change = update(WriteKey).where(*mine).values(answer=text)
    else:  # D10: no answer can be kept: the row's time moves back by ANSWER_LOST (60 seconds of the key's day)
        change = None
    try:
        with db.session_scope() as s:
            if change is None:  # the time worked out here, not in SQL: the same on SQLite and Postgres
                created = s.scalar(select(WriteKey.created_at).where(*mine))
                if created is None:
                    return
                change = update(WriteKey).where(*mine).values(created_at=created - timedelta(seconds=ANSWER_LOST))
            s.execute(change.execution_options(synchronize_session=False))
    except Exception as exc:  # noqa: BLE001 - a key that could not be settled never costs the person their answer
        log.warning("A write's key could not be settled: %s", type(exc).__name__)


def listed(value):
    """A list as a call runs it: sent as JSON text, parsed first, as the library's own pre_parse_json parses it (text
    that is not JSON, or JSON of a string or a number, stays as sent); anything else as sent. Never raises."""
    if not isinstance(value, str):
        return value
    try:
        parsed = json.loads(value)
    except (ValueError, RecursionError):
        return value
    return value if isinstance(parsed, str | int | float) else parsed


def counted(function: str, sent) -> int:
    """What a call counts as against its limit: as many as its list (COUNTED) holds, at most the most it may hold and
    never less than 1; 1 for any other call."""
    lists = COUNTED.get(function)
    if lists is None or not isinstance(sent, dict):
        return 1
    held = ((listed(sent.get(name)), most) for name, most in lists.items())
    return max([1, *(min(len(value), most) for value, most in held if isinstance(value, list))])


def room_for(function: str, sent) -> int:
    """The writes over WRITE_LIMIT this call may use at the door: YES_ROOM for a yes or a no to a weigh-in or a set
    that waits, else 0. The question ends after 5 minutes and the limit's wait can be 10, so without it the call that asked could
    shut out its own answer. weight.resolve asks the rows with the same room."""
    if function != "log" or not isinstance(sent, dict):
        return 0
    from app.log_shape import resolve_kind  # here: it reads the argument models, which most of this module's users do not
    details = listed(sent.get("details"))
    asked = resolve_kind(sent.get("kind")) in (("bodyweight", None), ("lifts", None))
    answers = isinstance(details, dict) and details.get("action") in ("confirm", "cancel") and details.get("proposal")
    return YES_ROOM if asked and answers else 0


def check_write_limit(s: Session, user_id: int, room: int = 0) -> dict | None:
    """too_many_writes when this person has more than WRITE_LIMIT write rows started in the last
    WRITE_WINDOW_MINUTES, this call's own row among them (the MCP wrapper and the web write it,
    as "in_progress", before the service runs); else None. wait_minutes: until the oldest counted
    row leaves the window, at least 1. A direct service call has no own row, so it gets one more
    allowed write than a call through MCP or the web. Call it right after lock_user.

    Each item of a call counts (write_count), and room is what a yes or a no may use over the limit
    (YES_ROOM). A call of several items asks once: with LIMIT_ASKED on the session every later ask in it passes."""
    if s.info.get(LIMIT_ASKED):
        return None
    count, wait = write_count(s, user_id)
    if count <= WRITE_LIMIT + room:
        return None
    return too_many_writes(count, wait)


def write_count(s: Session, user_id: int) -> tuple[int, int]:
    """(this person's writes in the window from the rows, minutes to wait), as _counted gives them; each item of a call
    that held several is a write (_batched)."""
    count, wait = _counted(s, user_id, WRITE_FUNCTIONS)
    if count:
        count += _batched(s, user_id, WRITE_FUNCTIONS)
    return count, wait


def too_many_writes(count: int, wait: int) -> dict:
    """check_write_limit's refusal, shared with the window in memory (D3)."""
    return error("too_many_writes",
                 f"{count} write calls in the last {WRITE_WINDOW_MINUTES} minutes, this one included, "
                 f"and the most is {WRITE_LIMIT}. "
                 "Nothing was saved.",
                 f"Wait {wait} minute{'s' if wait != 1 else ''}, then send it again.", wait_minutes=wait)


def _counted(s: Session, user_id: int, functions) -> tuple[int, int]:
    """(rows, minutes to wait): this person's call-log rows of these functions started in the last
    WRITE_WINDOW_MINUTES, and the minutes until the oldest of them leaves the window, at least 1.
    The write limit and the read throttle count the same way, here. D4: a suspended account's refused rows are left
    out, so a lift never finds the account over its limits. D3: so are the sparse rows of the two limit refusals (the
    rows calllog.refused_row writes, with no caller), so a call refused in memory never lengthens the throttle after a
    restart; a full call refused by a limit has its caller and still counts. Each rule keeps a row with no error code
    (SQL's NULL is never left out by a comparison here)."""
    now = db.utcnow()
    count, oldest = s.execute(select(func.count(CallLog.id), func.min(CallLog.started_at)).where(
        *_in_window(user_id, functions, now))).one()
    if not count:
        return 0, 0
    leaves = oldest + timedelta(minutes=WRITE_WINDOW_MINUTES) - now
    return count, max(1, math.ceil(leaves.total_seconds() / 60))


def _in_window(user_id: int, functions, now) -> tuple:
    """_counted's rows: this person's, of these functions, started in the last WRITE_WINDOW_MINUTES, less the
    suspended account's refusals and the limits' sparse rows."""
    not_suspended = or_(CallLog.error_code.is_(None), CallLog.error_code != SUSPENDED_CODE)
    not_sparse = or_(CallLog.error_code.is_(None), CallLog.error_code.not_in(LIMIT_CODES), CallLog.caller.is_not(None))
    return (CallLog.user_id == user_id, CallLog.function.in_(functions),
            CallLog.started_at >= now - timedelta(minutes=WRITE_WINDOW_MINUTES), not_suspended, not_sparse)


# The things a call held in its list, as its row's tried writes them (calllog.tried): name[n], first when the value was
# cut, so a cut never loses it (its counted).
_BATCH = re.compile(r"(?:^| )(\w+)\[(\d+)\]")


def _batched(s: Session, user_id: int, functions) -> int:
    """What _counted's rows of these functions hold beyond their one each: a call that held n things in its list
    (COUNTED) counts as min(n, the most it may hold), as counted counted it in memory. A write its limit refused counts
    as 1: nothing of it ran, and memory took the others back (Admission.give_back)."""
    lists = {f: COUNTED[f] for f in functions if f in COUNTED}
    if not lists:
        return 0
    ran = or_(CallLog.error_code.is_(None), CallLog.error_code != "too_many_writes")
    rows = s.execute(select(CallLog.function, CallLog.tried).where(
        *_in_window(user_id, tuple(lists), db.utcnow()), ran, CallLog.tried.like("%[%"))).all()
    held = ((lists[function].get(name), int(n)) for function, tried in rows for name, n in _BATCH.findall(tried))
    return sum(max(1, min(n, most)) - 1 for most, n in held if most is not None)


def check_read_limit(s: Session, user_id: int, function: str, limit: int = READ_LIMIT) -> dict | None:
    """too_many_reads when this person has more than `limit` call-log rows of `function` started in the
    last WRITE_WINDOW_MINUTES, this call's own row among them (as the write limit counts); else None.
    wait_minutes as the write limit's. A read takes no lock: this is a count, and nothing is written."""
    count, wait = _counted(s, user_id, (function,))
    if count <= limit:
        return None
    return too_many_lookups(function, count, wait, limit)


def too_many_lookups(function: str, count: int, wait: int, limit: int = READ_LIMIT) -> dict:
    """check_read_limit's refusal, shared with the window in memory (D3)."""
    return error("too_many_reads",
                 f"{count} {short_list.said(function)} calls in the last {WRITE_WINDOW_MINUTES} minutes, this one included, "
                 f"and the most is {limit}.",
                 f"Wait {wait} minute{'s' if wait != 1 else ''}, then look it up again. A food already found can be "
                 "logged by its id meanwhile.", wait_minutes=wait)


def check_reads(user_id: int, functions, limit: int = READS_LIMIT, extra: int = 0, *,
                batches: bool = False) -> dict | None:
    """too_many_reads when this person has more than `limit` call-log rows of these functions (every
    read-level one) started in the last WRITE_WINDOW_MINUTES, this call's own row among them; else None.
    Its own short session, no lock, nothing written: the MCP wrapper calls it before the read's work. extra: reads
    this call makes beyond its own row. batches: each query of a batched get_data counts, as the window in memory (Admission.count) counts it, read from its row (_batched), so a restart forgets
    none; without it, a row counts as one."""
    with db.new_session() as s:
        count, wait = _counted(s, user_id, tuple(functions))
        if batches and count:
            count += _batched(s, user_id, tuple(functions))
    count += extra
    if count <= limit:
        return None
    return too_many_reads(count, wait, limit)


def too_many_reads(count: int, wait: int, limit: int = READS_LIMIT) -> dict:
    """check_reads' refusal, shared with the window in memory (D3, D13)."""
    return error("too_many_reads",
                 f"{count} read calls in the last {WRITE_WINDOW_MINUTES} minutes, this one included, "
                 f"and the most is {limit}.",
                 f"Wait {wait} minute{'s' if wait != 1 else ''}, then ask again.", wait_minutes=wait)


def _plain(value):
    if isinstance(value, float):
        return f"{value + 0.0:.2f}"  # + 0.0 turns -0.0 into 0.0
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def dedupe_key(*values) -> str:
    """SHA-256 of the defining values, normalised: numbers to 2 dp, dates as ISO text, lists kept
    in the order given (callers sort them first when order does not matter)."""
    text = json.dumps(_plain(list(values)), separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def logged_under(s: Session, model, user_id: int, on: date, key: str) -> list:
    """This person's live entries of the date written under this key in the last DUPLICATE_MINUTES, oldest first:
    what may be a repeat of the same content. The caller looks at what each holds now before it says so."""
    since = db.utcnow() - timedelta(minutes=DUPLICATE_MINUTES)
    return list(s.scalars(select(model).where(
        model.user_id == user_id, model.date == on, model.dedupe_key == key,
        model.deleted_at.is_(None), model.created_at >= since,
    ).order_by(model.created_at, model.id)))


def holds(row, key: str) -> bool:
    """Whether a weigh-in, a measurement, a climb or a cardio entry, as it stands now, is what this key was made from. A
    cardio speed that equals distance over minutes counts either way: no column says whether it was given or worked out."""
    from app import metrics  # here: the services import this module
    from app.services import body, cardio, context_activity, measure

    if isinstance(row, weight_store.Weight):
        return key == body.weigh_in_key(row.date, row.kg)
    if isinstance(row, measure_store.Event):
        return key == measure.key(row.date, row.kind, row.value, row.mode, row.occurred_at)
    if isinstance(row, fitness_store.ActivityClimb):
        return key == context_activity.climb_key(row)
    numbers = {f: getattr(row, f) for f in cardio.NUMBER_FIELDS}
    said = [numbers]
    if row.speed_kmh is not None and row.speed_kmh == metrics.speed(row.distance_km, row.minutes):
        said.append({**numbers, "speed_kmh": None})
    return key in [cardio.cardio_key(row.date, row.exercise_id, values) for values in said]


def find_duplicate(s: Session, model, user_id: int, on: date, key: str):
    """The first live entry of this person with the same date and key, created in the last
    DUPLICATE_MINUTES, that still holds what the key was made from, or None."""
    return next((row for row in logged_under(s, model, user_id, on, key) if holds(row, key)), None)


def duplicate_note(noun: str) -> str:
    return (f"This {noun} was already logged in the last {DUPLICATE_MINUTES} minutes with the same content, "
            "so nothing was written. If it happened twice, send it again with allow_repeat: true.")


def exercises(s: Session, kind: str | None = None, user_id: int | None = None) -> list[Exercise]:
    """Every row on the list of a kind, by id. A retired row is left out: it is never matched (exercise-list.md R2).
    A session's sets still reach it through their own exercise.

    With an account, the person's own exercises too (own), but those they hid, and their own names are loaded for the
    matcher (rules.OWN). A shared row that took the name of one of their own is left out of their list: theirs is used
    until they merge it. With no account, the shared list alone, and rules.OWN is no one."""
    own(s, user_id)
    return offered(s, kind, user_id)


def offered(s: Session, kind: str | None = None, user_id: int | None = None) -> list[Exercise]:
    """The rows of exercises, in 1 question: for a list of names that matches nothing, so it loads no rules.OWN."""
    of_kind = Exercise.user_id.is_(None) if kind is None else and_(Exercise.user_id.is_(None), Exercise.kind == kind)
    whose = of_kind if user_id is None else or_(of_kind, Exercise.user_id == user_id)  # theirs of each kind: a name is taken in all
    rows = list(s.scalars(select(Exercise).where(Exercise.retired.is_(False), whose).order_by(Exercise.id)))
    taken = {e.name for e in rows if e.user_id is not None}
    return [e for e in rows if kind in (None, e.kind) and (e.user_id is not None or e.name not in taken)]


def worked(row: Exercise) -> tuple[dict[str, float], str | None]:
    """What was given of the muscles a person's own exercise works, and who gave it (rules.OwnExercise): a main muscle counts 1 a
    set and a helping one 0.5, as on Spotter's list."""
    main, also = (json.loads(names or "[]") for names in (row.primary_muscles, row.secondary_muscles))
    return {**dict.fromkeys(main, 1.0), **dict.fromkeys(also, 0.5)}, row.muscle_source


def own(s: Session, user_id: int | None) -> rules.Own:
    """The person's own exercises, hidden ones too, and their own names for exercises, set as rules.OWN for the
    matcher and returned. rules.NO_ONE with no account."""
    if user_id is None:
        rules.OWN.set(rules.NO_ONE)
        return rules.NO_ONE
    rows = list(s.scalars(select(Exercise).where(Exercise.user_id == user_id).order_by(Exercise.id)))
    linked = dict(s.execute(select(Exercise.id, Exercise.name).where(
        Exercise.id.in_({e.linked_id for e in rows if e.linked_id is not None}))).all()) if rows else {}
    aliases = s.execute(select(ExerciseAlias.words_key, ExerciseAlias.words, Exercise.name)
                        .join(Exercise, Exercise.id == ExerciseAlias.exercise_id)
                        .where(ExerciseAlias.user_id == user_id).order_by(ExerciseAlias.id)).all()
    mine = rules.Own(user_id=user_id,
                     rows={e.name: rules.OwnExercise(e.id, e.name, e.kind, e.records, linked.get(e.linked_id),
                                                     bool(e.retired), *worked(e)) for e in rows},
                     aliases={key: name for key, _, name in aliases},
                     words={words: name for _, words, name in aliases})
    rules.OWN.set(mine)
    return mine


HIDDEN_COLUMNS = ("user_id", "dedupe_key")


MAY_BE_NONE = ("details", "thing_id", *things_v1.MUSCLES)


def _nothing_said(row) -> dict:
    """{column: what it holds with nothing in it}, for the columns that a row's dict and a version have only when there is
    something in them: the notes of a table that gained them with 0035, and of day_fact, the details 0037 added, the
    marks of an estimate 0041 gave a saved food, and the thing and the muscles 0044 added."""
    table = row.__table__
    return {**({"notes": ""} if table.name in GAINED_NOTES else {}), **{name: None for name in MAY_BE_NONE if name in table.c},
            **(dict.fromkeys(guess_v1.MARKS, False) if table.name == guess_v1.TABLE else {})}


def row_dict(row, hidden=HIDDEN_COLUMNS) -> dict:
    """Every column of a row as JSON-ready values, except the owner and the duplicate key. Without the columns of
    _nothing_said that are empty, so an entry with none answers, and is kept as a version, as before they were there. Works
    for any table, so a new entry kind needs no new code here."""
    out, empty = {}, _nothing_said(row)
    for column in row.__table__.columns:
        if column.name in hidden:
            continue
        value = getattr(row, column.key)
        if column.name in empty and value in (None, "", empty[column.name]):
            continue
        out[column.name] = value.isoformat() if isinstance(value, (date, datetime)) else value
    return out


# ---------------------------------------------------------------- what was said beside an entry's numbers

SAID_LEFT_OUT = " Not added to what was there already: "


def with_details(out: dict, text: str | None) -> dict:
    """An entry or a set as an answer holds it, with its details by their names, there only when there are any. text: as
    its column keeps them."""
    said = details.load(text)
    return {**out, "details": said} if said else out


def details_sent(level: str, sent, entry: dict | None = None, where: str = "") -> tuple[dict, list[dict]]:
    """(the details a new entry or a new set is written with, errors): details.check's, without the names that say
    nothing."""
    found, err = details.check(level, sent, entry, where)
    return {name: value for name, value in found.items() if value is not None}, err.get("errors", [err]) if err else []


def said_after(text: str, said: dict, units=None, of: str = "") -> str:
    """A sentence about an entry with what was said of it after its own words, or after of, in a sentence of its own."""
    words = details.words(said, units)
    if not words:
        return text
    return f"{text} {of}: {words}." if of else f"{text.removesuffix('.')}, {words}."


def lacking(kept: dict, sent: dict) -> dict:
    """What a repeat says that the kept one does not have so."""
    return {name: value for name, value in sent.items() if kept.get(name) != value}


def said_left_out(words: list[str], edit: dict, when: str = "To add it") -> str:
    """The sentence that ends a repeat's summary when it brought details the kept one lacks: a repeat writes nothing, so
    what is not there is named, with the edit_entry that adds it. words: each of them, "" with none."""
    if not words:
        return ""
    return (f"{SAID_LEFT_OUT}{'. '.join(words)}. {when}, send edit_entry with "
            f"{json.dumps(edit, ensure_ascii=False, separators=(', ', ': '))}.")


def left_out(summary: str) -> str:
    """What a repeat's summary says was not added, a note or details, or "": for an answer of several entries."""
    return summary[min((at for at in map(summary.find, (NOTE_LEFT_OUT, SAID_LEFT_OUT)) if at >= 0), default=len(summary)):]


# ---------------------------------------------------------------- a set

# A set is these, in this order, and after them what was said of it (its details), there only when there is any. So it is
# held in a version, a question that waits and an import, and so it is read from the store and written to it.
SET_FIELDS = ("exercise_id", "set_number", "weight_kg", "reps", "time_s", "distance_m")


def set_row(x) -> tuple:
    """A stored set as its items."""
    said = details.load(x.details)
    return (*(getattr(x, name) for name in SET_FIELDS), *([said] if said else ()))


def set_said(row) -> dict:
    """What was said of a set, from its items."""
    return row[len(SET_FIELDS)] if len(row) > len(SET_FIELDS) else {}


def set_values(row) -> dict:
    """{column: value} of a set to store, from its items."""
    return {**dict(zip(SET_FIELDS, row)), "details": details.dump(set_said(row))}


def new_set(row) -> LiftSet:
    """A set to store, from its items: the one place that makes one."""
    return LiftSet(**set_values(row))


# ---------------------------------------------------------------- an entry's note

NOTED = ("lift_session", "cardio_entry", "bodyweight", "measurement", "food_entry", "climb", "day", "event", "number", "taken")
NOTE_LEFT_OUT = " The note sent with it was not added: add it with edit_entry."


def takes_notes(kind: str) -> bool:
    """Whether an entry of this kind takes a note. The one place that says so for the services; the shape of log is
    told by a flag (log_shape.route), as it reads no service."""
    return kind in NOTED


def entry_notes(data: dict) -> tuple[str, dict | None]:
    """(the note sent with an entry, an error): "" for none, a null or a blank. One limit for every kind."""
    return rules.text(data.get("notes"), "notes")


def note_left_out(sent: list[tuple], stored: list[tuple]) -> str:
    """The sentence that ends a repeat's summary when a note it came with is on no stored row, for the kinds whose
    duplicate key leaves notes out; "" when each is there and when none was sent. sent and stored: (what the row is, its
    note) each, in any order."""
    missing = Counter(pair for pair in sent if pair[1]) - Counter(stored)
    return NOTE_LEFT_OUT if missing else ""


# ---------------------------------------------------------------- an entry's versions

VERSIONS_KEPT = 10  # the newest versions kept for one entry, of those an undo can read and as many of the others
# What an undo reads, by what moved the entry on. A delete, a restore and one set aside changed none of what an edit
# changes: a history of its own (OWN_HISTORY) holds them for the record, and they push out none that an undo reads.
UNDOABLE = ("edit", "undo")
NOT_KEPT = ("id", "user_id", "created_at", "deleted_at")  # the columns a version leaves out
# The columns 0015 added (contract macros-and-asking.md). A version kept before it holds none of them: put back, each
# is null, as the entry had none then.
ADDED_IN_0015 = {"food_entry": ("protein_g", "carbs_g", "fat_g", "macros_estimated", "portion"),
                 "saved_food": ("protein_g_per_serving", "carbs_g_per_serving", "fat_g_per_serving", "items")}


def version_of(row) -> dict:
    """A row as a version holds it: every stored column but NOT_KEPT, the hidden ones too, and a lift session's
    sets as their items (SET_FIELDS, then the details of one that has any) in the order they were logged
    (exercise-list.md R15). One shape for every kind. The amounts of what holds some are put beside it by keep_versions."""
    out = row_dict(row, NOT_KEPT)
    if isinstance(row, LiftSession):
        out["sets"] = _sets(row)
    return out


def _sets(row: LiftSession) -> list:
    return [list(set_row(x)) for x in sorted(row.sets, key=lambda x: x.id)]


def version_sets(sets: list) -> list:
    """A version's sets, each as its items: six, and a seventh when it had details. One kept before exercise-list.md's
    deploy 2 holds four (exercise id, set number, weight, reps), and reads with no time and no distance."""
    return [list(x) + [None] * (len(SET_FIELDS) - len(x)) for x in sets]


# The two stores that keep their versions in a table of their own: one row for each revision an entry has left, whole,
# with what moved it on and the request that did.
OWN_HISTORY = {weight_store.Weight: weight_store.history, measure_store.Event: measure_store.history}


def _versions(kept, kind: str, row) -> tuple:
    return (kept.user_id == row.user_id, kept.kind == kind, kept.entry_id == row.id)


def add_version(s: Session, kept, kind: str, row, before: dict, by: str, why: str) -> None:
    """add_versions of one row."""
    add_versions(s, kept, kind, [(row, before)], by, why)


def add_versions(s: Session, kept, kind: str, rows: list[tuple], by: str, why: str) -> None:
    """Each before as its row's newest version in kept (fitness_store.Revision), then each row's versions beyond the newest
    VERSIONS_KEPT deleted (_trim), for the rows of one person and kind. The one insert into the shared history: an entry's
    (keep_versions) and an own exercise's or name's (exercises_own._keep), who each move the row's revision on."""
    if not rows:
        return
    now = db.utcnow()
    s.flush()
    s.execute(insert(kept.__table__), [dict(user_id=row.user_id, kind=kind, entry_id=row.id, by=by, why=why, request_id=REQUEST_ID.get(),
                                  before=json.dumps(before), created_at=now) for row, before in rows])
    mine = (kept.user_id == rows[0][0].user_id, kept.kind == kind, kept.entry_id.in_([row.id for row, _ in rows]))
    _trim(s, kept, mine, kept.entry_id, kept.why, kept.id)


def _trim(s: Session, history, mine: tuple, entry, why, order) -> None:
    """The one trim, of the shared history and of one of its own: each entry's versions beyond the newest VERSIONS_KEPT
    deleted, of those an undo can read (UNDOABLE) and of the others, each by themselves. mine: what picks the entries';
    entry: the column that says whose; why: the one that says what moved it on; order: the one they stand in."""
    place = func.row_number().over(partition_by=(entry, case((why.in_(UNDOABLE), 1), else_=0)), order_by=order.desc())
    each = select(entry.label("entry"), order.label("at"), place.label("place")).where(*mine).subquery()
    past = [tuple(row) for row in s.execute(select(each.c.entry, each.c.at).where(each.c.place > VERSIONS_KEPT))]
    if past:
        s.execute(delete(history).where(*mine, tuple_(entry, order).in_(past)).execution_options(synchronize_session=False))


def turn(row) -> None:
    """An entry moves to its next revision: once for each change of it, a delete and a restore among them. This sets the
    time of the change, now or just past the last one, so it never goes back and no two changes share one. The one
    place that does: no writer sets either by itself."""
    row.revision += 1
    row.updated_at = max(db.utcnow(), row.updated_at + timedelta(microseconds=1))


def keep_version(s: Session, row, by: str, why: str = "edit", *, of_amounts: bool = False) -> None:
    """keep_versions of one row."""
    keep_versions(s, [row], by, why, of_amounts=of_amounts)


def keep_versions(s: Session, rows: list, by: str, why: str = "edit", *, of_amounts: bool = False) -> None:
    """Keep each row as it stands as its entry's newest version, in the write's own transaction, before the row changes
    (add_versions, which drops the versions past the limit), and move the row to its next revision. As many statements for
    one row as for many of a kind, but for a store with a history of its own. of_amounts: the change is of the amounts a row
    holds, so its version says that it held none where it did (_amounts)."""
    shared: dict[str, list] = {}
    for row in rows:
        own = OWN_HISTORY.get(type(row))
        if own is None:
            shared.setdefault(fitness_store.kind_of(row), []).append(row)
        else:
            _add_own(s, own, row, by, why)
    for kind, some in shared.items():
        amounts = _amounts(s, some, of_amounts)
        add_versions(s, fitness_store.Revision, kind, [(row, version_of(row) | amounts.get(row.id, {})) for row in some], by, why)
        for row in some:
            turn(row)
    s.flush()


def _amounts(s: Session, rows: list, asked: bool) -> dict[int, dict]:
    """{the id of each row: what its version says of the amounts it holds}. A row with none says nothing of them, as before there
    were any (0044), but where they are what changes (asked): none is then what an undo goes back to. A version that says
    nothing was followed by a change of something else, so putting it back leaves them as they are."""
    if thing_store.link(rows[0]) is None:
        return {}
    return {at: {"amounts": [thing_store.said(one) for one in held]} for at, held in thing_store.amounts_of(s, rows).items()
            if held or asked}


def _add_own(s: Session, own, row, by: str | None, why: str) -> None:
    """add_version and the next revision, for a store with a history of its own (OWN_HISTORY)."""
    now = db.utcnow()
    s.execute(own.insert().values(
        user_id=row.user_id, entry_id=row.id, revision=row.revision, at=now, actor=by or "web", action=why,
        request_id=REQUEST_ID.get(),
        snapshot=json.dumps(row_dict(row), ensure_ascii=False, separators=(",", ":"), allow_nan=False)))
    turn(row)
    mine = (own.c.user_id == row.user_id, own.c.entry_id == row.id)
    s.execute(delete(own).where(*mine, own.c.at < now - timedelta(days=VERSION_DAYS)))
    _trim(s, own, mine, own.c.entry_id, own.c.action, own.c.revision)


def move_on(s: Session, row, by: str | None, why: str) -> None:
    """An entry deleted, restored or set aside (why): its next revision. A history of its own keeps the row as it stood
    for that too."""
    if type(row) in OWN_HISTORY:
        keep_version(s, row, by, why)
    else:
        turn(row)


def newest_version(s: Session, row, kind: str | None = None):
    """The entry's newest version by an edit or an undo (why, before), no older than VERSION_DAYS, or None: an older one
    is never put back. A delete and a restore since change none of what an edit changed, so they are passed over. kind: what
    the versions of a row that is no entry are kept under, as add_version was given it."""
    since = db.utcnow() - timedelta(days=VERSION_DAYS)
    own = OWN_HISTORY.get(type(row))
    if own is not None:
        return s.execute(select(own.c.action.label("why"), own.c.snapshot.label("before")).where(
            own.c.user_id == row.user_id, own.c.entry_id == row.id, own.c.action.in_(UNDOABLE),
            own.c.at >= since).order_by(own.c.revision.desc()).limit(1)).first()
    kept = fitness_store.Revision
    return s.scalar(select(kept).where(*_versions(kept, kind or fitness_store.kind_of(row), row), kept.why.in_(UNDOABLE),
                                       kept.created_at >= since)
                    .order_by(kept.id.desc()).limit(1))


def changed_by(s: Session, row) -> set[str]:
    """Who has changed an entry since it was logged: nobody for one that stands as it was logged."""
    own = OWN_HISTORY.get(type(row))
    if own is not None:
        return set(s.scalars(select(own.c.actor).where(
            own.c.user_id == row.user_id, own.c.entry_id == row.id, own.c.action.in_(UNDOABLE))))
    kept = fitness_store.Revision
    return set(s.scalars(select(kept.by).where(*_versions(kept, fitness_store.kind_of(row), row), kept.why.in_(UNDOABLE))))


def first_version(s: Session, row) -> dict:
    """An entry as it stood before its first change, of the versions kept (version_of), for a kind of the shared history. {} with none."""
    kept = fitness_store.Revision
    before = s.scalar(select(kept.before).where(*_versions(kept, fitness_store.kind_of(row), row), kept.why.in_(UNDOABLE))
                      .order_by(kept.id).limit(1))
    return json.loads(before) if before else {}


def as_it_stood(s: Session, row, at: datetime) -> dict | None:
    """An entry of the shared history as it stood at a time (version_of): as the first version kept after it has it, and as it is now
    with none. A delete and a restore keep no version, as they change nothing of it. None where a version since may be gone, by its age
    or by their number. Its versions are read once a session, however many ask."""
    if row.updated_at <= at:
        return version_of(row)
    kept, held = fitness_store.Revision, s.info.setdefault("versions", {})
    key = (type(row), row.id, row.revision)
    if key not in held:
        held[key] = [(when, json.loads(before)) for when, before in s.execute(
            select(kept.created_at, kept.before).where(*_versions(kept, fitness_store.kind_of(row), row)).order_by(kept.id))]
    before = next((before for when, before in held[key] if when > at), None)
    if before is not None and datetime.fromisoformat(before["updated_at"]) <= at:
        return before
    every = at >= db.utcnow() - timedelta(days=VERSION_DAYS) and (len(held[key]) < VERSIONS_KEPT or held[key][0][0] <= at)
    return (before or version_of(row)) if every else None


def read_version(model, version) -> dict:
    """A version's values as the row holds them: a date column's text is a date again. Never NOT_KEPT, which a history
    of its own (OWN_HISTORY) has with the rest of the row."""
    values = {name: value for name, value in json.loads(version.before).items() if name not in NOT_KEPT}
    for column in model.__table__.columns:
        if isinstance(column.type, Date) and values.get(column.name) is not None:
            values[column.name] = date.fromisoformat(values[column.name])
        # an entry's known time, a goal's closing time
        if column.name in ("occurred_at", "closed_at") and values.get(column.name) is not None:
            values[column.name] = datetime.fromisoformat(values[column.name])
    return values


def put_back(s: Session, row, values: dict) -> None:
    """The row takes a version's values back (read_version): every column the version holds, and a lift session
    its sets, which are left as they are when the version's are the row's own. A version's set of four items, from
    before time and distance, reads as six (version_sets). Never deleted_at: a version does not
    hold it. Nor the revision and its time, which keep_version moved on (turn). A 0015 column a version does not hold
    (ADDED_IN_0015: one kept before it) is put back as null, and what a version leaves out when it is empty as empty
    (_nothing_said). The amounts the row holds become the version's, and stay as they are where it says nothing of any
    (_amounts)."""
    values = {**dict.fromkeys(ADDED_IN_0015.get(fitness_store.kind_of(row), ())), **_nothing_said(row), **values}
    for column in row.__table__.columns:
        if column.name in values and column.name not in ("updated_at", "revision"):
            setattr(row, column.key, values[column.name])
    kept = version_sets(values["sets"]) if "sets" in values else None
    if kept is not None and kept != _sets(row):  # old first (hardening D9), as edit_entry replaces them
        row.sets = []
        s.flush()
        row.sets = [new_set(x) for x in kept]
    s.flush()
    if "amounts" in values:
        thing_store.replace(s, row, thing_store.amounts_of(s, [row])[row.id], values["amounts"])
    s.expire(row)  # what the row is joined to (its activity, its saved food, its sets) is read again


def not_authorized(s: Session, user: User, by: str) -> dict | None:
    """consent_required for an account that may not change health data by this channel (weight._allowed); None when it
    may. A write asks it right after lock_user and check_write_limit."""
    from app.services import weight
    return None if weight._allowed(s, user, by) else weight._refused()


def opened(s: Session, user_id: int, by: str, consent_first: bool = False) -> tuple[User | None, dict | None]:
    """The person's account, locked for a log: (it, None), or (None, why nothing may be written): no account, then the write
    limit, then no consent. An import asks for the consent first."""
    user = lock_user(s, user_id)
    if user is None:
        return None, no_account()
    asks = (partial(check_write_limit, s, user.id), partial(not_authorized, s, user, by))
    err = next(filter(None, (ask() for ask in (reversed(asks) if consent_first else asks))), None)
    return (None, err) if err else (user, None)


def stated_time(user: User, value, on: date) -> tuple[datetime | None, dict | None]:
    """An entry's occurred_at: (the time, None), (None, None) when none was sent, or (None,
    invalid_date) for a time with no UTC offset, or one whose day in the person's zone is not the entry's date."""
    if value is None:
        return None, None
    try:
        instant = datetime.fromisoformat(value)
        if instant.utcoffset() is None or instant.astimezone(users.zone_for(user.time_zone)).date() != on:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return None, error("invalid_date", "The time does not match this local day.", "Give its UTC offset.")
    return instant, None


def entry_changed(row, drawn_at) -> dict | None:
    """entry_changed when the row changed after a web page drew it: drawn_at is the row's updated_at as that page
    held it, as ISO text. Missing or malformed: None, and the write runs as it would without it."""
    try:
        stale = row.updated_at > datetime.fromisoformat(drawn_at)
    except (TypeError, ValueError):
        return None
    if not stale:
        return None
    return error("entry_changed", "This entry changed since this page was drawn.",
                 "Open it again and make the change.")


def pair(old, new, quantity: str, unit: bool = True, units=None) -> tuple[str, str]:
    """A before and an after through formatting.show. When the two print the same at the shown step
    but the stored values differ, both show one more decimal (widened), so a change never reads as none:
    the rule a new best and the one it beat follow. units: the person's; judged in the shown unit."""
    shown = (formatting.show(old, quantity, unit=unit, units=units),
             formatting.show(new, quantity, unit=unit, units=units))
    if shown[0] == shown[1] and old != new:
        return (formatting.show(old, quantity, widened=True, unit=unit, units=units),
                formatting.show(new, quantity, widened=True, unit=unit, units=units))
    return shown


# ---------------------------------------------------------------- the person's units

WEIGHT_UNITS_NOTE = ("This weight was given in lb, and Spotter shows this person's weights in kg. Ask once whether to "
                     "show lb everywhere, and save the answer with update_settings: weight_unit lb, or kg to keep kg. "
                     "Either answer ends this note.")
DISTANCE_UNITS_NOTE = ("This distance was given in miles, and Spotter shows this person's distances in km. Ask once "
                       "whether to show miles everywhere, and save the answer with update_settings: distance_unit mi, "
                       "or km to keep km. Either answer ends this note.")


def units_note(user: User, sent_weight_lb: bool, sent_miles: bool) -> str | None:
    """The question to ask once (decision 12): the weight sentence when this write sent a weight in lb and the
    person has not chosen a weight unit, the distance sentence when it sent a distance or speed in miles and they
    have not chosen a distance unit, both joined by a space. None otherwise. Set only on a write that succeeded."""
    weight_set, distance_set = users.units_set(user)
    parts = ([WEIGHT_UNITS_NOTE] if sent_weight_lb and not weight_set else []) + (
        [DISTANCE_UNITS_NOTE] if sent_miles and not distance_set else [])
    return " ".join(parts) or None


def with_units_note(out: dict, user: User, sent_weight_lb: bool, sent_miles: bool) -> dict:
    """The result, with units_note when it has one. A refusal never carries it."""
    note = None if "error" in out else units_note(user, sent_weight_lb, sent_miles)
    if note:
        out["units_note"] = note
    return out


def sent(value) -> bool:
    """A value the caller sent: not None and not blank text."""
    return value is not None and not (isinstance(value, str) and not value.strip())


def in_range(value, field: str, lo: float, hi: float, fix: str, low_open: bool = False,
             quantity: str = "goal_target", places: int = 2) -> tuple[float | None, dict | None]:
    """A finite number from lo to hi (above lo when low_open), checked as sent, then kept at `places` decimals,
    halves away from zero (rules.keep), or an error carrying `fix`. quantity: how the range is shown in the
    message (app.formatting). A low-open range says so: "must be more than 0 and at most 666.67"."""
    number = to_float(value)
    if number is None:
        return None, error("invalid_field", f"{field} '{quote(value)}' is not a number.", fix)
    inside = lo < number <= hi if low_open else lo <= number <= hi
    if not inside and low_open:
        shown_lo, shown_hi = (formatting.show(x, quantity, unit=False) for x in (lo, hi))
        return None, error("invalid_field",
                           f"{field} {as_sent(value)} must be more than {shown_lo} and at most {shown_hi}.", fix)
    if not inside:
        return None, error("invalid_field", f"{field} {as_sent(value)} is outside {span(lo, hi, quantity)}.", fix)
    return keep(number, places), None


def already_there(entry_id: int, entry: dict, message: str) -> dict:
    """The refusal of a log for a day that holds one of its kind already, with the one there as it stands: a log adds and
    never takes a place, and what corrects an entry is edit_entry."""
    return {**rules.error("day_taken", message, "If this corrects it, send edit_entry with that id and the revision shown. "
                          "Nothing was written.", entry_id=entry_id), "entry": entry, "revision": entry["revision"]}

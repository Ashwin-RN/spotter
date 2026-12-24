"""The call log: one row per function call, from MCP and the web, and a safe way to describe a crash.

A row holds the function's name, when it started, how long it took, ok or an error code, the size of
the result and whose account it was. Never an argument's value and never a result: those are the person's
data. Beside them, the trace (contract trace.md):
    request_id   the request's own id (REQUEST_ID), set by main.RequestId; the X-Request-Id header
    caller       web or claude (CALLERS)
    tried        what was sent, as names and counts only (tried): only KNOWN_NAMES are written
    outcome      read, written, duplicate, preview, refused or failed, or repeat for a key sent again (outcome)
    step         where a failed call stopped, from its error code (step)
    frame        the innermost frame in app/ of a crash, as file:line function (frame_of)
    notes        fixed words Spotter's own code set during the call (note; noted reads one back), as key=word

A call's row is written in two steps, because the write limit counts these rows:
    start(function, started_at, user_id, caller, tried) -> row id    before the service runs: in_progress
    finish(row_id, ms, ok, error_code, result_bytes, ...)              after it: the outcome
So a write is counted from the moment it starts, and writes queued behind one another all see each
other. Both are synchronous and use the database: callers run them in a worker thread. A database
error is logged by type and swallowed: a lost row never costs the person their answer.

The account's number (consent-and-policy.md, K1: "Stop keeping my health data" and the delete leave these rows with
none). A call that was let in before the person stopped may write its row after the erase took the number off the rest,
so each row is written under a lock the erase waits for, and holds a number only while the person keeps health data here
(_account_of). finish() never touches the number.

Retention: a finished call deletes the rows older than CALL_LOG_DAYS, the first time after the process
starts and then at most once in SWEEP_HOURS (sweep). The same sweep deletes the write keys older than
KEY_HOURS (contract idempotency.md), at most once in KEY_SWEEP_HOURS, and on the call log's own clock the
entry versions older than VERSION_DAYS (contract edit-history.md) and the feedback older than FEEDBACK_DAYS
(contract feedback.md). The daily group ends by finishing every account whose delete was marked and stopped
(consent-and-policy.md, decision 18: account.finish_deletes). With the write keys, hourly, go the two shared food
caches (security part 2, D32, _delete_food_caches): a search, then a food, fetched from USDA more than
usda.CACHE_DAYS ago, a food only while no entry names it, hidden entries included. Besides the finished calls, a timer
in the app's lifespan (main.sweep_timer) starts a due sweep every SWEEP_RETRY_MINUTES while the server runs.

A call refused before it reaches an account (consent-and-policy.md, decision 19) is one row written finished by
refused_row: the function, the time and the refusal only.

The sweep runs beside the calls (contract hardening.md, D8): finish() writes the row and returns, and when a sweep
is due and none runs in this process, start_sweep starts one on a thread of its own (tests/conftest.py puts sweep
itself in its place, so every test sweeps inline). Each delete goes in batches of SWEEP_BATCH rows a statement, each
its own transaction, at most SWEEP_BATCHES a table a run; a table's batches stop at its first failure, with its one
line. A group (the daily three, the hourly keys) is marked swept only when none of its deletes failed and each ended
with a short batch; otherwise its last swept time stays and it is tried again SWEEP_RETRY_MINUTES on.

crash_text(exc) describes an exception by its type and its stack frames only. It never includes the
exception's message: a database error's message can carry the statement's values, which are the
person's data.
"""

import contextvars
import logging
import threading
import traceback
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, exists, select, tuple_, update

from app import db
from app.log_shape import table_word
from app.mcp_schemas import (
    FoodEntryIn, ImportFoodIn, ImportRowIn, ImportSetIn, LogPartIn, LogSetIn, MealItemIn, ProgramBlockIn,
    ProgramDayIn, RoutineLiftIn, SetIn,
)
from app.models import CallLog, EntryVersion, Feedback, FoodEntry, UsdaFood, UsdaSearch, User, WriteKey

log = logging.getLogger("spotter.calllog")

ERROR_CODE_MAX = 32  # the error_code column's length
IN_PROGRESS = "in_progress"  # a started row's error code until finish() records the outcome
TRIED_MAX, FRAME_MAX, NOTES_MAX = 400, 128, 128  # the columns' lengths
CALL_LOG_DAYS = 90
SWEEP_HOURS = 24
KEY_HOURS = 24  # how long a write's key is kept: an older row is absent, swept or not (services.common.lock_user)
KEY_SWEEP_HOURS = 1
VERSION_DAYS = 90  # how long an entry's version is kept: an older one is never put back, swept or not
FEEDBACK_DAYS = 365  # how long a note sent with send_feedback is kept, until the sweep after that
SWEEP_BATCH = 1000  # rows a delete statement of the sweep takes at most
SWEEP_BATCHES = 50  # statements a table takes at most in one sweep
SWEEP_RETRY_MINUTES = 10  # how soon a group whose sweep failed or stopped at the cap is due again
CALLERS = ("web", "claude")
# Spotter's nine tables: the one value tried writes (kind=food_entry), and an import's rows counted by kind.
TABLES = ("lift_session", "bodyweight", "measurement", "food_entry", "cardio_entry", "saved_food", "routine", "program",
          "goal")
# The functions whose kind names a table. Any other kind (a goal's, a measurement's) is a name only. Their kind is
# read as its table word (log_shape.table_word, log-and-guide.md decision 52), as the service reads it: lifts is
# written kind=lift_session.
TABLE_KINDS = frozenset({"edit_entry", "delete_entry", "restore_entry"})
# Every argument name of the MCP functions, and every field of their input models. tried writes no other name.
# The owner's three left MCP (owner-pages.md), and their inputs' names with them, but limit, which list_exercises and
# get_data take too.
KNOWN_NAMES = frozenset({
    "add_back_exercise_kcal", "allow_repeat", "avg_hr", "calorie_target_kcal", "category", "confirm",
    "date", "days", "description", "distance_km", "distance_mi", "distance_unit", "doing", "dry_run",
    "entries", "entry_id",
    "exercise", "expected", "goal_id", "grams_per_serving", "happened", "include_closed",
    "incline_pct", "kcal", "kcal_per_serving", "key", "kg", "kind", "lb", "length_unit", "lifts", "limit",
    "machine_kcal",
    "meal",
    "measurement_kind", "minutes", "name", "new_session", "notes", "query", "rows",
    "search",  # list_exercises' (exercise-list.md R8)
    "serving_label", "sets", "speed_kmh", "speed_mph", "start_value", "status", "target_cardio_minutes_per_week",
    "target_date",
    "target_sessions_per_week", "target_value", "text", "time_zone", "topic", "undo_edit", "value", "weight_unit",
    # get_data's (contract data-on-request.md, decision 21). The keys inside filters and totals are field names:
    # the known ones are written in braces, the rest counted in other[n].
    "area", "fields", "filters", "from_date", "to_date", "group_by", "totals", "order", "cursor",
    # log's (contract log-and-guide.md): its parts, a part's movement (LogPartIn below), and its details, whose keys are
    # the kinds' own field names, written in braces as get_data's filters are. guide's topic is send_feedback's.
    "parts", "details", "movement",
    # save_food's macros a serving and a meal's items (macros-and-asking.md). A food entry's macros and portion, which
    # edit_entry takes too, are FoodEntryIn's; an item's fields are MealItemIn's, below.
    "protein_g_per_serving", "carbs_g_per_serving", "fat_g_per_serving", "items",
    # update_settings' three daily goals in grams (macros-and-asking.md, P3).
    "protein_target_g", "carbs_target_g", "fat_target_g",
    # save_program's (routines-and-programs.md): a block's and a day's fields are ProgramBlockIn's and ProgramDayIn's.
    "start_on", "blocks",
}) | {name for model in (SetIn, LogSetIn, FoodEntryIn, ImportSetIn, ImportFoodIn, ImportRowIn, RoutineLiftIn, LogPartIn,
                         MealItemIn, ProgramBlockIn, ProgramDayIn)
       for name in model.model_fields}
# The step a failed call stopped at, by its error code. Any other code a service returns is the check.
STEPS = {"no_subject": "account", "signups_closed": "account", "no_account": "account",
         "account_suspended": "account",  # owner-accounts.md decision 14
         "consent_required": "account",  # consent-and-policy.md decision 10
         "not_allowed": "permission",
         "invalid_key": "key", "key_reused": "key", "already_done": "key",
         "too_many_reads": "limit", "too_many_writes": "limit", "too_many_imported": "limit",
         "too_much_feedback": "limit",
         "usda_off": "lookup", "usda_unavailable": "lookup",
         "entry_changed": "check",  # a web edit form older than the entry: the service's check under the lock
         "database_unavailable": "database", "internal_error": "crash"}
APP = Path(__file__).resolve().parent

# The request's id, for its length (main.RequestId). A worker thread reads its own copy.
REQUEST_ID: ContextVar[str | None] = ContextVar("spotter_request_id", default=None)
# The notes of the call running: a dict put in the context before its worker thread starts, so a note set
# in the thread reaches the row.
_NOTES: ContextVar[dict | None] = ContextVar("spotter_call_notes", default=None)
_swept: datetime | None = None
_swept_keys: datetime | None = None
_retry: datetime | None = None  # the daily group is not due before this: its last sweep failed or stopped at the cap
_retry_keys: datetime | None = None  # the same, for the write keys
_running = False  # a sweep started by start_sweep runs in this process now
_sweeping = threading.Lock()


def _share_statement(user_id: int):
    """The lock a foreign key to this person's row takes on Postgres. It waits for lock_user's, and lock_user's for it."""
    return select(User.id).where(User.id == user_id).with_for_update(read=True, key_share=True)


def _account_of(session, user_id: int | None, started_at: datetime) -> int | None:
    """The account number a call's row may hold: None for no account, for one that is gone, for one whose person has
    taken back the yes to keeping health data (box 2), and for a call that began before they last did. The first
    statement of the row's transaction. It holds the person's row, so that "Stop keeping my health data" and the delete,
    which lock that row first, come wholly before this one or wholly after it: before, and the take-back is read here;
    after, and they take the number off this row with the others. On Postgres it is the lock the row's foreign key takes
    as it is written (FOR KEY SHARE), so nothing waits here that did not wait there."""
    if user_id is None:
        return None
    from app.services import common, consent  # here: the services import this module

    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        held = session.execute(common.lock_statement(dialect, user_id)).rowcount == 1
    else:
        held = session.scalar(_share_statement(user_id)) is not None
    if not held:
        return None
    at, still = consent.stopped(session, user_id)
    return None if still or (at is not None and started_at <= at) else user_id


def start(function: str, started_at: datetime, user_id: int | None, caller: str | None = None,
          tried: str | None = None) -> int | None:
    """Store a call's row before it runs, committed at once. Returns its id, or None when the database
    cannot take it (the call still runs)."""
    try:
        with db.session_scope() as session:
            owner = _account_of(session, user_id, started_at)
            row = CallLog(function=function, started_at=started_at, ms=0, ok=False, error_code=IN_PROGRESS,
                          result_bytes=0, user_id=owner, request_id=REQUEST_ID.get(), caller=caller, tried=tried)
            session.add(row)
            session.flush()
            return row.id
    except Exception as exc:  # noqa: BLE001 - a lost row never costs the person their answer
        log.warning("The call log could not be written: %s", type(exc).__name__)
        return None


def refused_row(function: str, started_at: datetime, code: str, user_id: int | None = None) -> int | None:
    """Store a refused call's row, finished at once (consent-and-policy.md, decision 19): the function, the time and
    the refusal (its code, the step it names and the outcome refused) only. No request id, no caller, no tried, no
    notes, no frame; ms and result_bytes 0. No account for a caller the gate refused; user_id for the sparse row of an
    account over a limit in memory or suspended (security part 2, D3 and D4). Then a due sweep starts, as after any
    finished call. Returns its id, or None when the database cannot take it."""
    code = code[:ERROR_CODE_MAX]
    try:
        with db.session_scope() as session:
            owner = _account_of(session, user_id, started_at)
            row = CallLog(function=function, started_at=started_at, ms=0, ok=False, error_code=code, result_bytes=0,
                          user_id=owner, request_id=None, caller=None, tried=None, outcome="refused", step=step(code),
                          frame=None, notes=None)
            session.add(row)
            session.flush()
            row_id = row.id
    except Exception as exc:  # noqa: BLE001 - a lost row never costs the caller its answer
        log.warning("The call log could not be written: %s", type(exc).__name__)
        return None
    start_sweep()
    return row_id


def finish(row_id: int | None, ms: int, ok: bool, error_code: str | None, result_bytes: int,
           outcome: str | None = None, step: str | None = None, frame: str | None = None,
           notes: dict | None = None) -> None:
    """Record how the call ended on the row start() wrote, then start a due sweep beside the call (start_sweep).
    Nothing to do when start() wrote none."""
    if row_id is None:
        return
    code = error_code[:ERROR_CODE_MAX] if isinstance(error_code, str) else None
    noted = " ".join(f"{key}={word}" for key, word in (notes or {}).items())[:NOTES_MAX] or None
    try:
        with db.session_scope() as session:
            session.execute(update(CallLog).where(CallLog.id == row_id).values(
                ms=ms, ok=ok, error_code=code, result_bytes=result_bytes, outcome=outcome, step=step,
                frame=frame, notes=noted))
    except Exception as exc:  # noqa: BLE001 - a lost outcome never costs the person their answer
        log.warning("The call log could not be written: %s", type(exc).__name__)
        return
    start_sweep()


def _due(swept: datetime | None, hours: int, retry: datetime | None, now: datetime) -> bool:
    """A group is due when it has never swept in this process or its hours have passed, and no retry time of its own
    lies ahead."""
    return (swept is None or now - swept >= timedelta(hours=hours)) and (retry is None or retry <= now)


def _due_now(now: datetime) -> tuple[bool, bool]:
    """(the daily group is due, the keys are due). Read under _sweeping."""
    return _due(_swept, SWEEP_HOURS, _retry, now), _due(_swept_keys, KEY_SWEEP_HOURS, _retry_keys, now)


def start_sweep() -> None:
    """Start the sweep on a thread of its own, when a group is due and no sweep started here still runs. The call
    that finished never waits on it. tests/conftest.py puts sweep in its place. The thread runs in a fresh context
    that holds only the app's Admission (common.ADMISSION), so the clean-up has it (security part 2, D1, and the
    remembered deletes of D16) and nothing else of the call that started it: not its needs (common.CALL), which
    lock_user would check again against an account the clean-up deletes (D6), not its key claim, not its request id."""
    global _running
    from app.services import common  # here: the services import this module

    with _sweeping:
        if _running or not any(_due_now(db.utcnow())):
            return
        _running = True
    try:
        fresh = contextvars.Context()
        fresh.run(common.ADMISSION.set, common.ADMISSION.get())
        threading.Thread(target=fresh.run, args=(_sweep_beside,), daemon=True).start()
    except BaseException:
        with _sweeping:
            _running = False
        raise


def _sweep_beside() -> None:
    """The thread start_sweep starts: the sweep, then the next one may start."""
    global _running
    try:
        sweep()
    finally:
        with _sweeping:
            _running = False


def sweep() -> None:
    """Delete the rows older than CALL_LOG_DAYS, the entry versions older than VERSION_DAYS and the feedback older
    than FEEDBACK_DAYS: the first time, then at most once in SWEEP_HOURS. And the write keys older than KEY_HOURS:
    the first time, then at most once in KEY_SWEEP_HOURS. Each delete goes in batches, each its own transaction, so
    one that fails never costs another. A failure is logged by type and swallowed. A group is marked swept only when
    every delete of it finished; otherwise it is due again SWEEP_RETRY_MINUTES on (the module notes)."""
    global _swept, _swept_keys, _retry, _retry_keys
    now = db.utcnow()
    with _sweeping:
        calls, keys = _due_now(now)
    retry = now + timedelta(minutes=SWEEP_RETRY_MINUTES)
    if calls:
        done = [_delete_old("call log", CallLog.started_at, now - timedelta(days=CALL_LOG_DAYS)),
                _delete_old("entry versions", EntryVersion.created_at, now - timedelta(days=VERSION_DAYS)),
                _delete_old("feedback", Feedback.created_at, now - timedelta(days=FEEDBACK_DAYS))]
        with _sweeping:
            if all(done):
                _swept, _retry = now, None
            else:
                _retry = retry
        _finish_deletes()
    if keys:
        done = all([*_delete_expired(now),
                    _delete_old("write keys", WriteKey.created_at, now - timedelta(hours=KEY_HOURS)),
                    *_delete_food_caches(now)])
        with _sweeping:
            if done:
                _swept_keys, _retry_keys = now, None
            else:
                _retry_keys = retry


def _delete_expired(now: datetime) -> list[bool]:
    """The switched stores' part of the hourly group: what has ended, and the versions older than VERSION_DAYS. Each
    clean-up stands alone: one that fails is named in the log by its error's type and costs no other its turn. True for
    each that finished. The ended imports go first, one account at a time in the order cancel takes its locks (the
    account, its batches, then their proposals and staged rows): what a preview made is taken back, then its batch goes.
    Then the questions whose time is over, before the proposals they ask about. A question a person was offered goes at
    its own age, and the last of each stay (asks.over)."""
    from app import fitness_store, measure_store, memory_store, shape_store, weight_store

    if not weight_store.active():
        return []
    versions = now - timedelta(days=VERSION_DAYS)
    tables = [("proposals", weight_store.pending, weight_store.pending.c.expires_at <= now),
              ("receipts", weight_store.receipts, weight_store.receipts.c.expires_at <= now),
              ("weigh-in versions", weight_store.history, weight_store.history.c.at <= versions)]
    if measure_store.active():  # its table is there only from 0024
        tables.append(("measurement versions", measure_store.history, measure_store.history.c.at <= versions))
    if any(fitness_store.active(domain) for domain in fitness_store.DOMAINS):  # there from 0025
        kept = fitness_store.revisions  # every switched kind's versions; plan_change is never swept
        tables.append(("switched entry versions", kept, kept.c.created_at <= versions))
    if fitness_store.active("memory"):  # a note's versions, there from 0028; a note itself never
        tables.append(("note versions", memory_store.revisions, memory_store.revisions.c.at <= versions))
    if shape_store.active():  # there from 0036
        from app.services import asks  # here: the services import this module
        tables.append(("questions asked", asks.Asked, asks.over(now - timedelta(days=asks.KEPT_DAYS))))
    return [_end_imports(), _close_questions(now), *(_delete_batches(*each) for each in tables)]


def _end_imports() -> bool:
    """The ended imports (import_file.end_expired). False when any account's step failed."""
    from app.services import import_file  # here: the services import this module

    try:
        return import_file.end_expired()
    except Exception as exc:  # noqa: BLE001 - the sweep never fails a call
        log.warning("The ended imports could not be swept: %s", type(exc).__name__)
        return False


def _close_questions(now: datetime) -> bool:
    """The receipts whose question's time is over, closed (weight.close) in batches as _delete_batches': a closed one
    asks nothing, so the next batch picks others."""
    from app import weight_store
    from app.services import weight  # here: the services import this module

    c = weight_store.receipts.c
    over = (c.proposal.is_not(None), c.held_until <= now)

    def close(session) -> int:
        batch = _batch((c.user_id, c.key), *over)
        return weight.close(session, *over, tuple_(c.user_id, c.key).in_(batch))

    return _in_batches("ended questions", close)


def _finish_deletes() -> None:
    """The daily group's last step (consent-and-policy.md, decision 18): every marked account's delete, tried again.
    Its outcome does not mark the group: a marked account left now waits for the next start, the next daily group or
    the person's next sign-in. A failure is logged by type and frames, and swallowed."""
    from app.services import account  # here: the services import this module

    try:
        account.finish_deletes()
    except Exception as exc:  # noqa: BLE001 - the sweep never fails a call
        log.warning("The marked accounts could not be finished: %s", crash_text(exc))


def _delete_old(what: str, column, before: datetime) -> bool:
    """One of the sweep's deletes: the rows of the column's table older than `before` (_delete_batches)."""
    return _delete_batches(what, column.class_, column < before, lock=False)


def _batch(key, *over, lock: bool = True):
    """The keys of one batch, with lock each row locked as it is picked. A clean-up holds no account's lock, so it
    passes over a row another transaction holds and never waits for one: it cannot stand in a ring of waits with a
    person's own write. The next sweep takes what this one passed over. (SQLite has one writer at a time and no such
    lock.)"""
    batch = select(*key).where(*over).order_by(*key).limit(SWEEP_BATCH)
    return batch.with_for_update(skip_locked=True) if lock else batch


def _delete_batches(what: str, held, over, lock: bool = True) -> bool:
    """The rows of a model or a table that `over` picks, by its own key, whatever its columns are. In batches. lock:
    _batch's; the clean-ups of the call log, the entry versions, the feedback and the write keys take none (_delete_old)."""
    key = list(getattr(held, "__table__", held).primary_key.columns)
    row = key[0] if len(key) == 1 else tuple_(*key)

    def drop(session) -> int:
        batch = _batch(key, over, lock=lock)
        return session.execute(delete(held).where(row.in_(batch))
                               .execution_options(synchronize_session=False)).rowcount

    return _in_batches(what, drop)


def _in_batches(what: str, work) -> bool:
    """work(session) -> the rows it took, at most SWEEP_BATCH: run at most SWEEP_BATCHES times, each in its own
    transaction. True when it finished: a batch came back short. False at the cap, or at the first failure, which is
    logged by type and stops this clean-up's batches."""
    for _ in range(SWEEP_BATCHES):
        try:
            with db.session_scope() as session:
                gone = work(session)
        except Exception as exc:  # noqa: BLE001 - the sweep never fails a call
            log.warning("The %s could not be swept: %s", what, type(exc).__name__)
            return False
        if gone < SWEEP_BATCH:
            return True
    return False


def _delete_food_caches(now: datetime) -> list[bool]:
    """D32: the two shared food caches, searches then foods, fetched more than usda.CACHE_DAYS ago (the age past which
    neither is used, and both are fetched again). A food stays while any entry names it, hidden entries included. A
    search stores its foods with its own time, so a food a kept search names is never older than it and stays; a
    cached search whose food went anyway is fetched again (usda.search). Each half: True when it finished."""
    from app.services import usda  # here: the services import this module

    from app import fitness_store

    before = now - timedelta(days=usda.CACHE_DAYS)
    eaten = fitness_store.pick(FoodEntry)  # the entries of the store in use name the foods
    named = exists().where(eaten.usda_fdc_id == UsdaFood.fdc_id)
    return [_delete_cache("food searches", UsdaSearch.query_key, UsdaSearch.fetched_at, before),
            _delete_cache("foods", UsdaFood.fdc_id, UsdaFood.fetched_at, before, ~named)]


def _delete_cache(what: str, key, column, before: datetime, *where) -> bool:
    """One food cache's delete, batched as _delete_old's (SWEEP_BATCH rows a transaction, at most SWEEP_BATCHES), in two
    statements a transaction (D32): the pick, locked and skipping any row another transaction holds (a food a write
    holds is left for a later run), then the delete of the picked rows with the age and every other condition checked
    again on each row, so one fetched again or named by an entry since the pick stays. The delete runs even when the
    pick is empty. SQLite ignores the locks. A failure is logged by type and stops the table's batches."""
    for _ in range(SWEEP_BATCHES):
        try:
            with db.session_scope() as session:
                picked = list(session.scalars(sweep_pick(key, column, before, *where)))
                session.execute(sweep_delete(key, picked, column, before, *where))
        except Exception as exc:  # noqa: BLE001 - the sweep never fails a call
            log.warning("The %s could not be swept: %s", what, type(exc).__name__)
            return False
        if len(picked) < SWEEP_BATCH:
            return True
    return False


def sweep_pick(key, column, before: datetime, *where):
    """D32: a batch of a cache's rows past `before`, locked for the delete, skipping any row another transaction
    holds (FOR UPDATE SKIP LOCKED on Postgres)."""
    return (select(key).where(column < before, *where).order_by(key).limit(SWEEP_BATCH)
            .with_for_update(skip_locked=True))


def sweep_delete(key, picked: list, column, before: datetime, *where):
    """D32: the picked rows, by their keys, each checked again for its age and the other conditions as it goes."""
    return (delete(key.class_).where(key.in_(picked), column < before, *where)
            .execution_options(synchronize_session=False))


def new_notes() -> dict:
    """A fresh notes dict for the call about to run, put in the current context. Returns it for finish()."""
    notes: dict = {}
    _NOTES.set(notes)
    return notes


def note(key: str, word: str) -> None:
    """Note a part that failed inside a call that went on, in Spotter's own fixed words. No call: nothing."""
    notes = _NOTES.get()
    if notes is not None:
        notes[key] = word


# Stage 8 diagnostics: the only labels a call's row may carry beside the notes above, each word checked. guide: the
# first 8 hex of a guide's sha256 version (the plateau guide's); ctx: asked, when an answer was asked for its fitting
# notes, never whether any went out (that would tell a person has notes); q: how many queries one get_data batched;
# cursor: first or next page of a read that pages. No note text, id or count of notes. Written only when the
# setting is on (Settings.diagnostic_labels) and every store is switched (mcp_server.Wrapper.diagnostics).
LABELS = {"guide": lambda word: len(word) == 8 and all(c in "0123456789abcdef" for c in word),
          "ctx": lambda word: word == "asked",
          "q": lambda word: word in ("1", "2", "3", "4", "5"),
          "cursor": lambda word: word in ("first", "next")}


def label(key: str, word: str) -> None:
    """Note one allowlisted label (LABELS) on the call running, when its word passes and the notes column has room
    for it whole; anything else notes nothing."""
    check = LABELS.get(key)
    if check is None or not isinstance(word, str) or not check(word) or room(key) < len(word):
        return
    note(key, word)


def noted(key: str) -> str | None:
    """The word noted under key in the call running, or None."""
    return (_NOTES.get() or {}).get(key)


def room(key: str) -> int:
    """The characters the notes column has left for the word of a note under key, after the other notes the call
    running holds (finish joins each as key=word, one space between): outside a call, or as its first note, the whole
    column less 'key='. log's kind= and word= are noted first, so a later note, such as the per-hand check's pair=,
    sizes itself to what they leave (log-and-guide.md)."""
    held = " ".join(f"{k}={word}" for k, word in (_NOTES.get() or {}).items() if k != key)
    return NOTES_MAX - len(held) - (1 if held else 0) - len(key) - 1


def unnote(key: str) -> None:
    """Take the note under key off the call running, to make room for another. No call, or no such note: nothing."""
    notes = _NOTES.get()
    if notes is not None:
        notes.pop(key, None)


def tried(function: str, sent, also=(), counted=(), inside=()) -> str:
    """What a call sent, as names and counts: the known names sent, sorted. A list is name[n], a list of objects
    name[n]{fields any item sent}, an object name{fields}; one level deep. kind shows its value when it is a table
    name and the function's kind is one (TABLE_KINDS), read as its table word, and a list of objects with kinds
    counts them by table (rows.kind{food_entry=2}). Any other name is counted in other[n], never written. Cut at a
    whole name past TRIED_MAX, ending " +more". also: top-level names known for this call only, beyond KNOWN_NAMES
    (the published names of the default surface): get_data's queries once every store has switched
    (mcp_server.Wrapper._tried), so its row carries the batch's count. counted: list names whose count a cut never
    loses: past TRIED_MAX, each one's name[n] goes first as a word of its own, and its fields follow among the other
    words as name{fields}, cut as they are. Within TRIED_MAX, and with counted empty, the words are as before. inside:
    names known for this call only, at the top and one level in: the fields of a kind of day (app/shapes.py), which the
    default surface does not publish."""
    also = (*also, *inside)
    other: set = set()
    heads: dict[str, tuple[str, str]] = {}  # a counted name: (its count word, its fields word or "")

    def known(item: dict) -> list[str]:
        other.update(k for k in item if k not in KNOWN_NAMES and k not in inside)
        return sorted(k for k in item if k in KNOWN_NAMES or k in inside)

    parts = []
    for name, value in (sent if isinstance(sent, dict) else {}).items():
        if name not in KNOWN_NAMES and name not in also:
            other.add(name)
        elif isinstance(value, list):
            items = [v for v in value if isinstance(v, dict)]
            inner = "{" + ",".join(sorted(set().union(*(known(v) for v in items)))) + "}" if items else ""
            parts.append((name, f"{name}[{len(value)}]{inner}"))
            if name in counted:
                heads[name] = (f"{name}[{len(value)}]", name + inner if inner else "")
            kinds = Counter(v.get("kind") for v in items if v.get("kind") in TABLES)
            if kinds:
                parts.append((name + ".kind", name + ".kind{" + ",".join(f"{k}={n}" for k, n in sorted(kinds.items()))
                              + "}"))
        elif isinstance(value, dict):
            parts.append((name, name + "{" + ",".join(known(value)) + "}"))
        else:
            if name == "kind" and function in TABLE_KINDS:
                value = table_word(value)
            table = name == "kind" and function in TABLE_KINDS and value in TABLES
            parts.append((name, f"kind={value}" if table else name))
    if other:
        parts.append(("other", f"other[{len(other)}]"))
    words = [word for _, word in sorted(parts)]
    if len(" ".join(words)) <= TRIED_MAX:
        return " ".join(words)
    kept: list[str] = [heads[name][0] for name, _ in sorted(parts) if name in heads]
    if kept:
        words = [heads[name][1] if name in heads else word for name, word in sorted(parts)]
        words = [word for word in words if word]
    for word in words:
        if len(" ".join([*kept, word, "+more"])) > TRIED_MAX:
            break
        kept.append(word)
    return " ".join([*kept, "+more"])


def did(result: dict | None) -> set[str]:
    """What a write's own answer says became of what it asked for: written, duplicate (there already), waiting (it
    waits for the person's answer, so nothing of it is written) or preview (dry_run). A call that holds items has one
    for each kind of row in it. Nothing for a refusal, or for work that did not finish. The one reading of an answer:
    the call's outcome, what a withheld answer says instead, and the first entry's offer all take it from here."""
    if result is None or "error" in result or "errors" in result:
        return set()
    rows = result["results"] if isinstance(result.get("results"), list) else [result]
    return {"waiting" if row.get("waiting") else "duplicate" if row.get("duplicate") is True
            else "preview" if row.get("dry_run") is True else "written" for row in rows}


def outcome(result: dict | None, write: bool, repeat: bool = False) -> str:
    """Whether the call did it, from the work's result: None when the work itself crashed or lost the database.
    repeat: a key sent again got its first answer back, and nothing ran. A new goal the guard did not set twice
    is a duplicate: its result has no duplicate field, so the call's own note says it (goal=duplicate)."""
    if repeat:
        return "repeat"
    if result is None:
        return "failed"
    if "error" in result or "errors" in result:
        return "refused"
    if not write:
        return "read"
    if noted("goal") == "duplicate":
        return "duplicate"
    done = did(result)
    if done & {"waiting", "preview"} and "written" not in done:
        return "preview"  # shown to the person, and nothing written until they answer
    return "duplicate" if done == {"duplicate"} else "written"


def step(error_code: str | None, reply: bool = False) -> str | None:
    """Where a failed call stopped, from its error code; reply when the work finished and only its answer
    failed. None on success."""
    if error_code is None:
        return None
    return "reply" if reply else STEPS.get(error_code, "check")


def frame_of(exc: BaseException) -> str | None:
    """The innermost frame of the exception that lies in app/, as services/food.py:306 day_numbers. No message."""
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        path = Path(frame.filename).resolve()
        if path.is_relative_to(APP):
            return f"{path.relative_to(APP).as_posix()}:{frame.lineno} {frame.name}"[:FRAME_MAX]
    return None


def crash_text(exc: BaseException) -> str:
    """The exception's type and where it was raised, one frame a line. No message, no source text."""
    frames = traceback.extract_tb(exc.__traceback__)
    lines = [f"  {frame.filename}:{frame.lineno} in {frame.name}" for frame in frames]
    return "\n".join([type(exc).__name__, *lines])

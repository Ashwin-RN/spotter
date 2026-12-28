"""An import written in parts (Stage 9, P6): a file the person mapped and said yes to is accepted whole, and a runner
writes it a part at a time after the request that accepted it.

The tables are migrations/import_v4.py's (0034): import_run (one per batch written in parts), import_rows (a large
send's rows until its yes), import_part (the plan's parts) and import_run_exercise (the exercises a plan names).

The plan path: the rows are stored (put_rows), the runner checks them (prepare, then bind: plan version v, its parts,
its reservations and its preview, behind a token of HOLD), the yes accepts that version (accept) in one transaction, and
the runner writes the parts (run_once). What an entry already there is given (imports._fills) goes in the part of its
day, checked with it, and is no entry of the plan's count or of the 24-hour window. The inline path: a page send that is small and every chat call is decided and
written in the confirming request; when that write would pass the 24-hour window or the account has an unfinished run,
the yes builds the plan from the decision it just checked (prepare(decision=...), bind(token=False), accept) and writes
nothing in the request. No request writes a part.

Lock order everywhere: the account (lock_user), then the stage hold (staging only), then the batch FOR UPDATE, then
the run FOR UPDATE, then parts FOR UPDATE by number. Every part runs on a fresh db.session_scope(), never inside
weight.atomic.

The runner (section 6.8): one thread a process (start), woken after a commit that gave it work (wake), turning one
run at a time (run_once): a check (_check), a write part (_write) or an undo part (_undo), each on its own claim
(generation) and its own transaction. A failure backs off (BACKOFF_MINUTES); only a write part pauses, at the fifth.
Section 5's constants, shapes and signatures are the interface the page (import_file) and the readers (import_history,
export, log) build on."""
import base64
import contextvars
import itertools
import json
import logging
import os
import socket
import threading
import time
import zlib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any, NotRequired, TypedDict

from sqlalchemy import and_, delete, event, exists, func, or_, select, union_all, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app import db, import_store, metrics, users
from app.models import Exercise, User
from app.services import imports, lifts

# ---------------------------------------------------------------- constants (section 5)

SMALL_ENTRIES = 2_000  # the inline path: a page send of at most this many entries,
SMALL_SETS = 10_000  # sets,
SMALL_ROWS = 2_000  # and rows (small)
PART_ENTRIES = 1_000  # a part's cost: its entries plus its replace ids, at most this
PART_SETS = 7_000  # and its sets at most this
DAY_MOST = 5_000  # one day of one kind over this many entries refuses the file whole
DAY_SETS = 7_000  # or over this many sets
ROWS_BYTES = 8 * 1024 * 1024  # the most mapped rows one import takes, in bytes (8 MiB, about 150,000 entries)
UNDO_PART = 2_000  # items one undo part takes back, unless one group is larger
REVIEW_DAYS = 30  # a review part settles as the person's entries after this many days
LEASE = timedelta(seconds=120)  # a write or undo part's claim
CHECK_LEASE = timedelta(seconds=900)  # a check's claim: it plans with no row lock held
BACKOFF_MINUTES = (1, 5, 15, 60)  # a failure's wait by attempt, then 60 minutes each
ACCOUNT_RECHECK = timedelta(minutes=15)  # a run paused for the account is checked again after this
POLL_SECONDS = 30  # the runner's longest wait with nothing due
JOIN_SECONDS = 30  # Runner.close waits this long for the thread
UNFINISHED = ("queued", "writing", "waiting", "paused", "undoing")  # run states of an import still being written

if DAY_MOST >= imports.IMPORT_LIMIT:  # so in production every part fits an empty window
    raise AssertionError("DAY_MOST must stay under imports.IMPORT_LIMIT.")


# ---------------------------------------------------------------- shapes (section 5; no package adds a field)

@dataclass(frozen=True)
class Decision:
    """The decide half of imports._run (imports.decide). out: exactly what imports._run(s, user, rows, True, units,
    bound=bound) answers today (summary, counts, failed, from, to, unknown_names, weight_review, imported_last_24h,
    import_limit, within_import_limit, ...). bound: the same dict _run fills today: namespace, choices, by, page,
    decided, failed, evidence, replaced."""
    out: dict
    bound: dict


@dataclass(frozen=True)
class Part:
    """One part of a plan. cost: its entries plus its replace ids (at most PART_ENTRIES, unless one day key goes
    alone). payload: a PartPayload, read from the JSON text bind stores (StoredPayload): a plan holds its parts as
    that text, never as a second copy of every unit's values beside the decision it was made from."""
    number: int
    entries: int
    sets: int
    cost: int
    from_date: date
    to_date: date
    payload: dict


@dataclass(frozen=True)
class Window:
    """What the preview's words need of the 24-hour window, worked out at plan time: now, the entries that fit the
    window now; later, the rest; next_at, when the first of the rest fits (None when all fit)."""
    now: int
    later: int
    next_at: datetime | None


@dataclass(frozen=True)
class Plan:
    """A candidate plan (prepare). exercises: (id, revision) of every exercise the plan names, own or shared, read in
    the plan's snapshot: a shared exercise's revision is None (shared exercises keep none of their own). today and
    zone: frozen at plan. preview: import_file._preview's dict at plan time, review on, dates as ISO text. first and
    last: the plan's dates (None with no entry)."""
    version: int
    parts: tuple[Part, ...]
    exercises: tuple[tuple[int, int | None], ...]
    entries: int
    sets: int
    rows: int
    today: date
    zone: str
    preview: dict
    first: date | None
    last: date | None
    window: Window


@dataclass(frozen=True)
class Receipt:
    """What accept, stop and keep_yours answer. batch: the batch's id. state: the run's state after the call.
    accepted: the yes was taken. entries: the plan's entries; written: those written so far; waiting: those the
    window holds back. next_at: when the runner next turns to it. error: a refusal's code, or None."""
    batch: int
    state: str
    accepted: bool
    entries: int
    written: int
    waiting: int
    next_at: datetime | None
    error: str | None = None


@dataclass(frozen=True)
class Progress:
    """A run as the page, the history and the export read it (progress). reason: a paused run's (stuck, account), else
    None. review: parts left for the person. undo_total and undo_done: an undo's items, 0 before one. first and last:
    the plan's dates."""
    state: str
    reason: str | None
    entries_total: int
    entries_written: int
    parts_total: int
    parts_done: int
    review: int
    next_at: datetime | None
    undo_total: int
    undo_done: int
    first: date | None
    last: date | None


@dataclass(frozen=True)
class Span:
    """The dates of the todo parts of an account's runs from queued to paused (writing_span), and those batches' ids."""
    first: date
    last: date
    batches: tuple[int, ...]


# A part's payload (section 4), as JSON: these shapes describe it; the payload itself stays a plain dict.

class Origin(TypedDict):
    namespace: str
    id: str


class PayloadDay(TypedDict):
    """A day key (kind, date, part) of a part. d: its number in the payload. part: a cardio entry's exercise id, a
    measurement's kind, else None. seen: every live entry of the key as [id, revision], sorted, read with the decision.
    keys: the entries the plan's source and duplicate-key look-ups returned for the day's units, as [kind, id], sorted:
    a source id names an entry of any kind (imports.source_entries), and an id alone is one kind's."""
    d: int
    kind: str
    date: str
    part: int | str | None
    seen: list[list[int]]
    keys: list[list]


class PayloadGroup(TypedDict):
    """The units a held day's "file" or "both" choice writes on one day key. g: numbered from 1 across the whole plan.
    replace: [id, revision] of exactly the entries imports._choose names in bound["replaced"]."""
    g: int
    d: int
    replace: list[list[int]]


class PayloadUnit(TypedDict):
    """One entry to write. k: the row's n as sent (the item's position). g: its group, or None. content: SHA-256.
    moment: when the file says it was, as ISO text, there only for a row dated by one (the item keeps it, with the run's
    zone). key_before: the key with the note the row had before its details were read (imports._row_keys), where it had
    another. values: frozen, in Spotter's units, by kind (section 4)."""
    k: int
    kind: str
    d: int
    g: int | None
    origin: Origin | None
    occurrence: int
    content: str
    moment: NotRequired[str]
    key_before: NotRequired[str]
    values: dict[str, Any]


class PayloadFill(TypedDict):
    """What a live entry of a day is given, as imports._fills found it. d: its day. id and revision: the entry's, held by
    its day's seen. said: what it was offered (imports.said_digest). start, details and sets: each there only with
    something in it."""
    d: int
    kind: str
    id: int
    revision: int
    date: str
    part: int | None
    said: str
    start: NotRequired[str]
    details: NotRequired[dict[str, Any]]
    sets: NotRequired[list[list]]


class PartPayload(TypedDict, total=False):
    """A part's payload: {"v": 1, "days": [...], "groups": [...], "units": [...]}, and "fills" with any to make. The plan's first part also holds
    exercises: [id, revision] of every exercise the plan names (Plan.exercises, a shared one's revision null), the one
    list the yes checks them all by (accept, _exercises_hold), shared ones included, which import_run_exercise does not
    hold."""
    v: int
    days: list[PayloadDay]
    groups: list[PayloadGroup]
    units: list[PayloadUnit]
    fills: list[PayloadFill]
    exercises: list[list]


class StoredPayload(Mapping):
    """A part's payload as the JSON text bind stores, read as its PartPayload on each look (each look parses it)."""
    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text

    def __getitem__(self, key):
        return json.loads(self.text)[key]

    def __iter__(self):
        return iter(json.loads(self.text))

    def __len__(self) -> int:
        return len(json.loads(self.text))

    def __repr__(self) -> str:
        return f"StoredPayload({len(self.text)} characters)"


def _payload_text(payload) -> str:
    return payload.text if isinstance(payload, StoredPayload) else _json(payload)


# What an ended import keeps of the file is only what is still read (the owner's word, 2026-12-23): a part's rows go in
# the transaction that ends it, and the preview's words and examples go at the yes.
ENDED = '{"v":1}'  # a part written or skipped: nothing reads its payload again


def _kept_payload(text: str) -> str:
    """A review part's payload once it is kept as the person's: its rows' numbers in the file, which the import page
    counts (import_history._rows_written), and no value."""
    return _json({"v": 1, "units": [{"k": unit["k"]} for unit in json.loads(text).get("units", [])]})


# ---------------------------------------------------------------- refusals and small helpers

Run, PartRow, Rows, RunExercise = import_store.Run, import_store.Part, import_store.Rows, import_store.RunExercise
log = logging.getLogger(__name__)

ROWS_CHUNK = 1_000  # rows one import_rows row holds
TOKEN_HOLD = timedelta(minutes=30)  # a plan's token: the page's preview life (import_file.HOLD)
DAY = timedelta(hours=imports.IMPORT_HOURS)
PAST = timedelta(seconds=1)  # a part waits until one second past the moment the window lets it in
SETTLE_EVERY = timedelta(minutes=1)  # the review settle step runs at most this often
DUE_AT_ONCE = 50  # runs one turn's select reads
ACCEPTED_STATES = ("queued", "writing", "waiting", "paused", "undoing", "done", "stopped")
WRITABLE = ("queued", "writing", "waiting")  # and paused for the account
WORKER = f"{socket.gethostname()[:20]}:{os.getpid()}"[:32]  # claimed_by: this process
WAKE = "import_parts_wake"  # a session's mark: a wake is registered on its commit


class Refused(Exception):
    """A file that is not planned: words says why, in the person's words. Nothing is written."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


class TooLarge(Refused):
    """A day of one kind past DAY_MOST entries or DAY_SETS sets: the file is refused whole (section 6.1)."""


def _count(n: int) -> str:
    return imports._count(n)


def _month(on) -> str:
    """'Jan': a month's first three letters from Spotter's own month names, never the machine's language."""
    from app import formatting
    return formatting._MONTHS[on.month - 1][:3]


def _day_words(on: date) -> str:
    """'3 Jan 2016': a day with its year, as the one-day refusal says it."""
    return f"{on.day} {_month(on)} {on.year}"


def when_words(moment: datetime | None, zone: str | None) -> str:
    """A moment as section 9 writes it, in the person's zone: "22 Dec, 2:05 pm". None: "now"."""
    if moment is None:
        return "now"
    local = moment.astimezone(users.zone_for(zone))
    hour = local.hour % 12 or 12
    return f"{local.day} {_month(local)}, {hour}:{local:%M} {'am' if local.hour < 12 else 'pm'}"


# The one rule for a day no real history holds (section 1, 6.1), wherever a file comes in: the page's send on both
# paths (import_file._stage) and every plan (prepare), the runner's check and a deferred yes included. Each row is
# counted on the day Spotter would store it (imports._date, a UTC timestamp read in the person's zone, as the import
# itself reads it), so the send's check and the plan's never disagree on which day a row falls.
DAY_KINDS = {"bodyweight": "weigh-ins", "measurement": "measurements", "lift_session": "lift sessions",
             "food_entry": "food entries", "cardio_entry": "cardio entries"}


def _dated_kind(r) -> str | None:
    """A sent row's kind when the row is one the size checks count (day_over, _sizes): an object whose kind is the
    text of one of DAY_KINDS and whose date is text. Anything else, a kind sent as a list or an object included, is
    left to the import's own row check, which refuses it in words: these checks run before it and assume no shape."""
    if not isinstance(r, dict):
        return None
    kind = r.get("kind")
    if not isinstance(kind, str) or kind not in DAY_KINDS or not isinstance(r.get("date"), str):
        return None
    return kind


def day_over(rows: list, user) -> str | None:
    """The refusal of a file one of whose days holds more than DAY_MOST entries of one kind, or more than DAY_SETS
    sets, in the contract's words (section 9), the first such day by date (entries before sets on one day); None when
    every day fits. Entries as sent: a food row one entry a food, any other row one; sets as the import counts them
    (imports._counted). A row whose date or kind is not one Spotter reads is left to its own refusal (_dated_kind)."""
    today = users.today_for(user)
    entries: dict[tuple, int] = {}
    sets: dict[date, int] = {}
    for r in rows:
        kind = _dated_kind(r)
        if kind is None:
            continue
        try:
            on, err = imports._date(r["date"], user, today, kind)
        except (ValueError, OverflowError):
            continue
        if on is None or err is not None:
            continue
        food = r.get("entries") if kind == "food_entry" else None
        entries[(on, kind)] = entries.get((on, kind), 0) + (len(food) if isinstance(food, list) else 1)
        if kind == "lift_session" and isinstance(r.get("sets"), list):
            sets[on] = sets.get(on, 0) + sum(imports._counted(x) for x in r["sets"])
    over = sorted([(on, 0, kind, n) for (on, kind), n in entries.items() if n > DAY_MOST]
                  + [(on, 1, "sets", n) for on, n in sets.items() if n > DAY_SETS])
    if not over:
        return None
    on, _, kind, n = over[0]
    noun, most = ("sets", DAY_SETS) if kind == "sets" else (DAY_KINDS[kind], DAY_MOST)
    return (f"{_day_words(on)} holds {_count(n)} {noun}. Spotter takes up to {_count(most)} for one day: no real day "
            "holds more. Nothing was saved.")


def _pk(table, user_id: int, batch_id: int):
    return and_(table.user_id == user_id, table.batch_id == batch_id)


def _run_row(s, user_id: int, batch_id: int, lock: bool = False):
    query = select(Run).where(_pk(Run, user_id, batch_id))
    return s.scalar(query.with_for_update() if lock else query)


def _batch_row(s, user_id: int, batch_id: int, lock: bool = False):
    B = import_store.Batch
    query = select(B).where(B.user_id == user_id, B.id == batch_id)
    return s.scalar(query.with_for_update() if lock else query)


def _release(run) -> None:
    run.claimed_by, run.claim_until = None, None


def _on(text) -> date:
    return text if isinstance(text, date) else date.fromisoformat(text)


def _iso(value):
    """JSON's default for a preview or a payload: a date or a moment as ISO text, a number as itself."""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _json(value) -> str:
    return json.dumps(value, separators=(",", ":"), default=_iso)


# ---------------------------------------------------------------- sizes, rows

def _sizes(rows: list) -> tuple[int, int]:
    """(entries, sets) a send holds as sent: a row of food one entry a food, any other row one entry; a session's sets
    as the import counts them (imports._counted)."""
    entries = sets = 0
    for r in rows:
        if isinstance(r, dict) and r.get("kind") == "food_entry" and isinstance(r.get("entries"), list):
            entries += max(1, len(r["entries"]))
        else:
            entries += 1
        if isinstance(r, dict) and r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            sets += sum(imports._counted(x) for x in r["sets"])
    return entries, sets


def small(rows: list) -> bool:
    """Whether a send takes the inline path: at most SMALL_ENTRIES entries, SMALL_SETS sets and SMALL_ROWS rows."""
    if len(rows) > SMALL_ROWS:
        return False
    entries, sets = _sizes(rows)
    return entries <= SMALL_ENTRIES and sets <= SMALL_SETS


def unfinished(s, user_id: int) -> bool:
    """Whether the account has a run queued, writing, waiting, paused or undoing (UNFINISHED)."""
    return s.scalar(select(Run.batch_id).where(Run.user_id == user_id, Run.state.in_(UNFINISHED)).limit(1)) is not None


def _pack(rows: list) -> str:
    return base64.b64encode(zlib.compress(_json(rows).encode("utf-8"))).decode("ascii")


def _unpack(text: str) -> list:
    return json.loads(zlib.decompress(base64.b64decode(text)).decode("utf-8"))


def put_rows(s, user_id: int, batch_id: int, rows: list) -> None:
    """A send's rows stored as import_rows chunks of up to 1,000 rows, file order, each the base64 of the zlib of the
    JSON list. A batch's earlier chunks go first."""
    table = import_store.row_chunks
    s.execute(delete(table).where(table.c.user_id == user_id, table.c.batch_id == batch_id))
    values = [dict(user_id=user_id, batch_id=batch_id, chunk=k, rows=len(some), payload=_pack(some))
              for k, some in enumerate((rows[at:at + ROWS_CHUNK] for at in range(0, len(rows), ROWS_CHUNK)), start=1)]
    for at in range(0, len(values), 20):  # a few chunks a statement: each holds up to 1,000 rows
        s.execute(table.insert(), values[at:at + 20])


def stage_rows(s, user_id: int, batch_id: int) -> list:
    """The send's rows back from import_rows, file order."""
    out = []
    for text in s.scalars(select(Rows.payload).where(_pk(Rows, user_id, batch_id)).order_by(Rows.chunk)):
        out += _unpack(text)
    return out


def _stored_rows(s, user_id: int, batch_id: int) -> "StoredRows":
    """stage_rows for the runner's check (P6 fix round, memory): a StoredRows, which keeps the chunks as stored and
    unpacks one at a time on each pass, so a check never holds the whole file decoded beside its decision and plan."""
    return StoredRows([(n, text) for n, text in s.execute(
        select(Rows.rows, Rows.payload).where(_pk(Rows, user_id, batch_id)).order_by(Rows.chunk))])


class StoredRows(Sequence):
    """A send's rows as stored (import_rows: (rows, packed text) a chunk): its length and file order, each pass over
    it unpacking one chunk at a time."""

    def __init__(self, chunks: list[tuple[int, str]]) -> None:
        self._chunks = chunks
        self._length = sum(n for n, _ in chunks)

    def __len__(self) -> int:
        return self._length

    def __iter__(self):
        for _, text in self._chunks:
            yield from _unpack(text)

    def __getitem__(self, at):
        if isinstance(at, slice):
            return list(self)[at]
        if at < 0:
            at += self._length
        if not 0 <= at < self._length:
            raise IndexError(at)
        for n, text in self._chunks:
            if at < n:
                return _unpack(text)[at]
            at -= n
        raise IndexError(at)


# ---------------------------------------------------------------- the plan (sections 4 and 6.1)

def _models() -> dict:
    return import_store.destinations()


def _part_column(kind: str):
    model = _models()[kind]
    return model.exercise_id if kind == "cardio_entry" else model.kind if kind == "measurement" else None


def _seen(s, user_id: int, keys, today: date) -> dict:
    """Every live entry of each day key (kind, date, part), as [id, revision] sorted: one chunked read a kind. A
    measurement's day is the day it counts on (measure.standing): today's holds any dated after it."""
    out = {key: [] for key in keys}
    by_kind: dict[str, set] = {}
    for kind, on, _ in out:
        by_kind.setdefault(kind, set()).add(on)
    for kind, dates in by_kind.items():
        model, column = _models()[kind], _part_column(kind)
        fields = [model.id, model.revision, model.date] + ([column] if column is not None else [])
        counts = kind == "measurement"
        for some in imports.chunks(dates):
            dated = or_(model.date.in_(some), model.date > today) if counts and today in some else model.date.in_(some)
            for row in s.execute(select(*fields).where(model.user_id == user_id, dated, model.deleted_at.is_(None))):
                key = (kind, metrics.on_or_before(row[2], today) if counts else row[2],
                       row[3] if column is not None else None)
                if key in out:
                    out[key].append([row[0], row[1]])
    return {key: sorted(found) for key, found in out.items()}


def _unit_exercises(unit: dict) -> set:
    values = unit["values"]
    if unit["kind"] == "lift_session":
        return {x[0] for x in values["sets"]}
    if unit["kind"] == "cardio_entry":
        return {values["exercise_id"]}
    return set()


def _origin_of(u: dict) -> tuple | None:
    return (u["origin"]["namespace"], u["origin"]["id"]) if u.get("origin") else None


def _keys_of(u: dict) -> tuple:
    """The duplicate keys a unit's entry may be stored under (imports._row_keys)."""
    return (u["values"]["dedupe_key"], *([u["key_before"]] if u.get("key_before") else ()))


def _depends(s, user_id: int, batch_id: int | None, units: list[dict]) -> dict:
    """(section 6.4 step 8b) The entries the source and duplicate-key look-ups find for these units, as (kind, id), by
    their day (unit's d). A source id by the one reading a preview decides by (imports.source_entries: an entry of any
    kind), a duplicate key within its own kind (imports.key_entries). batch_id: leave out the entries this batch
    wrote."""
    by_source = imports.source_entries(s, user_id, {_origin_of(u) for u in units if u.get("origin")})
    by_key: dict = {}
    for kind in imports.ORDER:
        keys = {key for u in units if u["kind"] == kind for key in _keys_of(u)}
        by_key.update({(kind, key): found for key, found in imports.key_entries(s, user_id, kind, keys).items()})
    if batch_id is not None:
        found = set().union(*by_source.values(), *by_key.values())
        ours = _written_by(s, user_id, batch_id, found)
    else:
        ours = set()
    out: dict = {}
    for u in units:
        pairs = set().union(*(by_key.get((u["kind"], key), ()) for key in _keys_of(u)))
        if u.get("origin"):
            pairs |= by_source.get(_origin_of(u), set())
        out.setdefault(u["d"], set()).update(pairs - ours)
    return out


def _written_by(s, user_id: int, batch_id: int, pairs: set) -> set:
    """The (kind, id) pairs among these that this batch wrote."""
    Item = import_store.Item
    out = set()
    by_kind: dict[str, set] = {}
    for kind, entry_id in pairs:
        by_kind.setdefault(kind, set()).add(entry_id)
    for kind, ids in sorted(by_kind.items()):
        for some in imports.chunks(ids):
            out |= {(kind, entry_id) for entry_id in s.scalars(select(Item.entry_id).where(
                Item.user_id == user_id, Item.batch_id == batch_id, Item.kind == kind, Item.entry_id.in_(some)))}
    return out


def _estimate_kg(s, user, to_write: list[dict], replaced: dict, today: date):
    """Body weight now as the inline write reads it for cardio (imports._write): body.current over the live
    weigh-ins less every weigh-in a group replaces, plus the plan's own, at today. None when no cardio needs it."""
    from app.services import body
    if not any(r["kind"] == "cardio_entry" and not r.get("kept") for r in to_write):
        return None
    gone = {entry_id for (kind, _, _), ids in replaced.items() if kind == "bodyweight" for entry_id, _ in ids}
    points = [row for row in body.weigh_ins(s, user.id, today) if row.id not in gone]
    own = [SimpleNamespace(date=r["date"], kg=r["kg"], occurred_at=r.get("at"), id=10 ** 18 + k)
           for k, r in enumerate(r for r in to_write if r["kind"] == "bodyweight")]
    merged = sorted(points + own, key=lambda row: body.reading_order(row, today))
    return body.current([(b.date, b.kg) for b in merged], today)


def _wait_until(times: list, extra: int, now: datetime, entries: int, limit: int) -> datetime | None:
    """When a part of `entries` fits the window (section 6.4 step 6): None now; else one second past the moment
    enough counted rows leave it. times: the rows counted, oldest first; extra: rows counted at now after them."""
    held = len(times) + extra
    if held + entries <= limit:
        return None
    if entries > limit:  # only a test's patched limit: the part waits for an empty window, then goes alone
        return None if held == 0 else (now if extra else times[-1]) + DAY + PAST
    at = held + entries - limit - 1
    return (times[at] if at < len(times) else now) + DAY + PAST


def _window_times(s, user_id: int, now: datetime) -> list:
    from app.services import common
    since = now - DAY
    admission = common.ADMISSION.get()  # D5: the imported rows an erase removed still count
    return sorted(imports._imported_since(s, user_id, since)
                  + (admission.carried("import", user_id, since) if admission is not None else []))


def _wait_at(s, user_id: int, now: datetime, entries: int, limit: int) -> datetime | None:
    """_wait_until for one part over the window's counted rows (_window_times), with no list of them held: their
    count first, then, only when the part does not fit, the one time it waits for, walked to in order (the database's
    rows merged with an erasure's carried times). The same answer as _wait_until(_window_times(...), 0, ...): a part's
    memory never grows with the window's 50,000 rows (P6 fix round)."""
    import heapq

    from app.services import common
    since = now - DAY
    admission = common.ADMISSION.get()  # D5: the imported rows an erase removed still count
    carried = sorted(admission.carried("import", user_id, since)) if admission is not None else []
    union = union_all(*imports.imported_queries(user_id, since)).subquery()
    held = s.scalar(select(func.count()).select_from(union)) + len(carried)
    if held + entries <= limit:
        return None
    if entries > limit:  # only a test's patched limit: the part waits for an empty window, then goes alone
        if held == 0:
            return None
        newest = max(x for x in (s.scalar(select(func.max(union.c.at))), *carried[-1:]) if x is not None)
        return newest + DAY + PAST
    at = held + entries - limit - 1  # under held: entries is at most limit
    found = s.execute(select(union.c.at).order_by(union.c.at).limit(at + 1).execution_options(yield_per=1_000))
    for k, moment in enumerate(heapq.merge(found.scalars(), carried)):
        if k == at:
            found.close()
            return moment + DAY + PAST
    raise AssertionError("the window's rows changed while the part read them")


def _window(times: list, now: datetime, sizes: list[int], limit: int) -> Window:
    fits, extra = 0, 0
    for entries in sizes:
        at = _wait_until(times, extra, now, entries, limit) if entries else None  # one that only fills waits for no room
        if at is not None:
            return Window(fits, sum(sizes) - fits, at)
        fits += entries
        extra += entries
    return Window(fits, 0, None)


def _in_order(r: dict) -> tuple:
    return (imports.ORDER.index(r["kind"]), r["date"], r.get("at") is None, r.get("at") or imports.NO_TIME,
            imports.adds(r), r["n"])


def _days(decision) -> tuple[list, dict, list, dict, dict]:
    """(rows to write in the order of work, those rows by day key, the day keys in plan order, the replaced ids by
    day key, the entries to fill by day key) of a decision: what prepare cuts into parts, and what window counts. A day
    with nothing but entries to fill has no rows."""
    bound = decision.bound
    to_write = sorted((r for r in bound["decided"] if r["outcome"] == "written"), key=_in_order)
    replaced = {(kind, _on(on), part): ids for kind, on, part, ids in bound.get("replaced", [])}
    days: dict[tuple, list] = {}
    for r in to_write:
        days.setdefault(imports.day_key(r), []).append(r)
    fills: dict[tuple, list] = {}
    for f in bound.get("fills", ()):
        fills.setdefault(imports.fill_key(f), []).append(f)
        days.setdefault(imports.fill_key(f), [])
    return to_write, days, sorted(days, key=imports.day_order), replaced, fills


def _cost(days: dict, replaced: dict, fills: dict, key) -> tuple[int, int, int]:
    """A day key's (entries, sets, cost): its cost is its entries plus the ids its group replaces (section 4) and the
    entries it fills."""
    entries = sum(imports._written_count(r) for r in days[key])
    sets = sum(len(r["keyed"]) for r in days[key] if key[0] == "lift_session")
    return entries, sets, entries + len(replaced.get(key, ())) + len(fills.get(key, ()))


def _cut(order: list, cost, limit: int) -> list[list]:
    """The day keys of each part, in plan order: whole day keys, a part's cost at most PART_ENTRIES, its entries at
    most the window's limit and its sets at most PART_SETS; a single larger day key goes alone (section 4)."""
    parts, current, held = [], [], [0, 0, 0]  # the open part's entries, sets and cost
    for key in order:
        entries, sets, spend = cost(key)
        if current and (held[2] + spend > PART_ENTRIES or held[0] + entries > limit or held[1] + sets > PART_SETS):
            parts.append(current)
            current, held = [], [0, 0, 0]
        current.append(key)
        held = [held[0] + entries, held[1] + sets, held[2] + spend]
    if current:
        parts.append(current)
    return parts


def window(s, user, decision) -> Window:
    """What the 24-hour window lets in of a decision's entries, part by part as prepare cuts them and the runner
    writes them (section 6.4 step 6), at the times the runner would read now: the one reckoning behind the preview's
    words, on the plan path (Plan.window) and on the inline path past the window alike."""
    _, days, order, replaced, fills = _days(decision)
    limit = imports.IMPORT_LIMIT
    sizes = [sum(_cost(days, replaced, fills, key)[0] for key in keys)
             for keys in _cut(order, lambda key: _cost(days, replaced, fills, key), limit)]
    now = db.utcnow()
    return _window(_window_times(s, user.id, now), now, sizes, limit)


def prepare(s, user, batch, rows, meta, choices, *, decision=None) -> Plan:
    """A candidate plan, nothing written: the rows decided by imports.decide (or decision, already decided by the
    caller), then the days with seen and keys, the groups, the units, the parts, the frozen cardio estimate, the
    exercises with their revisions, the preview and the window (sections 4 and 6.1). Refused (TooLarge for a day past
    DAY_MOST or DAY_SETS) when the rows cannot be planned. The preview is drawn only for a page's plan (its bound
    says page): a deferred chat yes is accepted in the request that bound it, and nobody reads its preview."""
    meta = meta or {}
    refused = day_over(rows, user)  # the one day rule, before anything is decided (day_over)
    if refused:
        raise TooLarge(refused)
    if decision is None:
        bound = {"namespace": meta.get("source"), "choices": choices, "by": "web", "page": True}
        decision = imports.decide(s, user, rows, meta.get("units") or {}, bound)
    if "error" in decision.out:
        raise Refused(f"{decision.out['message']} {decision.out.get('fix', '')}".strip())
    bound = decision.bound
    decided = bound["decided"]
    today, zone, now = users.today_for(user), user.time_zone, db.utcnow()
    numbered = imports.groups(decided)
    to_write, days, order, replaced, fills = _days(decision)
    kg = _estimate_kg(s, user, to_write, replaced, today)
    exercises = _exercise_revisions(s, _row_exercises(to_write))
    del to_write
    seen = _seen(s, user.id, order, today)
    limit = imports.IMPORT_LIMIT

    def cost(key):
        return _cost(days, replaced, fills, key)

    # Each part made whole and kept as the JSON text bind stores, before the next is made: the plan holds one part's
    # units as objects at a time, never every unit's values beside the decision (the check's memory, P6 fix round)
    parts = [_part(s, user.id, number, keys, days, seen, replaced, fills, numbered, kg, cost,
                   exercises if number == 1 else None)
             for number, keys in enumerate(_cut(order, cost, limit), start=1)]
    preview = {}
    if bound.get("page"):
        from app.services import import_file
        preview = json.loads(_json(import_file._preview(s, user, batch, decision.out, bound, meta, True, rows)))
    run = _run_row(s, user.id, batch.id)
    entries_total = sum(p.entries for p in parts)
    dates = [key[1] for key in order]
    return Plan(version=(run.plan_version if run is not None else 0) + 1, parts=tuple(parts), exercises=exercises,
                entries=entries_total, sets=sum(p.sets for p in parts), rows=len(rows), today=today, zone=zone,
                preview=preview, first=min(dates) if dates else None, last=max(dates) if dates else None,
                window=_window(_window_times(s, user.id, now), now, [p.entries for p in parts], limit))


def _row_exercises(to_write: list[dict]) -> set:
    """The exercise ids decided rows name: a session's sets' and a cardio entry's (what _unit_exercises reads of the
    units made from them)."""
    out = set()
    for r in to_write:
        if r["kind"] == "lift_session":
            out |= {x[0] for x in r["keyed"]}
        elif r["kind"] == "cardio_entry":
            out.add(r["exercise"].id)
    return out


def _part(s, user_id: int, number: int, keys: list, days: dict, seen: dict, replaced: dict, fills: dict, numbered: dict,
          kg, cost, exercises: tuple | None) -> Part:
    """A part of whole day keys, its units made from their decided rows (imports.unit_values, the cardio estimate
    frozen on kg), its days' keys looked up for its own units (_depends), kept as the JSON text bind stores: its
    payload numbers its days from 0; groups keep their plan numbers. exercises: the plan's (the first part only)."""
    payload: dict = {"v": 1, "days": [], "groups": [], "units": []}
    entries = sets = spend = 0
    for d, key in enumerate(keys):
        if key in numbered:
            payload["groups"].append({"g": numbered[key], "d": d, "replace": [list(x) for x in replaced.get(key, ())]})
        for r in days[key]:
            estimate = imports.cardio_estimate(r, kg) if r["kind"] == "cardio_entry" else None
            payload["units"].append({"k": r["n"], "kind": r["kind"], "d": d, "g": numbered.get(key),
                                     "origin": r.get("origin"), "occurrence": r["occurrence"],
                                     "content": r["content"],
                                     **({"moment": r["instant"]} if r["instant"] is not None else {}),
                                     **({"key_before": r["keys"][1]} if r["keys"][1:] else {}),
                                     "values": imports.unit_values(r, estimate)})
        e, x, c = cost(key)
        entries, sets, spend = entries + e, sets + x, spend + c
    found = _depends(s, user_id, None, payload["units"])
    payload["days"] = [{"d": d, "kind": key[0], "date": key[1].isoformat(), "part": key[2], "seen": seen[key],
                        "keys": [list(x) for x in sorted(found.get(d, ()))]} for d, key in enumerate(keys)]
    given = [{**f, "d": d} for d, key in enumerate(keys) for f in fills.get(key, ())]
    if given:
        payload["fills"] = given
    if exercises is not None:
        payload["exercises"] = [list(x) for x in exercises]
    return Part(number=number, entries=entries, sets=sets, cost=spend, from_date=min(k[1] for k in keys),
                to_date=max(k[1] for k in keys), payload=StoredPayload(_json(payload)))


def _exercise_revisions(s, ids: set) -> tuple:
    """(id, revision) of each exercise named, read now: a shared exercise's revision is None."""
    out = []
    for some in imports.chunks(ids):
        out += [(row.id, row.revision if row.user_id is not None else None) for row in s.execute(
            select(Exercise.id, Exercise.revision, Exercise.user_id).where(Exercise.id.in_(some)))]
    return tuple(sorted(out))


def _usable(s, user_id: int, ids) -> dict:
    """{id: revision} of the exercises among ids that are there, the person's or shared, and not retired."""
    out = {}
    for some in imports.chunks(set(ids)):
        out.update({row.id: (row.revision if row.user_id is not None else None) for row in s.execute(
            select(Exercise.id, Exercise.revision, Exercise.user_id).where(
                Exercise.id.in_(some), or_(Exercise.user_id.is_(None), Exercise.user_id == user_id),
                Exercise.retired.is_(False)))})
    return out


def _plan_holds(s, user, plan: Plan) -> bool:
    """Under the locks, before bind (6.1): every day key's live entries and every exercise as the plan read them."""
    days = {}
    for part in plan.parts:
        for day in part.payload["days"]:
            days[(day["kind"], _on(day["date"]), day["part"])] = day["seen"]
    if _seen(s, user.id, list(days), users.today_for(user)) != days:
        return False
    usable = _usable(s, user.id, [x for x, _ in plan.exercises])
    return all(x in usable and usable[x] == revision for x, revision in plan.exercises)


def bind(s, user, batch, plan, by, *, token=True) -> dict:
    """The plan saved as the run's next version: old parts deleted, its parts inserted, plan_version + 1, reservations
    replaced with their revisions, the preview, the counts, state ready. token True: a token by weight.pend with
    payload {operation, batch, digest, plan: <version>}, batch.proposal its hash, for 30 minutes and never past the
    rows' end (import_file.token_hold, the small preview's rule too). token False (the
    deferred small path): no token, batch.proposal as it is. Returns the preview dict. The caller holds the account,
    the batch and the run; a batch with no run yet (the deferred path) gets its run here."""
    now = db.utcnow()
    run = _run_row(s, user.id, batch.id, lock=True)
    if run is None:
        run = Run(user_id=user.id, batch_id=batch.id, state="checking", by=by, plan_version=0, created_at=now,
                  updated_at=now, generation=0, attempts=0, **dict.fromkeys(import_store.RUN_COUNTS, 0))
        s.add(run)
        s.flush()
    s.execute(delete(import_store.parts).where(import_store.parts.c.user_id == user.id,
                                               import_store.parts.c.batch_id == batch.id))
    for at in range(0, len(plan.parts), 50):  # a few parts a statement, each its stored text as the plan holds it
        s.execute(import_store.parts.insert(), [
            dict(user_id=user.id, batch_id=batch.id, number=p.number, state="todo", reason=None, entries=p.entries,
                 sets=p.sets, from_date=p.from_date, to_date=p.to_date, payload=_payload_text(p.payload), attempts=0)
            for p in plan.parts[at:at + 50]])
    reserved_table = import_store.run_exercises
    s.execute(delete(reserved_table).where(reserved_table.c.user_id == user.id,
                                           reserved_table.c.batch_id == batch.id))
    own = [dict(user_id=user.id, batch_id=batch.id, exercise_id=x, revision=revision)
           for x, revision in plan.exercises if revision is not None]
    if own:
        s.execute(reserved_table.insert(), own)
    # The plan's window rides with its preview (section 4: what the preview's words need), so the page says what the
    # runner will do, part by part, never a reckoning of its own
    preview = {**plan.preview, "window": {"now": plan.window.now, "later": plan.window.later,
                                          "next_at": plan.window.next_at}}
    if token:
        from app import weight_store
        from app.services import import_file, weight
        old = import_file._proposal_row(s, user.id, batch)
        if old is not None:
            pending = weight_store.pending
            s.execute(delete(pending).where(pending.c.user_id == user.id, pending.c.token == old.token))
        payload = {"operation": imports.KIND, "batch": batch.id, "digest": batch.source_digest, "plan": plan.version}
        # The rows' end bounds the token, as a small preview's (import_file.token_hold: one rule for both paths)
        made, ends = weight.pend(s, user, by, payload, [batch.id, plan.version],
                                 duration=import_file.token_hold(batch, TOKEN_HOLD, now))
        batch.proposal = imports._proposal(made)
        preview.update(version=batch.proposal, expires_at=ends.isoformat())
    run.state, run.reason, run.plan_version, run.accepted_version = "ready", None, plan.version, None
    run.rows_total, run.entries_total, run.sets_total = plan.rows, plan.entries, plan.sets
    run.entries_written, run.parts_total, run.parts_done, run.review_parts = 0, len(plan.parts), 0, 0
    run.today, run.zone, run.preview = plan.today, plan.zone, _json(preview)
    run.next_attempt_at, run.attempts, run.last_error, run.updated_at = None, 0, None, now
    _release(run)
    s.flush()
    return preview


# ---------------------------------------------------------------- the yes (section 6.3)

def _receipt(run, batch_id: int, accepted: bool, error: str | None = None, waiting: int = 0,
             next_at: datetime | None = None) -> Receipt:
    if run is None:
        return Receipt(batch_id, "none", False, 0, 0, 0, None, error)
    return Receipt(batch_id, run.state, accepted, run.entries_total, run.entries_written, waiting, next_at, error)


def _plan_exercises(s, user_id: int, batch_id: int) -> list[tuple]:
    """The plan's exercises as bind stored them (its first part's payload, PartPayload.exercises): (id, revision),
    a shared one's revision None. [] for a plan with no part."""
    text = s.scalar(select(PartRow.payload).where(_pk(PartRow, user_id, batch_id)).order_by(PartRow.number).limit(1))
    if text is None:
        return []
    return [(x[0], x[1]) for x in json.loads(text).get("exercises", [])]


def _exercises_hold(s, user_id: int, batch_id: int) -> bool:
    """Every exercise the plan names, own or shared, by the one rule bind's check (_plan_holds) and the write
    (_usable) apply: there, the person's or shared, not retired, and an own one at the plan's revision. The plan's own
    list (_plan_exercises) names the shared ones; the reservations (import_run_exercise) hold the own ones too."""
    R = RunExercise
    named = dict(_plan_exercises(s, user_id, batch_id))
    named.update(s.execute(select(R.exercise_id, R.revision).where(_pk(R, user_id, batch_id))).all())
    usable = _usable(s, user_id, named)
    return all(x in usable and usable[x] == revision for x, revision in named.items())


def _earlier(s, run) -> bool:
    """Whether an unfinished run of the account was accepted before this one (by accepted_at, then batch id)."""
    O = aliased(Run)
    query = select(O.batch_id).where(O.user_id == run.user_id, O.batch_id != run.batch_id, O.state.in_(UNFINISHED))
    if run.accepted_at is not None:
        query = query.where(O.accepted_at.is_not(None), or_(O.accepted_at < run.accepted_at, and_(
            O.accepted_at == run.accepted_at, O.batch_id < run.batch_id)))
    return s.scalar(query.limit(1)) is not None


def _saved_window(run) -> Window:
    """The window the plan worked out at bind (its preview's window, section 4): what a receipt says of the wait. The
    yes never reads the 24-hour window's times again under the account's lock: no caller reads a receipt's waiting or
    next_at for more than the plan's own reckoning (P6 fix round, F7)."""
    window = (json.loads(run.preview) if run.preview else {}).get("window") or {}
    at = window.get("next_at")
    return Window(window.get("now", 0), window.get("later", 0), datetime.fromisoformat(at) if at else None)


def accept(s, user, batch, version: int, by: str) -> Receipt:
    """The yes: accept exactly plan version, in the caller's transaction (account, batch, run held), or nothing. Never
    takes or reads a token (section 6.3). error: not_found (no run), already_done (accepted before), not_ready (not a
    staged batch with a ready plan), preview_changed (another version), expired (the rows ended), changed (an
    exercise the plan names changed: the run goes back to checking)."""
    return _accept(s, user, batch, version, by)


def _accept(s, user, batch, version: int, by: str, rows: list | None = None) -> Receipt:
    """accept, given the send's rows where the caller holds them (a chat yes); else read from the batch."""
    from app.services import import_file
    now = db.utcnow()
    run = _run_row(s, user.id, batch.id, lock=True)
    if run is None:
        return _receipt(None, batch.id, False, "not_found")
    if run.accepted_at is not None or batch.status in ("published", "undone"):
        return _receipt(run, batch.id, False, "already_done")
    if batch.status != "staged" or run.state != "ready":
        return _receipt(run, batch.id, False, "not_ready")
    if version != run.plan_version:
        return _receipt(run, batch.id, False, "preview_changed")
    if batch.expires_at is not None and batch.expires_at <= now:
        return _receipt(run, batch.id, False, "expired")
    if not _exercises_hold(s, user.id, batch.id):
        run.state, run.updated_at, run.next_attempt_at, run.attempts = "checking", now, None, 0
        _release(run)
        s.flush()
        wake(s)
        return _receipt(run, batch.id, False, "changed")
    if rows is None:
        rows = stage_rows(s, user.id, batch.id) or import_file._rows(s, user.id, batch.id)
    with s.no_autoflush:  # the state and accepted_at change together (ck_import_run_accepted)
        run.accepted_version, run.accepted_at, run.updated_at = run.plan_version, now, now
        run.state = "queued" if _earlier(s, run) else "writing"
        run.preview = _json({"window": json.loads(run.preview or "{}").get("window")})  # all _saved_window reads
    run.next_attempt_at, run.attempts = None, 0
    batch.status, batch.published_at = "published", now
    s.flush()
    s.execute(delete(import_store.row_chunks).where(import_store.row_chunks.c.user_id == user.id,
                                                    import_store.row_chunks.c.batch_id == batch.id))
    s.execute(delete(import_store.stages).where(import_store.stages.c.user_id == user.id,
                                                import_store.stages.c.batch_id == batch.id))
    import_file.published(s, user.id, batch, rows, hides=False)  # the hidden marks are kept once it is written
    wake(s)
    if run.state == "queued":
        return _receipt(run, batch.id, True, waiting=0, next_at=None)
    window = _saved_window(run)
    return _receipt(run, batch.id, True, waiting=window.later, next_at=now if window.now else window.next_at)


# ---------------------------------------------------------------- stop, keep yours, reads (sections 6.5, 6.6)

def stop(s, user, batch, code: str, by: str) -> Receipt:
    """Stop and undo, from queued, writing, waiting, paused or done; code must be import_undo._code(batch). Undoing
    answers progress; stopped answers nothing_to_undo (section 6.6). In the caller's write (the account held). A run
    with nothing written ends at once: the batch cancelled and what its preview made taken back. by: who asks. The run is
    theirs from here on, so every change of the undo says so, and it goes on while their channel may write."""
    from app.services import import_file, import_undo
    run = _run_row(s, user.id, batch.id, lock=True)
    if run is None or not isinstance(code, str) or code != import_undo._code(batch):
        return _receipt(run, batch.id, False, "not_found")
    if run.state == "undoing":
        return _receipt(run, batch.id, True)
    if run.state not in ("queued", "writing", "waiting", "paused", "done"):
        return _receipt(run, batch.id, False, "nothing_to_undo")
    now = db.utcnow()
    runs = import_store.runs
    s.execute(update(runs).where(runs.c.user_id == user.id, runs.c.batch_id == batch.id)
              .values(state="undoing", by=by, generation=runs.c.generation + 1, undo_group=0, undo_cursor=0,
                      stopped_at=now, reason=None, next_attempt_at=None, claimed_by=None, claim_until=None,
                      attempts=0, updated_at=now).execution_options(synchronize_session=False))
    parts = import_store.parts
    s.execute(update(parts).where(parts.c.user_id == user.id, parts.c.batch_id == batch.id,
                                  parts.c.state.in_(("todo", "review"))).values(state="skipped", reason=None, payload=ENDED)
              .execution_options(synchronize_session=False))
    Item = import_store.Item
    if s.scalar(select(Item.id).where(Item.user_id == user.id, Item.batch_id == batch.id).limit(1)) is None:
        batch.status = "cancelled"
        _unreserve(s, user.id, batch.id)  # first: a reserved exercise is in use, and the preview's own goes now
        import_file._undoes(s, user.id, batch)
        s.execute(update(runs).where(runs.c.user_id == user.id, runs.c.batch_id == batch.id)
                  .values(state="stopped", review_parts=0).execution_options(synchronize_session=False))
    else:
        s.execute(update(runs).where(runs.c.user_id == user.id, runs.c.batch_id == batch.id)
                  .values(review_parts=0).execution_options(synchronize_session=False))
        wake(s)
    s.flush()
    s.expire(run)
    return _receipt(run, batch.id, True)


def _unreserve(s, user_id: int, batch_id: int) -> None:
    table = import_store.run_exercises
    s.execute(delete(table).where(table.c.user_id == user_id, table.c.batch_id == batch_id))


def _settled_reservations(s, run) -> None:
    """A done run's reservations go once no todo or review part is left."""
    left = s.scalar(select(PartRow.id).where(_pk(PartRow, run.user_id, run.batch_id), PartRow.state.in_(("todo", "review")))
                    .limit(1))
    if left is None and run.state == "done":
        _unreserve(s, run.user_id, run.batch_id)


def keep_yours(s, user, batch, number: int) -> Receipt:
    """Review part number settled as the person's entries: review to kept (section 6.5). In the caller's write."""
    run = _run_row(s, user.id, batch.id, lock=True)
    if run is None:
        return _receipt(None, batch.id, False, "not_found")
    part = s.scalar(select(PartRow).where(_pk(PartRow, user.id, batch.id), PartRow.number == number).with_for_update())
    if part is None or part.state != "review":
        return _receipt(run, batch.id, True, "nothing_to_keep")
    part.state, part.payload = "kept", _kept_payload(part.payload)
    run.review_parts = max(0, run.review_parts - 1)
    run.updated_at = db.utcnow()
    s.flush()
    _settled_reservations(s, run)
    return _receipt(run, batch.id, True)


def progress(s, user_id: int, batch_id: int) -> Progress | None:
    """The batch's run as Progress, or None when the batch has no run. undo_total and undo_done: the entries the batch
    wrote or filled, and those an undo has taken back (reverted, as its items record it: one kept, expired or gone is decided
    but never taken back), once a stop started one."""
    run = _run_row(s, user_id, batch_id)
    if run is None:
        return None
    first, last = s.execute(select(func.min(PartRow.from_date), func.max(PartRow.to_date))
                            .where(_pk(PartRow, user_id, batch_id))).one()
    total = done = 0
    if run.stopped_at is not None:
        Item = import_store.Item
        mine = (Item.user_id == user_id, Item.batch_id == batch_id,
                or_(Item.outcome == "written", import_store.is_filled(Item)))
        total = s.scalar(select(func.count()).select_from(Item).where(*mine))
        done = s.scalar(select(func.count()).select_from(Item).where(*mine, Item.undo == "reverted"))
    return Progress(run.state, run.reason, run.entries_total, run.entries_written, run.parts_total, run.parts_done,
                    run.review_parts, run.next_attempt_at, total, done, first, last)


def writing_span(s, user_id: int) -> Span | None:
    """The dates of the todo parts of the account's runs queued, writing, waiting or paused, or None with none."""
    rows = s.execute(select(PartRow.batch_id, func.min(PartRow.from_date), func.max(PartRow.to_date))
                     .join(Run, and_(Run.user_id == PartRow.user_id, Run.batch_id == PartRow.batch_id))
                     .where(PartRow.user_id == user_id, PartRow.state == "todo",
                            Run.state.in_(("queued", "writing", "waiting", "paused")))
                     .group_by(PartRow.batch_id).order_by(PartRow.batch_id)).all()
    if not rows:
        return None
    return Span(min(r[1] for r in rows), max(r[2] for r in rows), tuple(r[0] for r in rows))


def reserved(s, user_id: int) -> set[int]:
    """The own exercise ids any candidate or unfinished plan of the account names (import_run_exercise)."""
    return set(s.scalars(select(RunExercise.exercise_id).where(RunExercise.user_id == user_id)))


SET_NAMES = ("exercise", "set_number", "weight_kg", "reps", "time_s", "distance_m")  # lift_sets.csv's, session_id out
CARDIO_NAMES = {"avg_hr": "avg_hr_bpm"}  # cardio_entries.csv's names for a unit's number fields


def unwritten(s, user_id: int) -> Iterator[list]:
    """The rows of import_unwritten.csv (the owner's ruling, 2026-12-21): batch_id, part, state, kind, date, values,
    one row an entry (a food row's each food its own), for every todo or review part of an accepted run (a preview
    never said yes to is not "still to write"), in batch, part and file order. values: the entry as a person reads it
    (public), as JSON text."""
    query = (select(PartRow.batch_id, PartRow.number, PartRow.state, PartRow.payload)
             .join(Run, and_(Run.user_id == PartRow.user_id, Run.batch_id == PartRow.batch_id))
             .where(PartRow.user_id == user_id, PartRow.state.in_(("todo", "review")), Run.accepted_at.is_not(None))
             .order_by(PartRow.batch_id, PartRow.number))
    # Every exercise the person may name, read once before the parts are read (a part never waits on another query)
    names = dict(s.execute(select(Exercise.id, Exercise.name).where(
        or_(Exercise.user_id.is_(None), Exercise.user_id == user_id))).all())
    for batch_id, number, state, text in s.execute(query.execution_options(yield_per=20)):
        payload = json.loads(text)
        dates = {day["d"]: day["date"] for day in payload["days"]}
        for unit in sorted(payload["units"], key=lambda u: u["k"]):
            for values in public(unit, names):
                yield [batch_id, number, state, unit["kind"], dates[unit["d"]],
                       json.dumps(values, sort_keys=True, separators=(",", ":"))]


def public(unit: dict, names: dict) -> list[dict]:
    """A unit's entries as a person reads them, one dict an entry, named as its kind's own export file names its
    columns: weights in kg, distances in km, an exercise by its name; no duplicate key, no internal id, no estimate's
    basis, a blank (None) left out. A food unit gives one entry a food."""
    from app.services import common
    kind, v = unit["kind"], unit["values"]
    if kind == "food_entry":
        return [_present({k: x for k, x in e.items() if k != "o"}) for e in v["entries"]]
    if kind == "bodyweight":
        out = {"kg": v.get("kg"), "occurred_at": v.get("at"), "notes": v.get("notes") or None}
    elif kind == "measurement":
        out = {**{name: v.get(name) for name in ("kind", "mode", "value", "unit", "original_value",
                                                "original_unit")},
               "notes": v.get("notes") or None}
    elif kind == "lift_session":
        out = {"notes": v.get("notes") or None,
               "sets": [_present({**dict(zip(SET_NAMES, (names.get(x[0]), n, *x[2:]))), **common.set_said(x)})
                        for x, n in zip(v.get("sets", []), lifts.set_numbers(v.get("sets", [])))],
               **_said(v)}
    else:
        out = {"exercise": names.get(v.get("exercise_id")), "notes": v.get("notes") or None,
               "estimated_kcal": v.get("estimated_kcal"),
               **{CARDIO_NAMES.get(f, f): v.get(f) for f in imports.cardio.NUMBER_FIELDS}, **_said(v)}
    return [_present(out)]


def _said(values: dict) -> dict:
    """What a unit says of the whole entry beside its numbers, by the names the export's columns have."""
    return {**values.get("details", {}), "original_time": values.get(imports.START)}


def _present(values: dict) -> dict:
    return {k: x for k, x in values.items() if x is not None}


# ---------------------------------------------------------------- the runner's turn (section 6.8)

_turns: dict[int, int] = {}  # each account's last turn, for fair turns between accounts (process memory)
_counter = itertools.count(1)
_settled_at: datetime | None = None
_current = None  # this process's Runner, which wake signals
_state = threading.Lock()


def _turnable():
    """The one rule for a run the runner may turn, all but its time (P6 fix round, F4): checking, queued, writing,
    waiting, paused for the account or undoing; a queued one with no unfinished run of the account accepted before it;
    a checking one with no unfinished run of the account. _due adds "now" (next_attempt_at and the claim passed);
    _until_next reads when the next of these comes due, so a run the runner never takes (paused stuck, queued behind
    another) never wakes it."""
    R, O = Run, aliased(Run)
    before_it = exists().where(O.user_id == R.user_id, O.batch_id != R.batch_id, O.state.in_(UNFINISHED),
                               O.accepted_at.is_not(None), or_(O.accepted_at < R.accepted_at, and_(
                                   O.accepted_at == R.accepted_at, O.batch_id < R.batch_id)))
    any_open = exists().where(O.user_id == R.user_id, O.state.in_(UNFINISHED))
    return and_(R.state.in_(("checking", "queued", "writing", "waiting", "paused", "undoing")),
                or_(R.state != "paused", R.reason == "account"),
                or_(R.state != "queued", ~before_it),
                or_(R.state != "checking", ~any_open))


def _due(s, now: datetime) -> list:
    """Up to DUE_AT_ONCE runs due now, the filter in SQL before the limit (finding 6), in a fixed order."""
    R = Run
    query = (select(R.user_id, R.batch_id, R.generation, R.state)
             .where(_turnable(),
                    or_(R.next_attempt_at.is_(None), R.next_attempt_at <= now),
                    or_(R.claim_until.is_(None), R.claim_until < now))
             .order_by(func.coalesce(R.accepted_at, R.created_at), R.user_id, R.batch_id).limit(DUE_AT_ONCE))
    return list(s.execute(query).all())


def _claim(pick, now: datetime) -> int | None:
    """The run claimed for this process (its own short transaction): the generation now ours, or None when another
    took it, or its state or due time changed, since it was read."""
    runs = import_store.runs
    lease = CHECK_LEASE if pick.state == "checking" else LEASE
    with db.session_scope() as s:
        done = s.execute(update(runs).where(
            runs.c.user_id == pick.user_id, runs.c.batch_id == pick.batch_id, runs.c.generation == pick.generation,
            runs.c.state == pick.state, or_(runs.c.next_attempt_at.is_(None), runs.c.next_attempt_at <= now),
            or_(runs.c.claim_until.is_(None), runs.c.claim_until < now))
            .values(claimed_by=WORKER, claim_until=now + lease, generation=runs.c.generation + 1)
            .execution_options(synchronize_session=False))
        return pick.generation + 1 if done.rowcount == 1 else None


def run_once(now=None) -> bool:
    """One turn of the runner: settle reviews, select the due runs, claim one and check, write or undo it. False when
    nothing was due (section 6.8)."""
    now = now or db.utcnow()
    settled = _settle(now)
    with db.session_scope() as s:
        due = _due(s, now)
    if not due:
        return settled
    with _state:
        turns = dict(_turns)
    pick = sorted(enumerate(due), key=lambda item: (turns.get(item[1].user_id, 0), item[0]))[0][1]
    generation = _claim(pick, now)
    if generation is None:
        return True
    with _state:
        _turns[pick.user_id] = next(_counter)
    if pick.state == "checking":
        _check(pick.user_id, pick.batch_id, generation, now)
    elif pick.state == "undoing":
        _undo(pick.user_id, pick.batch_id, generation, now)
    else:
        _write(pick.user_id, pick.batch_id, generation, now)
    return True


def run_until_idle(limit: int = 1000, now=None) -> int:
    """run_once until it answers False or limit turns are taken; the turns taken. Tests and tools only."""
    turns = 0
    while turns < limit and run_once(now):
        turns += 1
    return turns


def _failed(user_id: int, batch_id: int, generation: int, now: datetime, exc: BaseException, what: str,
            part_id: int | None = None) -> None:
    """A turn that raised, rolled back: in a new transaction, the run's attempts, its error's type name and its next
    try by BACKOFF_MINUTES. Only a write part's fifth failure pauses the run (stuck); a check or an undo backs off and
    never pauses (section 2)."""
    from app.services import common
    from app import calllog
    with db.session_scope() as s:
        if common.lock_user(s, user_id) is None:
            return
        run = _run_row(s, user_id, batch_id, lock=True)
        if run is None or run.generation != generation:
            return
        run.attempts += 1
        run.last_error = type(exc).__name__[:64]
        run.next_attempt_at = now + timedelta(minutes=BACKOFF_MINUTES[min(run.attempts, len(BACKOFF_MINUTES)) - 1])
        run.updated_at = now
        if what == "write" and run.attempts >= 5:
            run.state, run.reason = "paused", "stuck"
            log.warning("An import part failed 5 times; the run is paused.\n%s", calllog.crash_text(exc))
        if part_id is not None:
            s.execute(update(import_store.parts).where(import_store.parts.c.id == part_id)
                      .values(attempts=import_store.parts.c.attempts + 1))
        _release(run)


def _settle(now: datetime) -> bool:
    """Review parts whose 30 days are over, kept as the person's entries (section 6.5): at most once a minute, each
    run in its own transaction under its locks. True when one was settled."""
    global _settled_at
    with _state:
        if _settled_at is not None and _settled_at <= now < _settled_at + SETTLE_EVERY:
            return False
        _settled_at = now
    from app.services import common
    with db.session_scope() as s:
        due = sorted(set(s.execute(select(PartRow.user_id, PartRow.batch_id).where(
            PartRow.state == "review", PartRow.settles_at <= now)).all()))
    settled = False
    for user_id, batch_id in due:
        with db.session_scope() as s:
            if common.lock_user(s, user_id) is None or _batch_row(s, user_id, batch_id, lock=True) is None:
                continue
            run = _run_row(s, user_id, batch_id, lock=True)
            if run is None:
                continue
            for part in s.scalars(select(PartRow).where(_pk(PartRow, user_id, batch_id), PartRow.state == "review",
                                                     PartRow.settles_at <= now).order_by(PartRow.number).with_for_update()):
                part.state, part.payload = "kept", _kept_payload(part.payload)
                run.review_parts = max(0, run.review_parts - 1)
                settled = True
            s.flush()
            _settled_reservations(s, run)
    return settled


def restart_stuck() -> int:
    """At the runner's start: each run paused stuck gets one more try (section 2): writing, reason NULL, attempts 4
    (its next failure pauses it again), due at once and unclaimed. The runs changed."""
    runs = import_store.runs
    with db.session_scope() as s:
        return s.execute(update(runs).where(runs.c.state == "paused", runs.c.reason == "stuck").values(
            state="writing", reason=None, attempts=4, next_attempt_at=None, claimed_by=None, claim_until=None)
            .execution_options(synchronize_session=False)).rowcount


# ---------------------------------------------------------------- a check (section 6.1)

def _snapshot(s) -> None:
    """On PostgreSQL the check reads one REPEATABLE READ, READ ONLY transaction, as export.one_moment; SQLite as is."""
    if s.get_bind().dialect.name == "postgresql":
        s.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})


def _check(user_id: int, batch_id: int, generation: int, now: datetime) -> None:
    """The runner's check of a plan-path batch: planned in a snapshot with no lock, then bound under the locks when
    nothing it read has changed (up to 3 times decided again, then bound anyway: those days go to review at write).
    A day past DAY_MOST or DAY_SETS refuses the file whole, before anything is decided. A check that planned while
    another import of the account was accepted binds nothing: it is checked again once that one is done (section 2).
    A failure backs off, never pauses.

    Memory (P6 fix round): the rows are read a stored chunk at a time (_stored_rows), the plan keeps its parts as
    the text bind stores, and the decision is let go before the bind's transaction, which holds the plan alone."""
    from app.services import common, import_file
    assert db.transaction.get() is None
    try:
        for attempt in range(4):
            words = plan = None
            with db.session_scope() as s:
                _snapshot(s)
                batch, run = _batch_row(s, user_id, batch_id), _run_row(s, user_id, batch_id)
                if batch is None or run is None or run.generation != generation or run.state != "checking":
                    return
                user = s.get(User, user_id)
                rows = _stored_rows(s, user_id, batch_id)
                meta = import_file._meta(s, batch)
                bound = {"namespace": meta.get("source"), "choices": import_file._choices(s, user_id, batch_id),
                         "by": run.by, "page": True}
                try:
                    words = day_over(rows, user)
                    if words is None:
                        decision = imports.decide(s, user, rows, meta.get("units") or {}, bound)
                        namespace = imports._batch_namespace(meta.get("source"), bound["decided"])
                        six = {k: v for k, v in imports._six(bound["decided"], bound["failed"]).items()
                               if k != "excluded"}
                        in_file = import_file.counts_in_file(meta, bound["decided"], bound["failed"])
                        plan = prepare(s, user, batch, rows, meta, bound["choices"], decision=decision)
                except Refused as refused:
                    words = refused.words
                decision = bound = rows = None  # the bind holds the plan alone
            with db.session_scope() as s:
                user = common.lock_user(s, user_id)
                batch = _batch_row(s, user_id, batch_id, lock=True) if user is not None else None
                run = _run_row(s, user_id, batch_id, lock=True) if batch is not None else None
                if run is None or run.generation != generation or run.state != "checking":
                    return
                if plan is None:
                    _refuse(s, user_id, batch, words)
                    return
                if unfinished(s, user_id):  # another import was accepted while this one planned: after it
                    _release(run)
                    return
                if attempt < 3 and not _plan_holds(s, user, plan):
                    continue
                bind(s, user, batch, plan, run.by, token=True)
                batch.namespace = namespace
                for name, value in six.items():
                    setattr(batch, name, value)
                import_file.keep_file_counts(batch, in_file)  # the same counts in the file's rows, as _pend keeps
                wake(s)
                return
    except Exception as exc:  # noqa: BLE001 - any failure backs off; the type name alone is kept
        _failed(user_id, batch_id, generation, now, exc, "check")


def _refuse(s, user_id: int, batch, words: str) -> None:
    """A file refused at its check: the words kept on the batch's page details (page.refused) for the page to say,
    and the batch ended as an expired preview (import_file._clear: what it made taken back, its run and rows gone)."""
    from app.services import import_file
    page = json.loads(batch.page) if batch.page else {}
    batch.page = _json({**page, "refused": words})
    s.flush()
    import_file._clear(s, user_id, batch, "expired")
    for table in (import_store.run_exercises, import_store.row_chunks, import_store.runs):  # whatever _clear left
        s.execute(delete(table).where(table.c.user_id == user_id, table.c.batch_id == batch.id))


# ---------------------------------------------------------------- a write part (section 6.4)

def _write(user_id: int, batch_id: int, generation: int, now: datetime) -> None:
    """One part written, or nothing (section 6.4). A unique violation on an item reads the part again: done means
    another writer finished it. Any other failure backs off; a write part's fifth pauses the run (stuck)."""
    assert db.transaction.get() is None
    held: dict = {}
    try:
        with db.session_scope() as s:
            _write_in(s, user_id, batch_id, generation, now, held)
    except IntegrityError as exc:
        # Only the item's own unique indexes mean another writer may have finished this part; any other constraint is
        # a failure like any other, and backs off
        if not _item_unique(exc) or not _after_unique(user_id, batch_id, generation, held.get("part")):
            _failed(user_id, batch_id, generation, now, exc, "write", held.get("part"))
    except Exception as exc:  # noqa: BLE001 - any failure backs off; the type name alone is kept
        _failed(user_id, batch_id, generation, now, exc, "write", held.get("part"))


ITEM_UNIQUE = ("uq_import_item_place", "uq_import_item_updated")  # migrations/import_v4.py ITEM_INDEXES, unique ones
ITEM_UNIQUE_COLUMNS = ({"user_id", "batch_id", "position", "ordinal"}, {"user_id", "batch_id", "kind", "entry_id"})


def _item_unique(exc: IntegrityError) -> bool:
    """Whether a unique violation is on one of import_item's unique indexes (ITEM_UNIQUE): PostgreSQL names the
    index; SQLite names the table's columns ("UNIQUE constraint failed: import_item.user_id, ...")."""
    orig = getattr(exc, "orig", None)
    name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if name is not None:
        return name in ITEM_UNIQUE
    text = str(orig)
    if "UNIQUE constraint failed:" not in text:
        return False
    named = [x.strip() for x in text.split("UNIQUE constraint failed:", 1)[1].split(",")]
    return all(x.startswith("import_item.") for x in named) and {x.split(".", 1)[1] for x in named} in \
        ITEM_UNIQUE_COLUMNS


def _after_unique(user_id: int, batch_id: int, generation: int, part_id: int | None) -> bool:
    """After a unique violation on import_item, rolled back: under the locks, True (the claim released) when the part
    is done, written by another writer; False when it is not, a failure."""
    from app.services import common
    if part_id is None:
        return False
    with db.session_scope() as s:
        if common.lock_user(s, user_id) is None:
            return True
        _batch_row(s, user_id, batch_id, lock=True)
        run = _run_row(s, user_id, batch_id, lock=True)
        part = s.scalar(select(PartRow).where(PartRow.id == part_id).with_for_update())
        if run is None or part is None:
            return True
        if part.state != "done":
            return False
        if run.generation == generation:
            _release(run)
        return True


def _open_part(s, user_id: int, batch_id: int, generation: int, now: datetime, undoing: bool):
    """The one opening of a part, a write's and an undo's: (user, batch, run) under their locks, or None when there is
    nothing to do now: the account is erased, another turn won, the run is in another state, it waits for an earlier
    import, or the account may not write. Then nothing of it is changed and it is asked again after ACCOUNT_RECHECK: a
    write is paused for the account, an undo stays undoing and waits."""
    from app.services import common, weight
    user = common.lock_user(s, user_id)
    if user is None:
        return None  # erased: its runs went with it
    batch = _batch_row(s, user_id, batch_id, lock=True)
    run = _run_row(s, user_id, batch_id, lock=True) if batch is not None else None
    if run is None or run.generation != generation:
        return None  # an undo, an erasure or another runner won
    if not (run.state == "undoing" if undoing else
            run.state in WRITABLE or (run.state == "paused" and run.reason == "account")):
        return None
    if run.state == "queued" and _earlier(s, run):
        _release(run)
        return None
    if not weight._allowed(s, user, run.by):
        if not undoing:
            run.state, run.reason = "paused", "account"
        run.next_attempt_at, run.updated_at = now + ACCOUNT_RECHECK, now
        _release(run)
        return None
    run.next_attempt_at = None
    return user, batch, run


def _write_in(s, user_id: int, batch_id: int, generation: int, now: datetime, held: dict) -> None:
    opened = _open_part(s, user_id, batch_id, generation, now, undoing=False)
    if opened is None:
        return
    user, batch, run = opened
    run.state, run.reason, run.updated_at = "writing", None, now
    part = s.scalar(select(PartRow).where(_pk(PartRow, user_id, batch_id), PartRow.state == "todo").order_by(PartRow.number)
                    .limit(1).with_for_update())
    if part is None:
        _finish(s, user_id, batch, run, now)
        return
    at = _wait_at(s, user_id, now, part.entries, imports.IMPORT_LIMIT) if part.entries else None
    if at is not None:
        run.state, run.next_attempt_at = "waiting", at
        _release(run)
        return
    held["part"] = part.id
    written = _write_payload(s, user, batch, run, part, json.loads(part.payload), now)
    part.state, part.done_at, part.attempts, part.payload = "done", now, 0, ENDED
    run.parts_done += 1
    run.entries_written += written
    run.attempts, run.last_error, run.next_attempt_at = 0, None, None
    s.flush()
    if s.scalar(select(PartRow.id).where(_pk(PartRow, user_id, batch_id), PartRow.state == "todo").limit(1)) is None:
        _finish(s, user_id, batch, run, now)
        return
    _release(run)


def _finish(s, user_id: int, batch, run, now: datetime) -> None:
    """No todo part left (step 10): done, its hidden marks kept (import_file._published_hides), the reservations kept
    while a review part remains."""
    from app.services import import_file
    run.state, run.done_at, run.reason, run.next_attempt_at, run.updated_at = "done", now, None, None, now
    _release(run)
    s.flush()
    import_file._published_hides(s, user_id, batch)
    _settled_reservations(s, run)


def _drift(s, user_id: int, batch_id: int, kind: str, seen: list, live: list) -> str:
    """Why a day's live entries differ from the plan's seen (6.4 step 8): earlier_import when every entry the plan saw
    is still there at its revision and every new live entry is one another batch of the account wrote; else changed
    (an entry the plan saw edited, deleted or turned, or a new one logged by hand)."""
    before = {entry_id: revision for entry_id, revision in seen}
    now = {entry_id: revision for entry_id, revision in live}
    if any(now.get(entry_id) != revision for entry_id, revision in before.items()):
        return "changed"
    new = set(now) - set(before)
    Item = import_store.Item
    theirs = set()
    for some in imports.chunks(new):
        theirs |= set(s.scalars(select(Item.entry_id).where(Item.user_id == user_id, Item.batch_id != batch_id,
                                                            Item.kind == kind, Item.outcome == "written",
                                                            Item.entry_id.in_(some))))
    return "earlier_import" if new and new <= theirs else "changed"


def _write_payload(s, user, batch, run, part, payload: dict, now: datetime) -> int:
    """Steps 7 to 9 for one part: days whose exercise is gone, whose live entries moved, or whose source or key was
    written since the plan go to review parts of their own, whole with their groups; the rest is written, each group's
    replaced entries first, and then the entries of its days that are filled. The part counts what it wrote. Returns the
    entries written."""
    days = {day["d"]: day for day in payload["days"]}
    units = payload["units"]
    review: dict[int, str] = {}
    named: dict[int, set] = {}
    for u in units:
        for exercise_id in _unit_exercises(u):
            named.setdefault(exercise_id, set()).add(u["d"])
    usable = _usable(s, user.id, named)
    for exercise_id, ds in named.items():
        if exercise_id not in usable:
            for d in ds:
                review.setdefault(d, "exercise_gone")
    keys = {d: (day["kind"], _on(day["date"]), day["part"]) for d, day in days.items() if d not in review}
    live = _seen(s, user.id, list(keys.values()), users.today_for(user))
    for d, key in keys.items():
        if live[key] != days[d]["seen"]:
            review[d] = _drift(s, user.id, batch.id, key[0], days[d]["seen"], live[key])
    rest = [u for u in units if u["d"] not in review]
    found = _depends(s, user.id, batch.id, rest)
    for d, pairs in found.items():
        if pairs - {tuple(x) for x in days[d]["keys"]}:
            review[d] = "earlier_import"
    for d in _days_refused(s, user, payload, days, review):
        review[d] = "changed"
    if review:
        _to_review(s, user.id, batch.id, run, payload, review, now)
    written = 0
    items = []
    for group in sorted(payload["groups"], key=lambda g: g["g"]):
        if group["d"] in review or not group["replace"]:
            continue
        kind = days[group["d"]]["kind"]
        for kind_, entry_id, prior, revision in imports.remove_replaced(s, user.id, kind, group["replace"], run.by):
            items.append(imports.updated_item(user.id, batch.id, kind_, entry_id, prior, revision, group["g"]))
    writing = [{**u, "date": days[u["d"]]["date"]} for u in units if u["d"] not in review]
    if writing:
        made = imports.write_units(s, user, writing, run.zone)
        items += [{**item, "batch_id": batch.id} for item in made]
        written = len(made)
    items += imports.fill(s, user.id, batch.id, [f for f in payload.get("fills", ()) if f["d"] not in review], run.by)
    if items:
        imports._insert(s, import_store.items, items, serial=True)
    if review:
        kept_days = [day for d, day in days.items() if d not in review]
        part.entries = written
        part.sets = sum(len(u["values"]["sets"]) for u in units if u["d"] not in review and u["kind"] == "lift_session")
        if kept_days:
            part.from_date = min(_on(day["date"]) for day in kept_days)
            part.to_date = max(_on(day["date"]) for day in kept_days)
    s.flush()
    return written


def _days_refused(s, user, payload: dict, days: dict, review: dict) -> list[int]:
    """The days of measurements, but those left for review already, that could not hold what this part would leave on
    them (measure.judged, as the preview asks it): what their groups take away, and their units."""
    from app.services import measure
    today, asked = users.today_for(user), {}
    for d, day in days.items():
        if day["kind"] == "measurement" and d not in review:
            asked[(day["part"], metrics.on_or_before(_on(day["date"]), today))] = d
    goes = [measure.Stand(entry_id, days[g["d"]]["part"], _on(days[g["d"]]["date"]), None, None)
            for g in payload["groups"] if g["d"] in asked.values() for entry_id, _ in g["replace"]]
    comes = [measure.Stand(None, u["values"]["kind"], _on(days[u["d"]]["date"]), u["values"]["value"],
                           u["values"].get("mode", "total")) for u in payload["units"] if u["d"] in asked.values()]
    return [asked[day] for day in measure.judged(s, user.id, goes, comes)]


def _to_review(s, user_id: int, batch_id: int, run, payload: dict, review: dict, now: datetime) -> None:
    """Each day left for the person, with its groups and units, as a review part of its own, settling in REVIEW_DAYS."""
    number = s.scalar(select(func.max(PartRow.number)).where(_pk(PartRow, user_id, batch_id))) or 0
    for d in sorted(review):
        day = next(x for x in payload["days"] if x["d"] == d)
        units = [{**u, "d": 0} for u in payload["units"] if u["d"] == d]
        groups = [{**g, "d": 0} for g in payload["groups"] if g["d"] == d]
        fills = [{**f, "d": 0} for f in payload.get("fills", ()) if f["d"] == d]
        number += 1
        entries = sum(len(u["values"]["entries"]) if u["kind"] == "food_entry" else 1 for u in units)
        sets = sum(len(u["values"]["sets"]) for u in units if u["kind"] == "lift_session")
        s.add(PartRow(user_id=user_id, batch_id=batch_id, number=number, state="review", reason=review[d],
                   entries=entries, sets=sets, from_date=_on(day["date"]), to_date=_on(day["date"]),
                   payload=_json({"v": 1, "days": [{**day, "d": 0}], "groups": groups, "units": units,
                                  **({"fills": fills} if fills else {})}),
                   attempts=0, settles_at=now + timedelta(days=REVIEW_DAYS)))
        run.review_parts += 1
        run.parts_total += 1
    s.flush()


# ---------------------------------------------------------------- an undo part (section 6.6)

def _undo(user_id: int, batch_id: int, generation: int, now: datetime) -> None:
    """One undo part: groups whole, by number (at most UNDO_PART items unless one group is larger), then the
    ungrouped items, written or filled, UNDO_PART a part, and in either the rest of any day of measurements one of them is of
    (import_undo.undo_members), decided already when its own turn comes. At the end the batch is undone when anything was
    reverted. A failure backs off. An undo never pauses and never writes: while the account may not write it waits."""
    assert db.transaction.get() is None
    try:
        with db.session_scope() as s:
            _undo_in(s, user_id, batch_id, generation, now)
    except Exception as exc:  # noqa: BLE001 - any failure backs off; the type name alone is kept
        _failed(user_id, batch_id, generation, now, exc, "undo")


def _undo_in(s, user_id: int, batch_id: int, generation: int, now: datetime) -> None:
    from app.services import common, import_file, import_undo
    opened = _open_part(s, user_id, batch_id, generation, now, undoing=True)
    if opened is None:
        return
    user, batch, run = opened
    Item = import_store.Item
    old = run.done_at is not None and run.stopped_at is not None and \
        run.done_at <= run.stopped_at - timedelta(days=common.VERSION_DAYS)
    later = import_undo._replaced_later(s, batch)
    mine = (Item.user_id == user_id, Item.batch_id == batch_id, Item.undo.is_(None))
    sizes = s.execute(select(Item.grp, func.count()).where(*mine, Item.grp > (run.undo_group or 0))
                      .group_by(Item.grp).order_by(Item.grp)).all()
    if sizes:
        taken, chosen = 0, []
        for grp, n in sizes:
            if chosen and taken + n > UNDO_PART:
                break
            chosen.append(grp)
            taken += n
        members = list(s.scalars(select(Item).where(*mine, Item.grp > (run.undo_group or 0), Item.grp <= chosen[-1])
                                 .order_by(Item.id)))
        import_undo.undo_members(s, user, batch, members, old, later, run.by)
        run.undo_group, run.attempts, run.last_error = chosen[-1], 0, None
        _release(run)
        return  # one part: the ungrouped items start in the next, so no part passes UNDO_PART but a larger group
    members = list(s.scalars(select(Item).where(*mine, Item.grp.is_(None),
                                                or_(Item.outcome == "written", import_store.is_filled(Item)),
                                                Item.id > (run.undo_cursor or 0)).order_by(Item.id).limit(UNDO_PART)))
    if members:
        import_undo.undo_members(s, user, batch, members, old, later, run.by)
        run.undo_cursor = members[-1].id
    run.attempts, run.last_error = 0, None
    if len(members) == UNDO_PART:
        _release(run)
        return
    import_undo.end_in_parts(s, user, batch)
    run.state, run.updated_at = "stopped", now
    _unreserve(s, user_id, batch_id)  # first: a reservation of its own is no use of the exercise after_undo reads
    # Once, at the end (the frozen seam with import_file): the batch's hidden marks settled, a stop after a partial
    # write included (the marks a run keeps at done are owed here when it never got there), and what the import made
    # taken back under cancel's rule (the owner's ruling 6)
    import_file.after_undo(s, user_id, batch)
    _release(run)


# ---------------------------------------------------------------- the runner thread (section 6.8)

class Runner:
    """The one runner thread of a process (start): a threading.Thread started in a fresh contextvars.Context holding
    only common.ADMISSION, waiting on one threading.Event that wake and close set."""

    def __init__(self, admission) -> None:
        self.admission = admission
        self.event = threading.Event()
        self.stopping = False
        self.restarted = False  # restart_stuck has run once: until then each turn tries it again
        self.thread: threading.Thread | None = None

    def close(self) -> None:
        """Stop: set the stop flag, signal, and join the thread for up to JOIN_SECONDS."""
        global _current
        self.stopping = True
        self.event.set()
        if self.thread is not None:
            self.thread.join(JOIN_SECONDS)
        with _state:
            if _current is self:
                _current = None

    def _wait(self, seconds: float) -> None:
        self.event.wait(max(0.0, seconds))
        self.event.clear()

    def _restart(self) -> None:
        """restart_stuck, once it has succeeded: at the runner's start, and on each turn after a try that failed (a
        database not yet reachable at start must not leave a stuck run waiting for the next process)."""
        if self.restarted:
            return
        try:
            restart_stuck()
            self.restarted = True
        except Exception as exc:  # noqa: BLE001 - tried again next turn; the type name alone is logged
            log.warning("The import runner could not restart stuck imports: %s", type(exc).__name__)

    def _turn(self) -> float | None:
        """One turn of the loop: the seconds to wait before the next, or None when stopping."""
        self._restart()
        if self.admission is not None and not self.admission.runner_slot():
            return 1
        started = time.monotonic()
        try:
            did = run_once()
        finally:
            if self.admission is not None:
                self.admission.free_runner()
        if self.stopping:
            return None
        return max(0.2, time.monotonic() - started) if did else _until_next()

    def _loop(self) -> None:
        while not self.stopping:
            try:
                wait = self._turn()
                if wait is None:
                    break
                self._wait(wait)
            except Exception as exc:  # noqa: BLE001 - a failed select or claim never ends the thread
                log.warning("An import runner turn failed: %s", type(exc).__name__)
                self._wait(POLL_SECONDS)


def _until_next() -> float:
    """Seconds until the earliest run the runner may turn (_turnable) comes due, at most POLL_SECONDS: the later of its
    next_attempt_at and its claim's end, as _due reads them. Neither in the future: due now (0.2, the loop's least)."""
    R = Run
    now = db.utcnow()
    with db.session_scope() as s:
        tried = s.scalar(select(func.min(R.next_attempt_at)).where(
            _turnable(), R.next_attempt_at > now, or_(R.claim_until.is_(None), R.claim_until <= R.next_attempt_at)))
        claimed = s.scalar(select(func.min(R.claim_until)).where(
            _turnable(), R.claim_until >= now, or_(R.next_attempt_at.is_(None), R.next_attempt_at < R.claim_until)))
    soonest = min((x for x in (tried, claimed) if x is not None), default=None)
    if soonest is None:
        return POLL_SECONDS
    return max(0.2, min(POLL_SECONDS, (soonest - now).total_seconds()))


def _signal() -> None:
    with _state:
        runner = _current
    if runner is not None:
        runner.event.set()


def wake(s=None) -> None:
    """Signal the runner: after s commits (registered once on its after_commit, never inside an open transaction), or
    now with no s."""
    if s is None:
        _signal()
        return
    if s.info.get(WAKE):
        return
    s.info[WAKE] = True

    def fire(session) -> None:
        session.info.pop(WAKE, None)
        _signal()

    event.listen(s, "after_commit", fire, once=True)


def start(admission) -> Runner:
    """Start this process's runner on its own thread (section 6.8); Runner.close stops it."""
    from app.services import common
    global _current
    runner = Runner(admission)
    fresh = contextvars.Context()
    fresh.run(common.ADMISSION.set, admission)
    runner.thread = threading.Thread(target=fresh.run, args=(runner._loop,), name="import-runner", daemon=True)
    with _state:
        _current = runner
    runner.thread.start()
    return runner

"""The import page (Stage 9, package P4a): a file's rows, read in the person's browser, staged, previewed and
published as one batch.

The file never reaches Spotter. app/static/import.js reads it on the person's device, the person maps its columns, and
the page posts only the mapped rows, as JSON in a form field, in the shape import_entries takes (posted). With scripts
off, pasted text is read here instead (pasted): a header naming Spotter's fields (PASTED_FIELDS).

stage(user_id, data) -> {batch} | {error, message}
    Every row checked and decided by import_entries' own code (imports._run): the six counts, a held day kept
    as Spotter's. The rows are kept in import_stage under a staged import_batch, outside the account lock but one
    staging of an account at a time (_one_stage), and the
    preview is bound to the evidence it was decided on by a proposal (weight.pend, channel web) that lasts HOLD, the
    page's own life, longer than the chat's 5 minutes. The same rows sent again while their batch is staged answer that
    batch. ROWS bounds a send; the 200 rows and 1,000 items of a chat call do not apply. A mapping sent with the rows is
    saved to the account against its headers' fingerprint (column names, fields, units, the date format and the zone,
    and the exercise names the person mapped: each name as the file writes it, with the Spotter name chosen for it or
    LEFT; no other value of the file), MAPPINGS_KEPT at most, the least recently saved dropped first. Each file the
    page did not recognise and the person mapped is counted by its shape once the preview is made (import_shapes, P5):
    a hash per account, the names readable only once 3 accounts bring it.
    The import page's lift sets also take a time and a distance (imports._check_lift).
view(user_id, batch_id, review=False) -> what the page shows
    A staged batch is decided again from its rows: the six counts with reasons and examples, the units, the
    weigh-ins that need a look and each lift's heaviest set beside the person's own, the held days and, with review,
    each held day side by side with the file's rows. When its rows now decide otherwise than the preview it is bound
    to, its version is one no yes takes: the yes writes nothing and binds it afresh. Any other batch: its status and
    counts.
choose(user_id, batch_id, version, scope, on, kind, choice, part=None) -> {batch} | {error, message}
    A choice for a held day (scope day: on and kind, and for cardio part, the one activity the review showed it
    beside) or for every held day (scope all), recorded on the batch
    (import_choice); the preview is decided again and bound afresh. See imports' module notes for what each does.
confirm(user_id, batch_id, version) -> {batch, published | changed} | {error, message}
    Under the account lock and the write limit: exactly the staged set, as decided now, written in one transaction with
    its batch's items, or nothing; then each own exercise a Spotter export held hidden, made shown for the preview,
    is hidden again (_hide_kept). version is the preview's (the batch's proposal hash): a page drawn before a choice or
    a new preview is refused. When anything the preview rested on has changed, nothing is written: the batch is
    decided again and bound afresh (changed), for another look. The import limit is charged here. A batch already
    published answers itself.
cancel(user_id, batch_id) -> {batch}
    A staged batch cancelled: its proposal and staged rows deleted. The sweep clears an expired one, the purge and the
    account's delete every one.
after_undo(s, user_id, batch) -> None
    The end of a published batch's undo, inline (import_undo.confirm) or in parts (the runner): the own exercises its
    preview made taken back by cancel's rule (_take_back), its own plan never counted as a use, and one that only its
    own entries, deleted now, name hidden, never deleted (the owner's ruling of 2026-12-21, "Hide it": a restore of
    one of those entries, or the file imported again, shows it again); then the hidden marks it still owes kept
    (_hide_kept). undo_own(s, user_id, batch) says, before the undo, what that will do to each.
A hidden mark is kept by one settle (_hide_kept) for every end: an exercise another import still names, by its rows
while staged or by its plan's reservation (import_run_exercise) while that import will still end, stays shown for it
and the mark goes to that batch's record.

A row that matches an entry already there may give it what nobody has said of it (imports._fills): the preview counts
those entries by themselves (fills), the one yes covers them, and the published page says how many were filled (filled).

A send may carry the file's lines beside its rows (posted, G2 and G3): left_lines, where each reason's rows were left
out, and row_lines, the runs of file lines each sent row was made from. The page's details keep them; the preview
names a left-out reason's lines and days on a line of its own, and says a refusal by its file line and counts refused
rows in file rows. With neither, counts are of the rows as sent. Beside row_lines the page also sends row_files, the file
each row came from when there are several (two files share line numbers), and line_sets, how many sets each line of a
session made, where that is not one a line. The one count of rows is file_rows, of those three (FILE_LINES), and it
says so where it cannot be exact (counts_in_file, counts_said).

An import written in parts (P6, app/services/import_parts.py): a send's rows and the batch live ROWS_LIFE from the
send, an end no later preview moves, its preview's token HOLD, never past that end. A small send with no unfinished
run of the account takes the path above. Any other is stored
(import_parts.put_rows) under a run that is checking, and the runner plans it and binds its preview (a plan version
behind a token); view draws that stored preview and never decides; the yes accepts that version (import_parts.accept)
and answers at once ({batch, accepted}), and the runner writes it in parts while the page draws its progress. A small
yes past the 24-hour window, or behind an unfinished run, is accepted the same way from the decision it just checked.
The page's details (units, source, left_out, ...) live on the batch (import_batch.page), read through _meta, so a
preview whose token ended while its rows live is offered again (again) from them. Lock order: the account, then the
stage hold, then the batch, then the run.
"""

import csv
import hashlib
import json
import logging
import re
from datetime import date, datetime, timedelta
from io import StringIO

from sqlalchemy import delete, func, or_, select, update

from app import db, fitness_store, formatting, import_store, lifting, metrics, rules, shapes, users
from app import weight_store as store
from app.models import ExerciseAlias, User
from app.services import body, common, entries, import_shapes, imports, measurements, weight
from app.services import lifts as lifts_service
from app.services.common import check_write_limit, lock_user, no_account

log = logging.getLogger(__name__)

HOLD = timedelta(minutes=30)  # a staged preview's life on the page
WAIT = timedelta(hours=24)  # a preview waiting for room for the person's own exercises (_over_cap): time to make room
ROWS_LIFE = timedelta(hours=24)  # a send's rows and its batch (P6): a preview whose token ended is offered again
ROWS = (1, 200_000)  # rows a send holds: a session, a weigh-in, a measurement, a cardio entry or a day's food is one
ITEMS = 500_000  # sets and food entries a send holds, a set item counted as its times (import_entries' own is 1,000)
MIB = 1024 * 1024
LEFT_OUT = 20  # reasons a send gives for rows the page left out
REASON_CHARACTERS = 120
MAPPINGS = 20  # mappings a send may save, one a file
MAPPINGS_KEPT = 50
HEADERS = 200
HEADER_CHARACTERS = 200
CHOICES_MAX = 500  # choices one batch takes
EXAMPLES = 3
REVIEW_DAYS = 60  # held days the review lists
LIFT_DAYS = 365  # how far back a lift's heaviest set in Spotter is read
LIFT_HIGH, LIFT_LOW = 1.5, 0.5  # a file's heaviest set past these times the person's own is flagged
PASTE_CHARACTERS = 1_000_000
PASTE_COLUMNS = 160
PASTED_FIELDS = {  # beside kind and date, what each kind's line gives; any other column is not read
    "lift_session": ("exercise", "weight", "reps"),
    "bodyweight": ("weight",),
    "measurement": ("measurement_kind", "value"),
    "food_entry": ("description", "kcal", "meal"),
    "cardio_entry": ("exercise", "minutes", "distance"),
}
PASTED_MEALS = {"breakfast": "breakfast", "lunch": "lunch", "dinner": "dinner", "snack": "snack", "snacks": "snack"}
UNIT_FIELDS = tuple(imports.UNITS)
SHAPE = re.compile(r"[a-z0-9_]{1,32}")
MAPPING_KEYS = ("headers", "shape", "kind", "fields", "date_format", "zone", "units", "options", "names")
NAME_LISTS = ("lift", "cardio")  # a mapping's names: {list: {the name as the file writes it: Spotter's name, or LEFT}}
NAMES_SAVED = 300  # names one list of a mapping keeps: the page lists at most 300 a file
NAME_CHARACTERS = 120
LEFT = "-"  # a file's name whose rows the person left out
OWN_SENT = 500  # names one send keeps as the person's own: 300 the page lists, and the own exercises of a Spotter export
ALIASES_SENT = 1_000  # names one send keeps as the person's own names for an exercise (exercises_own.NAMES_CAP)
RECORDS = ("reps", "time", "distance and time")  # migrations/exercise_v2.RECORDS
SAID_SHOWN = 10  # lines the preview gives about the exercises made and the names kept
KIND_WORDS = {"bodyweight": "Weigh-in", "measurement": "Measurement", "lift_session": "Lift session",
              "food_entry": "Food", "cardio_entry": "Cardio"}
UNIT_WORDS = {"weight": "weights", "distance": "distances", "length": "body sizes"}
WHY = {
    "ready": "New to Spotter: written when you say yes.",
    "duplicate": "Spotter already holds the same entry: nothing is written twice.",
    "changed": "Imported before from this app, with other numbers now: shown, never written.",
    "held": "Spotter already has entries of this kind on these days. Spotter's were kept.",
    "left_out": "Left out on this device before sending.",
    "invalid": "Spotter's checks refused these rows: each says why.",
}
# The held group's words for a row that lost its day to another row of the same file (imports.by_row), which Spotter
# never held: a waist, a night's sleep or a resting heart rate is one value a day.
ONE_VALUE = "a day keeps one value of this kind, and the first in the file was taken."
BEATEN = f"Another row of this file has the same day: {ONE_VALUE}"
NAMES = (("ready", "Ready"), ("duplicate", "Already there"), ("changed", "Changed"), ("held", "Held"),
         ("left_out", "Left out"), ("invalid", "Invalid"))


def _fail(code: str, message: str) -> dict:
    return {"error": code, "message": message}


def _parts():
    """app.services.import_parts, read when called: it reads this module back (published, _clear, _preview)."""
    from app.services import import_parts
    return import_parts


def _plain(text, most: int) -> bool:
    return isinstance(text, str) and 0 < len(text) <= most and not any(ord(c) < 32 or ord(c) == 127 for c in text)


# ---------------------------------------------------------------- what a send holds

def posted(text) -> tuple[dict | None, str | None]:
    """The rows field of a send, read and bounded: ({rows, units, source, left_out, mappings, ...}, None) or (None,
    why). left_lines, row_lines, row_files and line_sets are in the answer only when the page sent them
    (_left_lines_sent, _row_lines_sent, _row_files_sent, _line_sets_sent); any other shape of one, or either of the
    last two with no row_lines, refuses the send as any other unreadable field does."""
    again = "The rows could not be read. Pick the file again."
    if not isinstance(text, str) or not text.strip():
        return None, "Nothing was sent. Pick a file or paste rows first."
    size = len(text.encode("utf-8"))
    if size > _parts().ROWS_BYTES:  # first: a file that cannot be a real history (P6), before anything is read
        return None, too_large_words(size)
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None, again
    if not isinstance(data, dict) or set(data) - {"rows", "units", "source", "left_out", "mappings", "own", "aliases",
                                                  "notes_cut", "shapes", "left_lines", "read_as", *FILE_LINES}:
        return None, again
    read_as = data.get("read_as") or []  # the rules the page read the file by, in its own words
    if not isinstance(read_as, list) or len(read_as) > READ_AS or not all(
            _plain(x, READ_AS_CHARACTERS) for x in read_as):
        return None, again
    rows, units = data.get("rows"), data.get("units") or {}
    lo, hi = ROWS
    if not isinstance(rows, list):
        return None, again
    if not rows:  # a Spotter archive of own exercises only: no rows, the names to keep (checked below)
        if not (data.get("own") or data.get("aliases")):
            return None, ("This send holds no rows and no exercises to keep. Pick a file with entries in it, or "
                          "choose the exercises to keep, then preview again.")
    elif not lo <= len(rows) <= hi:
        count = len(rows)
        return None, (f"This send holds {formatting.show(count, 'count')} rows. Spotter takes {lo} to "
                      f"{formatting.show(hi, 'count')} in one import. Nothing was sent.")
    if not isinstance(units, dict) or set(units) - set(UNIT_FIELDS) or not all(isinstance(v, str) for v in units.values()):
        return None, again
    items = sum(imports._counted(item) if field == "sets" else 1 for r in rows if isinstance(r, dict)
                for field in ("sets", "entries") if isinstance(r.get(field), list) for item in r[field])
    if items > ITEMS:
        return None, (f"This send holds {formatting.show(items, 'count')} sets and food entries. Spotter takes at "
                      f"most {formatting.show(ITEMS, 'count')} in one import. Nothing was sent.")
    source = data.get("source")
    if source is not None and imports._namespace(source) is None:
        return None, again
    left = data.get("left_out") or []
    if not isinstance(left, list) or len(left) > LEFT_OUT or not all(
            isinstance(x, dict) and set(x) == {"reason", "rows"} and _plain(x["reason"], REASON_CHARACTERS)
            and isinstance(x["rows"], int) and not isinstance(x["rows"], bool) and 0 < x["rows"] <= 10_000_000
            for x in left):
        return None, again
    mappings = data.get("mappings") or []
    if not isinstance(mappings, list) or len(mappings) > MAPPINGS:
        return None, again
    shapes = data.get("shapes") or []
    if not isinstance(shapes, list) or len(shapes) > MAPPINGS:
        return None, again
    spotter = source is not None and imports._namespace(source) == imports.SPOTTER_SOURCE
    own = _own_sent(data.get("own"), spotter)
    aliases, cut = _aliases_sent(data.get("aliases")), _cut_sent(data.get("notes_cut"))
    if own is None or aliases is None or cut is None:
        return None, again
    lines = {}  # the file's lines (G2, G3): sent beside the rows, each field only when the page sent it
    if "left_lines" in data:
        lines["left_lines"] = _left_lines_sent(data["left_lines"], [x["reason"] for x in left])
    if "row_lines" in data:
        lines["row_lines"] = _row_lines_sent(data["row_lines"], len(rows))
    if "row_files" in data:
        lines["row_files"] = _row_files_sent(data["row_files"], len(rows)) if lines.get("row_lines") else None
    if "line_sets" in data:
        lines["line_sets"] = _line_sets_sent(data["line_sets"], rows, lines["row_lines"]) \
            if lines.get("row_lines") else None
    if any(value is None for value in lines.values()):
        return None, again
    kept = [_mapping_kept(m) for m in mappings]
    return {"rows": rows, "units": units, "source": imports._namespace(source) if source else None,
            "left_out": [{"reason": x["reason"], "rows": x["rows"]} for x in left],
            "mappings": [m for m, _ in kept if m is not None], "names_cut": sum(n for _, n in kept),
            "shapes": [x for x in map(_shape, shapes) if x is not None],
            "own": own, "aliases": aliases, "notes_cut": cut, **({"read_as": list(read_as)} if read_as else {}),
            **lines}, None


READ_AS, READ_AS_CHARACTERS = 10, 400  # the page's lines of how it read the file: what it joined, turned and multiplied
LINES_SAID = 10  # lines and days a send gives for one reason its rows were left out
RUNS_A_ROW = 50  # runs of file lines a sent row was made from
LINE_MOST = 100_000_000  # a file line's number: past any file a send can hold
FILES_MOST = 999  # a file's place among those a send's rows came from
LINE_SETS = 1_000  # sets one line of a file makes at most (import.js LIMITS.setsRow)
# What the page sends of the file's lines each sent row was made from: kept, compared and trimmed as one (_lines_of)
FILE_LINES = ("row_lines", "row_files", "line_sets")


def _file_line(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= LINE_MOST


def _left_lines_sent(raw, reasons: list[str]) -> list[dict] | None:
    """Where the page left rows out (G2): [{reason, lines, dates}], one a reason of the send's left_out, at most
    LINES_SAID 1-based file lines and LINES_SAID days ("YYYY-MM-DD") each, or None when it is not that."""
    if not isinstance(raw, list) or len(raw) > LEFT_OUT:
        return None
    out, seen = [], set()
    for x in raw:
        if not isinstance(x, dict) or set(x) != {"reason", "lines", "dates"} or x["reason"] not in reasons \
                or x["reason"] in seen:
            return None
        seen.add(x["reason"])
        lines, dates = x["lines"], x["dates"]
        if not isinstance(lines, list) or len(lines) > LINES_SAID or not all(map(_file_line, lines)):
            return None
        if not isinstance(dates, list) or len(dates) > LINES_SAID or not all(
                isinstance(d, str) and rules.ISO_DAY.fullmatch(d) and rules.to_date(d) is not None for d in dates):
            return None
        out.append({"reason": x["reason"], "lines": list(lines), "dates": list(dates)})
    return out


def _row_lines_sent(raw, rows: int) -> list | None:
    """The file lines each sent row was made from (G3): a list beside rows, one item a row, each at most RUNS_A_ROW
    runs [first, last] of 1-based lines, first <= last; or None when it is not that."""
    if not isinstance(raw, list) or len(raw) != rows:
        return None
    for runs in raw:
        if not isinstance(runs, list) or len(runs) > RUNS_A_ROW or not all(
                isinstance(run, list) and len(run) == 2 and _file_line(run[0]) and _file_line(run[1])
                and run[0] <= run[1] for run in runs):
            return None
    return raw


def _whole(value, lo: int, hi: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi


def _row_files_sent(raw, rows: int) -> list | None:
    """The file each sent row came from, by its place among the send's files: one number a row, or None when it is not
    that. Two files share line numbers, so a line is counted once only within its own file (file_rows)."""
    return raw if isinstance(raw, list) and len(raw) == rows and all(_whole(x, 0, FILES_MOST) for x in raw) else None


def _line_sets_sent(raw, rows: list, row_lines: list) -> list | None:
    """How many sets each line of a session made: [[n, [3, 3, 4]], ...], n the row's number as sent (1 the first), once
    each, a lift session; its counts in the lines' order, 1 to LINE_SETS each, together the session's sets (times
    counted), and as many as its lines, or more where it has the RUNS_A_ROW runs a row keeps (the count of its lines
    is then the true one). None when it is not that."""
    if not isinstance(raw, list):
        return None
    seen = set()
    for x in raw:
        if not isinstance(x, list) or len(x) != 2 or not _whole(x[0], 1, len(rows)) or x[0] in seen:
            return None
        n, made = x
        seen.add(n)
        row, runs = rows[n - 1], row_lines[n - 1]
        if not isinstance(row, dict) or row.get("kind") != "lift_session" or not isinstance(row.get("sets"), list) \
                or not runs or not isinstance(made, list) or not all(_whole(k, 1, LINE_SETS) for k in made):
            return None
        lines = _lines_in(runs)
        if sum(made) != _sets_in(row) or len(made) < lines or (len(made) > lines and len(runs) < RUNS_A_ROW):
            return None
    return raw


def too_large_words(size: int) -> str:
    """The refusal of a send past import_parts.ROWS_BYTES, with its size in MiB to one place, rounded up so it never
    reads as the limit itself. import.js says the same words before anything is sent."""
    tenths = -(-size * 10 // MIB)  # whole tenths of a MiB, rounded up, in integers: never a float's edge
    return (f"This file holds {tenths // 10}.{tenths % 10} MiB of rows. Spotter takes up to "
            f"{_parts().ROWS_BYTES // MIB} MiB in one import, about 150,000 entries. Nothing was sent.")


def _day_too_large(rows: list, user) -> dict | None:
    """A send one of whose days holds more than import_parts.DAY_MOST entries of one kind, or more than DAY_SETS sets,
    refused whole with its numbers (P6): no real day holds more. The one rule every plan applies too
    (import_parts.day_over), so a send this passes is never refused at its check or its yes for its days. None when
    every day fits."""
    words = _parts().day_over(rows, user)
    return _fail("day_too_large", words) if words else None


def _at(moment: datetime, user) -> str:
    """'22 Dec, 2:05 pm': a moment in the person's own zone, as the progress page and the chat's answer say it
    (import_parts.when_words, the one writer of those words)."""
    return _parts().when_words(moment, user.time_zone)


def _on(moment, user) -> str:
    """'20 Jan': a moment's day in the person's own zone."""
    if isinstance(moment, datetime):
        moment = moment.astimezone(users.zone_for(user.time_zone)).date()
    return f"{moment.day} {_parts()._month(moment)}"


def _own_sent(raw, spotter: bool = False) -> list[dict] | None:
    """The names the person keeps as their own exercises (Stage 9, package PX-B): [{name, kind, records, linked_to,
    hidden}], at most OWN_SENT, or None when it is not that. The service checks each one as create does. hidden, true
    or false, only from a Spotter export (spotter: the send's source is Spotter's): an own exercise hidden in it, made
    shown for this batch's rows and hidden once they are published (_hide_kept). Any other send that names it is
    refused whole: only a Spotter export read back may hide an exercise."""
    items = raw if raw is not None else []
    if not isinstance(items, list) or len(items) > OWN_SENT:
        return None
    out = []
    for x in items:
        if not isinstance(x, dict) or set(x) - {"name", "kind", "records", "linked_to", "hidden"}:
            return None
        if "hidden" in x and (not spotter or not isinstance(x["hidden"], bool)):
            return None
        if not _plain(x.get("name"), NAME_CHARACTERS) or x.get("kind") not in NAME_LISTS:
            return None
        records, link = x.get("records"), x.get("linked_to")
        if (records is not None and records not in RECORDS) or (link is not None and not _plain(link, NAME_CHARACTERS)):
            return None
        out.append({"name": x["name"], "kind": x["kind"], "records": records if x["kind"] == "lift" else None,
                    "linked_to": link, "hidden": x.get("hidden") is True})
    return out


def _aliases_sent(raw) -> list[dict] | None:
    """The names the person chose a Spotter exercise for, to keep as their own names for it (pick 6): [{words,
    exercise}], at most ALIASES_SENT, or None when it is not that."""
    items = raw if raw is not None else []
    if not isinstance(items, list) or len(items) > ALIASES_SENT or not all(
            isinstance(x, dict) and set(x) == {"words", "exercise"} and _plain(x["words"], NAME_CHARACTERS)
            and _plain(x["exercise"], NAME_CHARACTERS) for x in items):
        return None
    return [{"words": x["words"], "exercise": x["exercise"]} for x in items]


def _cut_sent(raw) -> dict | None:
    """What the page cut from notes kept from the file's columns: {entries, characters}, both 0 when nothing."""
    if raw is None:
        return {"entries": 0, "characters": 0}
    if not isinstance(raw, dict) or set(raw) != {"entries", "characters"} or not all(
            isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100_000_000 for v in raw.values()):
        return None
    return {"entries": raw["entries"], "characters": raw["characters"]}


def _mapping_kept(raw) -> tuple[dict | None, int]:
    """(the mapping as it is saved, or None when it is not one; how many of its names were not kept). A list of names
    past NAMES_SAVED keeps its first NAMES_SAVED, and names are then dropped from the end until the mapping fits
    MAPPING_CHARACTERS: each one dropped is counted, so the preview says so, never silently (names_cut)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("names", {}), dict):
        return _mapping_whole(raw), 0
    names, dropped = {}, 0
    for kind, chosen in raw["names"].items() if "names" in raw else ():
        if isinstance(chosen, dict) and len(chosen) > NAMES_SAVED:
            dropped += len(chosen) - NAMES_SAVED
            chosen = dict(list(chosen.items())[:NAMES_SAVED])
        names[kind] = chosen
    trimmed = {**raw, "names": names} if "names" in raw else raw
    kept = _mapping_whole(trimmed)
    while kept is None and _mapping_whole(trimmed, sized=False) is not None and any(names.values()):
        last = next(kind for kind in reversed(list(names)) if names[kind])
        names[last] = dict(list(names[last].items())[:-1])
        dropped += 1
        trimmed = {**raw, "names": names}
        kept = _mapping_whole(trimmed)
    return kept, dropped if kept is not None else 0


def _mapping_whole(raw, sized: bool = True) -> dict | None:
    """A mapping as it is saved, or None when it is not one; sized: None too when it passes MAPPING_CHARACTERS."""
    if not isinstance(raw, dict) or set(raw) - set(MAPPING_KEYS) or "headers" not in raw:
        return None
    headers = raw["headers"]
    if not isinstance(headers, list) or not 0 < len(headers) <= HEADERS or not all(
            isinstance(h, str) and len(h) <= HEADER_CHARACTERS for h in headers):
        return None
    if not isinstance(raw.get("shape"), str) or not SHAPE.fullmatch(raw["shape"]):
        return None
    fields = raw.get("fields", [])
    if not isinstance(fields, list) or len(fields) != len(headers) or not all(
            isinstance(f, str) and SHAPE.fullmatch(f) for f in fields):
        return None
    for name in ("kind", "date_format", "zone"):
        if name in raw and not (isinstance(raw[name], str) and SHAPE.fullmatch(raw[name])):
            return None
    if raw.get("kind") == "none":
        return None  # a file left out is mapped to nothing: no mapping is saved for it
    for name in ("units", "options"):
        value = raw.get(name, {})
        if not isinstance(value, dict) or len(value) > 10 or not all(
                isinstance(k, str) and SHAPE.fullmatch(k) and (isinstance(v, bool) or (isinstance(v, str)
                                                                and SHAPE.fullmatch(v))) for k, v in value.items()):
            return None
    names = raw.get("names", {})
    if not isinstance(names, dict) or set(names) - set(NAME_LISTS) or not all(
            isinstance(chosen, dict) and len(chosen) <= NAMES_SAVED and all(
                _plain(k, NAME_CHARACTERS) and _plain(v, NAME_CHARACTERS) for k, v in chosen.items())
            for chosen in names.values()):
        return None
    kept = {k: raw[k] for k in MAPPING_KEYS if k in raw}
    return kept if not sized or len(_text(kept)) <= import_store.MAPPING_CHARACTERS else None


def _shape(raw) -> dict | None:
    """A file the page did not recognise, as its shape is recorded (Stage 9, package P5, import_shapes): {file_kind,
    headers, kind, fields, date_format}, or None when it is not that. Column names and the fields chosen only."""
    if not isinstance(raw, dict) or set(raw) - {"file_kind", "headers", "kind", "fields", "date_format"}:
        return None
    headers, fields = raw.get("headers"), raw.get("fields")
    if raw.get("file_kind") not in import_store.FILE_KINDS or not isinstance(headers, list) or not isinstance(
            fields, list) or not 0 < len(headers) <= HEADERS or len(fields) != len(headers) or not all(
            isinstance(h, str) and len(h) <= HEADER_CHARACTERS for h in headers) or not all(
            isinstance(f, str) and SHAPE.fullmatch(f) for f in fields):
        return None
    if not (isinstance(raw.get("kind"), str) and SHAPE.fullmatch(raw["kind"])) or raw["kind"] == "none":
        return None  # a file left out, or left unmapped, is never recorded as a shape (the owner's ruling, 2026-12-20)
    when = raw.get("date_format")
    if when is not None and not (isinstance(when, str) and SHAPE.fullmatch(when)):
        return None
    return {"file_kind": raw["file_kind"], "headers": headers, "kind": raw["kind"], "fields": fields,
            "date_format": when}


def _text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def fingerprint(headers: list[str]) -> str:
    """SHA-256 of a file's headers, in order, as canonical JSON: what a saved mapping is found by."""
    return hashlib.sha256(json.dumps(headers, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


class _Unread(ValueError):
    """A pasted line that cannot be read as a row: its message is the reason, as the person reads it."""


def _word(text: str) -> str:
    return " ".join(text.strip().casefold().split())


def _filled(line: dict, column: str) -> str:
    value = line.get(column, "")
    if not value:
        raise _Unread(f"Missing {column}.")
    return value


def _pasted_date(value: str) -> str:
    """A date alone, or a timestamp with its offset, as import_entries takes it."""
    try:
        if len(value) == 10:
            return date.fromisoformat(value).isoformat()
        moment = datetime.fromisoformat(value)
        if moment.utcoffset() is not None:
            return moment.isoformat()
    except ValueError:
        pass
    raise _Unread("Use an ISO date or timestamp with its offset.")


def _pasted_row(line: dict) -> dict:
    """One pasted line ({column: text}) as the row import_entries takes, or _Unread."""
    kind = _word(_filled(line, "kind"))
    if kind not in PASTED_FIELDS:
        raise _Unread("This row kind is not supported.")
    row = {"kind": kind, "date": _pasted_date(_filled(line, "date"))}
    fields = {k: line[k] for k in PASTED_FIELDS[kind] if line.get(k)}
    if kind == "lift_session":
        return {**row, "sets": [fields]}
    if kind != "food_entry":
        return {**row, **fields}
    if "meal" in fields:
        fields["meal"] = PASTED_MEALS.get(_word(fields["meal"]))
        if fields["meal"] is None:
            raise _Unread("Use a standard meal: breakfast, lunch, dinner or snack.")
    return {**row, "entries": [fields]}


def pasted(text, units: dict) -> tuple[dict | None, str | None]:
    """Pasted rows, read here when the page's script is off: CSV or tab separated, the first line naming Spotter's
    fields (kind, date, and each kind's own, PASTED_FIELDS). Lift sets of one date are one session. A
    line that cannot be read is left out, with its reason. Pasted text is not a file: nothing of it is kept but rows."""
    if not isinstance(text, str) or not text.strip():
        return None, "Paste rows first."
    if len(text) > PASTE_CHARACTERS or any(ord(c) < 32 and c not in "\t\r\n" for c in text):
        return None, "That text cannot be read as rows. Paste plain CSV or tab separated text."
    text = text.lstrip(chr(0xFEFF))
    if not text.strip():  # a byte-order mark and nothing else: an empty paste
        return None, "Paste rows first."
    first = text.splitlines()[0]
    try:
        reader = csv.reader(StringIO(text, newline=""), delimiter="\t" if "\t" in first else ",", strict=True)
        header = [_word(h) for h in next(reader, [])]
        if not header or not all(header) or len(set(header)) != len(header) or len(header) > PASTE_COLUMNS:
            return None, "The first line must name each column once: kind, date, then each kind's fields."
        rows, sessions, left = [], {}, {}
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if len(cells) != len(header):
                reason = "A line does not have one cell for each column"
                left[reason] = left.get(reason, 0) + 1
                continue
            try:
                row = _pasted_row({k: v.strip() for k, v in zip(header, cells)})
            except _Unread as e:
                left[str(e)[:REASON_CHARACTERS]] = left.get(str(e)[:REASON_CHARACTERS], 0) + 1
                continue
            if row["kind"] == "lift_session" and row["date"] in sessions:
                sessions[row["date"]]["sets"] += row["sets"]
                continue
            if row["kind"] == "lift_session":
                sessions[row["date"]] = row
            rows.append(row)
            if len(rows) > ROWS[1]:
                return None, f"Paste at most {formatting.show(ROWS[1], 'count')} rows at once."
    except csv.Error:
        return None, "That text cannot be read as rows. Check its quotes."
    if not rows:
        return None, "No row could be read. " + (next(iter(left)) + "." if left else "")
    chosen = {f: v.strip() for f, v in units.items() if f in UNIT_FIELDS and isinstance(v, str) and v.strip()}
    return {"rows": rows, "units": chosen, "source": None, "mappings": [], "shapes": [], "own": [], "aliases": [],
            "notes_cut": {"entries": 0, "characters": 0},
            "left_out": [{"reason": r, "rows": n} for r, n in list(left.items())[:LEFT_OUT]]}, None


# ---------------------------------------------------------------- staging

def _as_web(user_id: int, work):
    """work, run as the import page's own call: on the web channel, asking for the terms and the health consent beside
    what the request already asks (common.needing). An account that stopped being one this call may write to on the
    way is told so in the page's words."""
    call = common.CALL.get()
    needs = common.needing(call.needs if call else None, *common.Needs(True, True, ("terms", "health")))
    token = common.CALL.set(common.Call("import_csv", "web", user_id, needs))
    try:
        return work()
    except common.AccountChanged:
        return _fail("consent_required", "You no longer have permission to import health data.")
    finally:
        common.CALL.reset(token)


def stage(user_id: int, data: dict) -> dict:
    """See the module notes. The names the person keeps as their own exercises are made first, then their own names
    for exercises saved (_keep_names), so the rows that name them are read as theirs. Those and the staging are one
    transaction under the account lock (exercises_own.all_or_none): the account lock first, then the staging's own
    hold (_one_stage), then the consent check, as on the page (weight.atomic locks the account first), so a staging
    and a write of the same account never wait on each other in a circle: a refusal of any part leaves nothing made,
    and an erasure that commits first leaves the staging nothing to stage (erasure wins)."""
    from app.services import exercises_own

    def keep_and_stage():
        with db.session_scope() as s:  # what refuses a send whole, read under the lock, before any name is made
            user = s.get(User, user_id)
            if user is None:
                return no_account()
            refused = _refused(user, data)
            if refused is None and not weight._allowed(s, user, "web"):
                refused = weight._refused()
        if refused:
            return refused
        if _over_cap(user_id, data.get("own", [])) is not None:
            # More own exercises than the person has room for: nothing is made, the rows are staged and the preview
            # waits, with every name the person kept, for them to choose for each (resolve) or make room
            return _stage(user_id, data, waiting={"own": data.get("own", []), "aliases": data.get("aliases", [])})
        said = _keep_names(user_id, data)
        if "error" in said:
            return said
        return _stage(user_id, data, said["lines"], said["made"])

    def work():
        return exercises_own.all_or_none(user_id, keep_and_stage, first=lambda s: _one_stage(s, user_id))
    return _as_web(user_id, work)


def _alias_at(user_id: int, key: str) -> int | None:
    """The exercise the person's own name with this key points at now, or None: read in the caller's transaction."""
    with db.session_scope() as s:
        return s.scalar(select(ExerciseAlias.exercise_id).where(ExerciseAlias.user_id == user_id,
                                                                ExerciseAlias.words_key == key))


KIND_SAID = {"lift": "lift", "cardio": "cardio activity"}
HIDDEN_SAID = ("It was hidden in the file, so it comes back hidden, as it was: shown while you preview, hidden once "
               "you import, with its entries under it.")
RECORDS_SAID = {"reps": "weight and reps", "time": "a time", "distance and time": "a distance and a time"}


def _keep_names(user_id: int, data: dict) -> dict:
    """data's own, made through exercises_own (by web), then data's aliases saved, each as alias saves it. {lines} for
    the preview and {made}, what a cancel or the preview's end takes away again (_undoes), or the first own exercise
    refused, said as the page says it: then nothing is staged."""
    from app.models import Exercise
    from app.services import exercises_own
    lines, made = [], {"exercises": [], "shown": [], "aliases": [], "hide": [], "uses": []}
    wanted = [(x["name"], x["kind"], x["records"], x["linked_to"]) for x in data.get("own", [])]
    hidden = {(rules.name_key(" ".join(x["name"].split())), x["kind"]) for x in data.get("own", []) if x.get("hidden")}
    if wanted:
        with db.session_scope() as s:  # each hidden one's link, category and hide's cause now: a cancel puts them back
            was = {e.id: (e.linked_id, e.category, exercises_own.hidden_by_undo(s, e)) for e in s.scalars(
                select(Exercise).where(Exercise.user_id == user_id, Exercise.retired.is_(True)))}
        out = exercises_own.keep_named(user_id, wanted, "web")
        if "error" in out:
            why = out["message"].replace("The person has", "You have").replace("the person's", "your")
            return _fail(out["error"], f"{why} Nothing was sent. Choose a Spotter exercise for that name, "
                                       "or leave its rows out, then preview again.")
        for item in out["made"]:
            if item.get("brought_back"):  # [id, revision, link before, category before, hidden by an undo before]
                made["shown"].append([item["id"], item["revision"], *was.get(item["id"], (None, None, False))])
            else:
                made["exercises"].append([item["id"], item["revision"]])
            what = f", recording {RECORDS_SAID[item['records']]}" if item.get("records") else ""
            link = f", a kind of {item['linked_to']}" if item.get("linked_to") else ""
            line = (f"{item['name']} is your own {KIND_SAID[item['kind']]}{what}{link}." if item.get("brought_back")
                    else f"Made {item['name']}, your own {KIND_SAID[item['kind']]}{what}{link}.")
            if (rules.name_key(item["name"]), item["kind"]) in hidden:  # hidden in the Spotter export it came from
                made["hide"].append([item["id"], item["revision"]])
                line += f" {HIDDEN_SAID}"
            lines.append(line)
        lines += [line for line in out["said"] if not line.startswith("Made ") and " again." not in line]
    kept, refused = 0, []
    for x in data.get("aliases", []):
        key = rules.name_key(" ".join(x["words"].split()))
        before = _alias_at(user_id, key)
        out = exercises_own.alias(user_id, x["words"], x["exercise"], "web")
        if "error" not in out or out["error"] == "nothing_to_change":
            made["uses"].append(key)  # this preview's rows rest on the name: kept for good once it is published
        if "error" not in out:
            made["aliases"].append([key, _alias_at(user_id, key), before])
            kept += 1
        elif out["error"] != "nothing_to_change":
            why = out["message"].replace("the person's", "your")  # the service speaks of the person; the page to them
            refused.append(f"'{rules.quote(x['words'])}' was not kept as your name for {rules.quote(x['exercise'])}: "
                           f"{why}")
    if kept:
        lines.append(f"{formatting.show(kept, 'count')} of the file's names "
                     + ("is kept as your own name for the exercise you chose: the next file and the chat read it "
                        "that way." if kept == 1 else "are kept as your own names for the exercises you chose: the "
                        "next file and the chat read them that way."))
    lines += refused
    if len(lines) > SAID_SHOWN:
        lines = lines[:SAID_SHOWN] + [f"And {formatting.show(len(lines) - SAID_SHOWN, 'count')} more."]
    return {"lines": lines, "made": made if any(made.values()) else None}


def _one_stage(s, user_id: int) -> None:
    """One staging of this account's files at a time (import_store.hold): a second send of the same rows waits for the
    first to commit, then finds its batch and answers it, so two at once make one batch. Taken after the account
    lock (exercises_own.all_or_none takes it first, as weight.atomic does on the page), so a staging and a write never
    wait on each other in a circle."""
    import_store.hold(s, user_id, f"import_stage:{user_id}")


def _stage(user_id: int, data: dict, said: list[str] | None = None, made: dict | None = None,
           waiting: dict | None = None) -> dict:
    with db.session_scope() as s:
        _one_stage(s, user_id)
        user = s.get(User, user_id)  # the account's lock is stage's own (all_or_none), taken before the hold
        if user is None:
            return no_account()
        if not weight._allowed(s, user, "web"):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        refused = _refused(user, data)
        if refused:
            return refused
        parts = _parts()
        # P6: a file with a day no real history holds is refused whole first, on either path, by the one rule every
        # plan applies (import_parts.day_over: of the small path, only a send of 7,001 to 10,000 sets on one day meets
        # it); a small send with no unfinished run of the account is decided here; any other is stored and
        # checked by the runner
        refused = _day_too_large(data["rows"], user)
        if refused:
            return refused
        planned = not parts.small(data["rows"]) or parts.unfinished(s, user.id)
        units, _ = imports._units(data["units"])
        digest = imports._digest(data["rows"], units, data["source"])
        now = db.utcnow()
        # The file's names each mapping reads as a Spotter exercise: the rows rest on the person's own name for any of
        # them, so once this batch is published no other preview's end takes that name away (published)
        uses = sorted({rules.name_key(name) for m in data["mappings"] for chosen in (m.get("names") or {}).values()
                       for name, value in chosen.items() if value != LEFT} | set((made or {}).get("uses", [])))
        if uses:
            made = {**(made or {}), "uses": uses}
        # The file's lines, when the page sent them (G2, G3). line_sets is kept empty too: sent, it says every session's
        # sets are one a line; not sent, nothing does
        kept_lines = {name: data[name] for name in ("left_lines", *FILE_LINES)
                      if data.get(name) or (name == "line_sets" and data.get(name) is not None)}
        same = None  # the same rows sent again, the same rows left out on the page, the same lines: their one batch
        for candidate in s.scalars(select(import_store.Batch).where(
                import_store.Batch.user_id == user.id, import_store.Batch.status == "staged",
                import_store.Batch.source_digest == digest, import_store.Batch.expires_at > now)
                .order_by(import_store.Batch.id)):
            details = _meta(s, candidate)  # the batch's own record of them, a plan path's included (P6)
            if details and details.get("left_out") == data["left_out"] and all(
                    details.get(name) == kept_lines.get(name) for name in ("left_lines", *FILE_LINES)):
                same = candidate
                break
        _save_mappings(s, user.id, data["mappings"], now)
        if same is not None:
            _hand(same, made)  # anything this send made goes with that batch: its cancel takes it away too
            import_shapes.record(s, user.id, data.get("shapes", []), now)
            return {"batch": same.id}  # the same rows sent again: their one batch
        batch = import_store.Batch(user_id=user.id, namespace=data["source"], source_digest=digest, status="staged",
                                   created_at=now, expires_at=now + ROWS_LIFE,
                                   made=json.dumps(made, separators=(",", ":")) if made else None,
                                   **dict.fromkeys(import_store.COUNTS, 0))
        batch.excluded = sum(x["rows"] for x in data["left_out"])
        s.add(batch)
        s.flush()
        if not planned:
            s.add_all(import_store.Stage(user_id=user.id, batch_id=batch.id, position=k, expires_at=now + ROWS_LIFE,
                                         payload=json.dumps(row, separators=(",", ":"), default=str))
                      for k, row in enumerate(data["rows"], start=1))
            s.flush()
        meta = {"units": units, "source": data["source"], "left_out": data["left_out"]}
        cut = data.get("notes_cut") or {}
        if said or cut.get("entries"):  # Stage 9, package PX-B: what the preview says of them
            meta = {**meta, "said": said or [], "notes_cut": cut}
        if waiting is not None:  # the own exercises and names this send keeps, made once there is room (resolve)
            meta = {**meta, "waiting": waiting}
        if data.get("names_cut"):  # names a saved mapping could not hold (_mapping_kept): the preview says how many
            meta = {**meta, "names_cut": data["names_cut"]}
        if data.get("read_as"):  # how the page read the file: said again beside the preview the yes is given to
            meta = {**meta, "read_as": data["read_as"]}
        meta = {**meta, **kept_lines, **_placed(data["rows"], kept_lines)}
        _keep_meta(batch, meta)
        if planned:  # stored for the runner's check: no preview, no token, until it binds one (import_parts.bind)
            parts.put_rows(s, user.id, batch.id, data["rows"])
            s.add(import_store.Run(user_id=user.id, batch_id=batch.id, state="checking", by="web",
                                   rows_total=len(data["rows"]), created_at=now, updated_at=now))
            s.flush()
            parts.wake(s)
        else:
            out = _pend(s, user, batch, data["rows"], meta, [])
            if "error" in out:
                return out
        import_shapes.record(s, user.id, data.get("shapes", []), now)  # mapped and previewed: its shape counted
        return {"batch": batch.id}


def _refused(user, data: dict) -> dict | None:
    """What refuses a send whole, as import_entries refuses a call: no time zone, a unit Spotter does not take, a
    quantity with no unit named."""
    if user.time_zone is None:
        return _fail("time_zone_not_set", "Choose your time zone on Settings first: each row's date is checked "
                                          "against your today.")
    units, err = imports._units(data["units"])
    if err:
        return _fail(err["error"], err["message"])
    err = imports._missing_units(data["rows"], units, page=True)
    if err:
        return _fail(err["error"], err["message"] + " Choose the unit on the page, then send again.")
    if "distance_unit" not in units and any(
            isinstance(r, dict) and r.get("kind") == "lift_session" and isinstance(r.get("sets"), list)
            and any(isinstance(x, dict) and not imports._blank(x.get("distance")) and "distance_unit" not in {
                **_own_units(r.get("units")), **_own_units(x.get("units"))} for x in r["sets"])
            for r in data["rows"]):  # a set's distance in the call's unit: never assumed (imports._check_lift)
        return _fail("missing_unit", "distance_unit is missing, and a set holds a distance. Choose the unit on the "
                                     "page, then send again.")
    return None


def _pend(s, user, batch, rows: list, meta: dict, choices: list[dict]) -> dict:
    """The batch's rows decided as a write would decide them, nothing written, and the batch bound afresh: a new
    proposal (any earlier one of this batch deleted), its counts, its namespace and its page's details. The rows and
    the batch end where their send set them (ROWS_LIFE from the send, P6, the owner's ruling of 2026-12-21) and that
    end never moves: every proposal, HOLD's and a waiting preview's WAIT alike, ends by it. A Preview again made late
    in the 24 hours, or a preview waiting for room, gets what is left of them."""
    now = db.utcnow()
    if batch.expires_at <= now:
        return _fail("expired", "This preview has ended. Nothing was saved. Pick the file again.")
    bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
    out = imports._run(s, user, rows, True, meta["units"], bound=bound)
    old = _pending(s, user.id, batch)
    if old is not None:
        s.execute(delete(store.pending).where(store.pending.c.user_id == user.id, store.pending.c.token == old.token))
    # The token's copy of the page's details leaves out each sent row's lines: the batch holds them (_meta reads it)
    page = {k: v for k, v in meta.items() if k not in FILE_LINES}
    payload = {"operation": imports.KIND, "batch": batch.id, "digest": batch.source_digest, "page": page}
    token, _ = weight.pend(s, user, "web", payload, bound["evidence"],
                           duration=token_hold(batch, WAIT if meta.get("waiting") else HOLD, now))
    batch.proposal = imports._proposal(token)
    _keep_meta(batch, meta)
    batch.namespace = imports._batch_namespace(meta["source"], bound["decided"])
    for name, value in imports._six(bound["decided"], bound["failed"]).items():
        if name != "excluded":
            setattr(batch, name, value)
    keep_file_counts(batch, counts_in_file(meta, bound["decided"], bound["failed"]))
    s.flush()
    return out


def token_hold(batch, hold: timedelta, now: datetime) -> timedelta:
    """How long a preview's token lasts: hold, never past the end its send set for the rows and the batch
    (batch.expires_at, ROWS_LIFE from the send; the owner's ruling 2 of 2026-12-21), 0 once that end is past. The one
    rule for every token of a page batch: a small preview's (_pend: HOLD, or WAIT while it waits for room) and a plan's
    (import_parts.bind: TOKEN_HOLD). A batch with no end of its own (None) gets hold."""
    if batch.expires_at is None:
        return hold
    return max(timedelta(0), min(hold, batch.expires_at - now))


def _keep_meta(batch, meta: dict) -> None:
    """The page's details written to the batch (import_batch.page, P6): one home for them on both paths, read back
    through _meta once the token that also carried them has ended."""
    batch.page = json.dumps(meta, separators=(",", ":"), sort_keys=True)


def counts_in_file(meta: dict, decided: list[dict], failed: list[dict]) -> dict | None:
    """The preview's counts in the file's rows (file_counts) when the page sent each row's lines, with EXACT, whether
    they are exact (_exact), and BY_ROW, the held rows left out for another row of the file (imports.by_row), when
    there are any; None when there is nothing to keep. For keep_file_counts."""
    beaten = [r["n"] for r in decided if imports.by_row(r)]
    mine = {BY_ROW: _size(meta)(beaten) if meta.get("row_lines") else len(beaten)} if beaten else {}
    if not meta.get("row_lines"):
        return mine or None
    return {**file_counts(meta["row_lines"], decided, failed, meta.get("row_files"), meta.get("line_sets")),
            EXACT: _exact(meta, decided, failed), **mine}


def keep_file_counts(batch, counts: dict | None) -> None:
    """counts_in_file's counts kept on the batch's page details beside its counts as sent (imports._six), at each
    binding of either path (_pend; import_parts' check): the published page says the counts its preview said
    (counts_said). counts_exact is kept beside them only when they are: missing reads as not exact, so a batch bound
    before it was kept never claims it. BY_ROW is kept beside them as itself, with or without the file's lines, and an
    earlier binding's goes. Nothing when there are none."""
    if batch.page is None:
        return
    before = json.loads(batch.page)
    if counts is None and BY_ROW not in before:
        return
    page, counts = {k: v for k, v in before.items() if k not in (EXACT, BY_ROW)}, counts or {}
    in_file = {k: v for k, v in counts.items() if k not in (EXACT, BY_ROW)}
    batch.page = json.dumps({**page, **({"file_counts": in_file} if in_file else {}),
                             **({EXACT: True} if counts.get(EXACT) else {}),
                             **({BY_ROW: counts[BY_ROW]} if counts.get(BY_ROW) else {})},
                            separators=(",", ":"), sort_keys=True)


BY_ROW = "by_row"  # beside file_counts: of the held rows, those left out for another row of the file
EXACT = "counts_exact"  # beside file_counts: whether the batch's counts of the file's rows are exact
PLACED = "sets_placed"  # beside row_lines: every row has its lines, and every session says which line made each set


def _placed(rows: list, lines: dict) -> dict:
    """{PLACED: True} when the page said what each line of the file made (line_sets sent, every row with its lines, and
    set_lines answering for every session), else {}. Worked out once, from the rows as sent (_stage), so a binding
    needs only the page's details: rows taken out later take their lines with them, and leave it as it is."""
    if not lines.get("row_lines") or lines.get("line_sets") is None:
        return {}
    made = dict(lines["line_sets"])
    for n, (row, runs) in enumerate(zip(rows, lines["row_lines"]), start=1):
        if not runs or (isinstance(row, dict) and row.get("kind") == "lift_session"
                        and set_lines(row, runs, made.get(n)) is None):
            return {}
    return {PLACED: True}


def _exact(meta: dict, decided: list[dict], failed: list[dict]) -> bool:
    """Whether the counts of the file's rows (file_counts) are exact: the page said what each line made (_placed), and
    no day of food was decided in parts (one food refused or already there, the rest not). Such a day is one sent row
    of many lines: all its lines count in each group it is in, whichever food each made."""
    foods = {r["n"] for r in decided if r["kind"] == "food_entry"}
    return bool(meta.get(PLACED)) and not any(f["row"] in foods for f in failed) and not any(
        r["kind"] == "food_entry" and r.get("matched") and r.get("unmatched") for r in decided)


def _pending(s, user_id: int, batch):
    """The web proposal that binds this staged batch now (its token's hash is the batch's proposal), or None."""
    if batch.proposal is None:
        return None
    for row in s.execute(select(store.pending).where(store.pending.c.user_id == user_id,
                                                     store.pending.c.channel == "web")):
        if imports._proposal(row.token) == batch.proposal:
            return row
    return None


def _meta(s, batch) -> dict:
    """The page's details of a page batch (units, source, left_out, said, notes_cut, waiting, names_cut, as _stage
    builds them): import_batch.page once written there (0034, P6), else the page part of the batch's live token, else
    an empty dict (a chat batch, or a page batch whose token is gone and whose details were never written to it).
    Every read of a page batch's details goes through it: a plan's token carries none."""
    if batch.page is not None:
        return json.loads(batch.page)
    pending = _pending(s, batch.user_id, batch)
    if pending is None:
        return {}
    return json.loads(pending.payload).get("page") or {}


def _run_of(s, user_id: int, batch, lock: bool = False):
    """The batch's run (import_run, P6), or None: a batch with none is decided and written in one request."""
    query = select(import_store.Run).where(import_store.Run.user_id == user_id, import_store.Run.batch_id == batch.id)
    return s.scalar(query.with_for_update() if lock else query)


def _has_rows(s, user_id: int, batch) -> bool:
    """Whether a plan path's send still holds its rows (import_rows)."""
    return s.scalar(select(import_store.Rows.batch_id).where(
        import_store.Rows.user_id == user_id, import_store.Rows.batch_id == batch.id).limit(1)) is not None


def _recheck(s, user_id: int, batch, run) -> None:
    """A run's preview set aside for a new one (P6, 6.2: a choice, Preview again, a resolve): its token deleted and
    the run checking again, its failed tries forgotten, in one UPDATE; the runner plans and binds it afresh."""
    old = _proposal_row(s, user_id, batch)
    if old is not None:
        s.execute(delete(store.pending).where(store.pending.c.user_id == user_id, store.pending.c.token == old.token))
    batch.proposal = None
    runs = import_store.runs
    s.execute(update(runs).where(runs.c.user_id == user_id, runs.c.batch_id == batch.id,
                                 runs.c.state.in_(("checking", "ready")))
              .values(state="checking", attempts=0, last_error=None, next_attempt_at=None, claimed_by=None,
                      claim_until=None, updated_at=db.utcnow()))
    s.expire(run)
    s.flush()
    _parts().wake(s)


def _rows(s, user_id: int, batch_id: int) -> list:
    return [json.loads(text) for text in s.scalars(
        select(import_store.Stage.payload).where(import_store.Stage.user_id == user_id,
                                                 import_store.Stage.batch_id == batch_id)
        .order_by(import_store.Stage.position))]


def _choices(s, user_id: int, batch_id: int) -> list[dict]:
    # A choice's part: a cardio day's one activity, or a measurement day's one kind (waist, hips), else every one
    return [{"kind": c.kind, "part": c.part if c.kind == "cardio_entry" else c.measure, "from": c.from_date,
             "to": c.to_date, "choice": c.choice} for c in s.scalars(
        select(import_store.Choice).where(import_store.Choice.user_id == user_id,
                                          import_store.Choice.batch_id == batch_id).order_by(import_store.Choice.id))]


def _batch(s, user_id: int, batch_id, lock: bool = False):
    found = common.entry_id(batch_id)
    if found is None:
        return None
    query = select(import_store.Batch).where(import_store.Batch.user_id == user_id, import_store.Batch.id == found)
    return s.scalar(query.with_for_update() if lock else query)


def _clear(s, user_id: int, batch, status: str | None) -> None:
    """A staged batch's proposal and staged rows deleted, and its status set (None: left as it is). A batch that ends
    unpublished (cancelled or expired) first takes away what its preview made (_undoes); the caller holds the
    account's lock. The one way a page batch ends unpublished: a run's (P6, checking or ready) has its own
    reservations deleted first, so _undoes never counts them as a use, then what its preview made taken back, then
    its run, parts and stored rows deleted."""
    ending = status in ("cancelled", "expired")
    run = _run_of(s, user_id, batch) if ending else None
    mine = (import_store.run_exercises, import_store.parts, import_store.runs, import_store.row_chunks)
    if run is not None:
        reserved = mine[0]
        s.execute(delete(reserved).where(reserved.c.user_id == user_id, reserved.c.batch_id == batch.id))
    if ending:
        _undoes(s, user_id, batch)
    if run is not None:
        for table in mine[1:]:
            s.execute(delete(table).where(table.c.user_id == user_id, table.c.batch_id == batch.id))
        s.expire(run)
    old = _proposal_row(s, user_id, batch)  # a page's or an assistant's: either kind of preview ends here
    if old is not None:
        s.execute(delete(store.pending).where(store.pending.c.user_id == user_id, store.pending.c.token == old.token))
    s.execute(delete(import_store.stages).where(import_store.stages.c.user_id == user_id,
                                                import_store.stages.c.batch_id == batch.id))
    if status is not None:
        imports._settle(s, batch, status)
        s.expire(batch, ["status"])


def _hand(batch, made: dict | None) -> None:
    """What a preview made, added to a staged batch's own record (its made column), so that batch's cancel or end
    takes it away."""
    if not made:
        return
    held = json.loads(batch.made) if batch.made else {}
    for name, values in made.items():
        held[name] = held.get(name, []) + [v for v in values if v not in held.get(name, [])]
    batch.made = json.dumps(held, separators=(",", ":"))


def _undoes(s, user_id: int, batch) -> None:
    """Cancel means cancel (the owner's ruling, 2026-12-20): what a staged batch's preview made of the person's
    exercises is taken back when the batch is cancelled or ends unpublished. A name of theirs it pointed elsewhere
    points where it pointed before, and one it made is taken off, each only while it still points where the preview
    put it. An own exercise it made is deleted, as hide deletes one, only while it is as made and nothing uses it: an
    entry, a goal, a routine, a note or a name of theirs. One it showed again is hidden again while it is as shown. An
    exercise another staged preview's rows name, or another import's plan reserved, goes to that batch's record
    instead, to be taken back when that one ends, with its hidden mark when it has one. One the person had before, or
    that an entry now uses, stays. A hidden mark a published batch handed here (_hide_kept) is kept now. Each change
    keeps its version first (_take_back, the rule an undo's end shares)."""
    if not batch.made:
        return
    from app.models import Exercise
    from app.services import exercises_own
    made, batch.made = json.loads(batch.made), None
    for key, to, before in reversed(made.get("aliases", [])):
        row = s.scalar(select(ExerciseAlias).where(ExerciseAlias.user_id == user_id, ExerciseAlias.words_key == key))
        if row is None or row.exercise_id != to:
            # Taken off or pointed elsewhere since: that later choice stands. A later live preview that pointed it
            # elsewhere recorded this preview's target as the name's before: it now puts back what this one found.
            _pass_on(s, user_id, batch, key, to, before)
            continue
        back = s.scalar(select(Exercise).where(Exercise.id == before, or_(
            Exercise.user_id.is_(None), Exercise.user_id == user_id))) if before is not None else None
        exercises_own._keep(s, row, exercises_own.ALIAS_KIND, "web")
        if back is None:
            s.delete(row)
        else:
            row.exercise_id, row.scope = back.id, back.scope
    s.flush()
    others = _others(s, user_id, batch)
    _take_back(s, user_id, batch, made, others)
    # A hidden mark handed here by a published batch whose exercise this batch's rows named: kept now this one ends
    mine = {entry[0] for entry in made.get("exercises", []) + made.get("shown", [])}
    _hide_kept(s, user_id, batch.id, [x for x in made.get("hide", []) if x[0] not in mine], others)
    common.own(s, user_id)  # the person's list read afresh in this transaction


# What becomes of each own exercise an import's preview made, once the import is cancelled, ends unpublished or is
# undone (_take_back): goes (deleted), hidden (hidden again, as before the preview showed it), undone (hidden by the
# undo: only the import's own entries, deleted, name it; the owner's ruling of 2026-12-21, "Hide it"), or one of the
# stays. In this order the undo's view says them.
TAKEN_SAID = {
    "goes": "{name} goes: nothing of yours names it.",
    "hidden": "{name} is hidden again, as it was before this import.",
    "undone": ("{name} is hidden, not deleted: only this import's entries name it, and the undo deletes them. "
               "Restoring one of them, or importing the file again, shows it again."),
    "filed": "{name} is hidden, not deleted, as your file held it: only this import's entries name it.",
    "used": "{name} stays: something of yours names it besides this import's entries.",
    "changed": "{name} stays: it changed since this import made it.",
    "kept_hidden": "{name} stays hidden.",
    "another": "{name} stays: another import names it.",
}


def _take_back(s, user_id: int, batch, made: dict, others: list[tuple], *, apply: bool = True) -> list[tuple]:
    """Cancel's rule for the own exercises a batch's preview made or showed again (made's exercises and shown), the
    one rule a cancel, an end unpublished and an undo take them back by (the owner's rulings of 2026-12-20 and
    2026-12-21): one made is deleted, as hide deletes one, only while it is as made and nothing uses it (an entry,
    deleted ones too, a goal, a routine, a note, a kept version, a name of the person's, or another import's plan);
    its own plan is never a use (exercises_own._in_use, besides). One that only the batch's own entries name, each
    deleted (_not_a_use: an undo took it back, or the person deleted it), is hidden, never deleted, its hide marked as
    an undo's, so a restore of one of them shows it again (exercises_own.hide_undone, show_for). One shown again is
    hidden again while it is as shown, as it was before: an undo's hide marked as one again. One another live import
    names (_heir_of) goes to that batch's record instead, with its hidden mark when it has one, to be taken back when
    that one ends. One gone is passed over; one changed since, or used by anything else, stays. [(name, what, exercise
    id)] in made's order, what one of TAKEN_SAID's keys; apply False decides and changes nothing (the undo's view,
    where the entries the undo would take back count as deleted). A batch never published has no entries: an end
    unpublished decides as before."""
    from app.models import Exercise
    from app.services import exercises_own
    hide = {exercise_id: revision for exercise_id, revision in made.get("hide", [])}
    reserving = _reserving(s, user_id, batch.id)
    no_use = _not_a_use(s, user_id, batch, taking=not apply)
    out = []
    for name, entries in (("exercises", made.get("exercises", [])), ("shown", made.get("shown", []))):
        for entry in entries:
            exercise_id, revision = entry[0], entry[1]
            row = s.scalar(select(Exercise).where(Exercise.user_id == user_id, Exercise.id == exercise_id))
            if row is None:
                continue  # gone already: nothing to take back or to say
            if row.revision != revision or (name == "shown" and row.retired):
                # changed by the person since, or hidden already (by the person, or by the file's own mark)
                out.append((row.name, "kept_hidden" if row.retired else "changed", row.id))
                continue
            heir = _heir_of(s, user_id, row, others, reserving)
            if heir is not None:
                out.append((row.name, "another", row.id))
                if apply:
                    _hand(heir, {name: [entry],
                                 **({"hide": [[exercise_id, hide[exercise_id]]]} if exercise_id in hide else {})})
                continue
            if name == "shown":
                out.append((row.name, "hidden", row.id))
                if apply:
                    if len(entry) > 4 and entry[4]:  # an undo's hide before the preview showed it: one again
                        exercises_own.hide_undone(s, row, "web")
                    else:
                        exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
                        row.retired = True
                    if len(entry) >= 4:  # the link and category it had before the preview brought it back
                        row.linked_id, row.category = entry[2], entry[3]
                continue
            if s.scalar(select(ExerciseAlias.id).where(ExerciseAlias.user_id == user_id,
                                                       ExerciseAlias.exercise_id == row.id).limit(1)) is not None or \
                    exercises_own._in_use(s, user_id, row, batch.id, but=no_use):
                out.append((row.name, "used", row.id))
                continue
            if exercises_own._in_use(s, user_id, row, batch.id):  # its own entries alone, each deleted, name it
                # One the file held hidden (its mark, still owed after a stop part way) is hidden as the file held it,
                # never as the undo's: a restore of an entry does not show what the file hid
                filed = exercise_id in hide
                out.append((row.name, "filed" if filed else "undone", row.id))
                if apply:
                    if filed:
                        exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
                        row.retired = True
                    else:
                        exercises_own.hide_undone(s, row, "web")
                continue
            out.append((row.name, "goes", row.id))
            if apply:
                exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
                s.delete(row)
    s.flush()
    return out


def _not_a_use(s, user_id: int, batch, *, taking: bool) -> dict:
    """{kind: the ids, as a subquery, of the batch's own written entries that are no use of an exercise it made}: each
    deleted now (an undo took it back, or the person deleted it since: it still exists, so it is a reason to hide, never
    to delete). taking (the undo's view, before the undo): each the undo would take back too, live and as the import
    wrote it (its revision the item's), while the undo still reaches the batch (import_undo's rule: no more than
    common.VERSION_DAYS since it was written). exercises_own._in_use reads it."""
    from app.services import exercises_own
    Item = import_store.Item
    reach = taking and not _past_undo(s, user_id, batch)
    out = {}
    for kind in exercises_own.UNDONE_KINDS:
        model = import_store.destinations()[kind]
        deleted = model.deleted_at.is_not(None)
        query = (select(Item.entry_id).join(model, (model.user_id == Item.user_id) & (model.id == Item.entry_id))
                 .where(Item.user_id == user_id, Item.batch_id == batch.id, Item.kind == kind,
                        Item.outcome == "written", or_(deleted, model.revision == Item.revision) if reach else deleted))
        out[kind] = query
    return out


def _past_undo(s, user_id: int, batch) -> bool:
    """Whether an undo now reaches none of the batch's entries, as import_undo decides it: written more than
    common.VERSION_DAYS ago (a batch written in parts, since its run was done)."""
    since = db.utcnow() - timedelta(days=common.VERSION_DAYS)
    run = _run_of(s, user_id, batch)
    if run is not None:
        return run.done_at is not None and run.done_at <= since
    return batch.published_at is not None and batch.published_at <= since


def after_undo(s, user_id: int, batch) -> None:
    """The end of a published batch's undo (the frozen seam with the runner: import_undo.confirm calls it once an
    inline undo took something back, import_parts once at the end of an undo in parts, a stop after a partial write
    included). The own exercises the batch's preview made taken back by cancel's rule (_take_back, the owner's rulings
    of 2026-12-21): its own plan never counted as a use, and one only its own entries, deleted now, name hidden; then
    every hidden mark it still owes kept, by the settle the end of a write shares (_hide_kept): an exercise another
    import still names stays shown for it. Its record keeps what else it holds (its names, the undo's sentences). In
    the caller's transaction, the account held."""
    if not batch.made:
        return
    made = json.loads(batch.made)
    others = _others(s, user_id, batch)
    taken = _take_back(s, user_id, batch, made, others)
    settled = {exercise_id for _, what, exercise_id in taken if what in ("goes", "another")}
    marks = [x for x in made.get("hide", []) if x[0] not in settled]
    left = {k: v for k, v in made.items() if k not in ("exercises", "shown", "hide")}
    batch.made = json.dumps(left, separators=(",", ":")) if left else None
    _hide_kept(s, user_id, batch.id, marks, others)
    common.own(s, user_id)  # the person's list read afresh in this transaction


def undo_own(s, user_id: int, batch) -> dict | None:
    """What an undo of this published batch would do to the own exercises its preview made, decided now by the rule
    the undo's end applies (after_undo), nothing changed: {line, lines}, the count of each outcome and a sentence an
    exercise (TAKEN_SAID, SAID_SHOWN at most), or None when it made none. The entries the undo would take back count
    as taken back (_take_back with apply False)."""
    if not batch.made:
        return None
    made = json.loads(batch.made)
    if not (made.get("exercises") or made.get("shown")):
        return None
    taken = _take_back(s, user_id, batch, made, _others(s, user_id, batch), apply=False)
    if not taken:
        return None
    n = len(taken)
    counts = {what: sum(1 for _, w, _ in taken if w == what) for what in TAKEN_SAID}
    stays = sum(counts[what] for what in ("used", "changed", "kept_hidden", "another"))
    parts = [f"{formatting.show(k, 'count')} {one if k == 1 else many}" for k, one, many in (
        (counts["goes"], "goes", "go"), (counts["hidden"], "is hidden again", "are hidden again"),
        (counts["undone"] + counts["filed"], "is hidden", "are hidden"), (stays, "stays", "stay")) if k]
    order = list(TAKEN_SAID)  # what goes first, then what is hidden, then what stays
    lines = [TAKEN_SAID[what].format(name=name) for name, what, _ in sorted(taken, key=lambda x: order.index(x[1]))]
    if len(lines) > SAID_SHOWN:
        lines = lines[:SAID_SHOWN] + [f"And {formatting.show(len(lines) - SAID_SHOWN, 'count')} more."]
    return {"line": f"This import made {formatting.show(n, 'count')} {'exercise' if n == 1 else 'exercises'} of your "
                    f"own. Once it is undone, {lifts_service._joined(parts)}.", "lines": lines}


def _pass_on(s, user_id: int, batch, key: str, to, before) -> None:
    """A name this batch pointed at `to` that another live preview pointed elsewhere since: that preview's record
    of the name's before (`to`) becomes this one's before, so its own end puts back what was there first."""
    for other, _ in _others(s, user_id, batch):
        if not other.made:
            continue
        held = json.loads(other.made)
        changed = [[k, x, before if k == key and b == to else b] for k, x, b in held.get("aliases", [])]
        if changed != held.get("aliases", []):
            other.made = json.dumps({**held, "aliases": changed}, separators=(",", ":"))


def _proposal_row(s, user_id: int, batch):
    """The proposal that binds this staged batch now, a page's or an assistant's (its token's hash is the batch's
    proposal), or None."""
    if batch.proposal is None:
        return None
    for row in s.execute(select(store.pending).where(store.pending.c.user_id == user_id)):
        if imports._proposal(row.token) == batch.proposal:
            return row
    return None


def _named(rows) -> set[str]:
    """The name keys (rules.name_key, as the alias lookup reads a name) of every exercise the rows name."""
    keys: set[str] = set()
    stack = [rows]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            for field, inner in value.items():
                if field == "exercise" and isinstance(inner, str):
                    keys.add(rules.name_key(inner))
                else:
                    stack.append(inner)
        elif isinstance(value, list):
            stack.extend(value)
    return keys


def _batch_rows(s, user_id: int, batch) -> list:
    """A staged batch's rows: a page's staged rows, a plan path's stored rows (import_rows, P6), or an assistant's, as
    its proposal holds them."""
    rows = _rows(s, user_id, batch.id)
    if rows:
        return rows
    if _has_rows(s, user_id, batch):
        return _parts().stage_rows(s, user_id, batch.id)
    pending = _proposal_row(s, user_id, batch)
    try:
        payload = json.loads(pending.payload) if pending is not None else {}
        return json.loads(payload["sent"])["rows"] if "sent" in payload else []
    except (TypeError, ValueError, KeyError) as unread:
        log.warning("An import batch's stored rows could not be read: %s", type(unread).__name__)
        return []


def _others(s, user_id: int, batch) -> list[tuple]:
    """Each other live staged batch of the person's, a page's or an assistant's, with the name keys its rows rest on:
    the exercises they name and the person's own names its send kept or confirmed."""
    out = []
    for b in s.scalars(select(import_store.Batch).where(
            import_store.Batch.user_id == user_id, import_store.Batch.status == "staged",
            import_store.Batch.id != batch.id, import_store.Batch.expires_at > db.utcnow())
            .order_by(import_store.Batch.id)):
        uses = json.loads(b.made).get("uses", []) if b.made else []
        out.append((b, _named(_batch_rows(s, user_id, b)) | set(uses)))
    return out


def _aliases(s, user_id: int) -> dict:
    """The person's own names: {words_key: exercise id}."""
    return dict(s.execute(select(ExerciseAlias.words_key, ExerciseAlias.exercise_id).where(
        ExerciseAlias.user_id == user_id)).all())


def _heir(s, user_id: int, row, others: list[tuple]):
    """The first of others whose rows name this exercise, as the alias lookup reads a name (case, spacing, the
    person's own names for it), or None."""
    mine = {rules.name_key(row.name)} | {k for k, x in _aliases(s, user_id).items() if x == row.id}
    return next((b for b, keys in others if keys & mine), None)


# The run states whose batch will still settle what is handed to its record: a plan checked or ready (its cancel, end
# or publish settles it), an import being written (its end) or being undone (its undo's end, after_undo). A run done
# or stopped settles nothing more.
SETTLES = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")


def _reserving(s, user_id: int, batch_id: int) -> dict:
    """{own exercise id: the batch}: each own exercise another batch's plan reserved (import_run_exercise, joined to
    the person's own exercises), whose run will still settle what its record is handed (SETTLES), the first such
    batch by id. The second holder of "an import still names this exercise" (P6), beside a staged batch's rows."""
    from app.models import Exercise
    R, Run, B = import_store.RunExercise, import_store.Run, import_store.Batch
    out: dict = {}
    for exercise_id, batch in s.execute(
            select(R.exercise_id, B).join(Exercise, Exercise.id == R.exercise_id)
            .join(Run, (Run.user_id == R.user_id) & (Run.batch_id == R.batch_id))
            .join(B, (B.user_id == R.user_id) & (B.id == R.batch_id))
            .where(R.user_id == user_id, R.batch_id != batch_id, Exercise.user_id == user_id,
                   Run.state.in_(SETTLES)).order_by(R.batch_id)):
        out.setdefault(exercise_id, batch)
    return out


def _heir_of(s, user_id: int, row, others: list[tuple], reserving: dict):
    """The batch that still names this own exercise, for what is handed to it: another live staged batch whose rows
    name it (_heir), else another import whose plan reserved it (_reserving); None when none does."""
    heir = _heir(s, user_id, row, others)
    return heir if heir is not None else reserving.get(row.id)


def _hide_kept(s, user_id: int, batch_id: int, marks: list, others: list[tuple]) -> None:
    """Each own exercise a Spotter export held hidden ([id, revision], made or shown again by a preview so its rows
    could match it) hidden again once that batch (batch_id) is published, written or undone, as it was in the file: a
    version kept first, then hidden, never deleted (one with no live entry under it comes back hidden too). Only while
    it is as the preview left it: one gone, hidden already or changed by the person since stays as it is. One another
    import still names (_heir_of: a live staged batch's rows, or another import's plan, accepted or not, P6) stays
    shown for it, and the mark goes to that batch's record, kept when that one ends. The one settle of hidden marks:
    the end of a write (_published_hides), a cancel or an end unpublished (_undoes) and an undo's end (after_undo)."""
    from app.models import Exercise
    from app.services import exercises_own
    reserving = _reserving(s, user_id, batch_id) if marks else {}
    for exercise_id, revision in marks:
        row = s.scalar(select(Exercise).where(Exercise.user_id == user_id, Exercise.id == exercise_id))
        if row is None or row.retired or row.revision != revision:
            continue
        heir = _heir_of(s, user_id, row, others, reserving)
        if heir is not None:
            _hand(heir, {"hide": [[exercise_id, revision]]})
            continue
        exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
        row.retired = True
    s.flush()


def _published_hides(s, user_id: int, batch) -> None:
    """A published batch's hidden marks kept (_hide_kept), then taken off its record."""
    if not batch.made:
        return
    made = json.loads(batch.made)
    marks = made.pop("hide", [])
    if not marks:
        return
    _hide_kept(s, user_id, batch.id, marks, _others(s, user_id, batch))
    batch.made = json.dumps(made, separators=(",", ":"))
    common.own(s, user_id)


def published(s, user_id: int, batch, rows: list, *, hides: bool = True) -> None:
    """A batch just published, a page's or an assistant's: its hidden marks kept (_published_hides), and what its rows
    rest on taken off every other live preview's record, so no other preview's cancel or end takes it away: an own
    exercise its rows name (as the alias lookup reads a name) and a name of the person's its send kept or confirmed.
    hides False (P6: a batch accepted to be written in parts) leaves the hidden marks for the runner, which keeps them
    once the batch is written (import_parts, by _published_hides); every caller today leaves it True."""
    if hides:
        _published_hides(s, user_id, batch)
    from app.models import Exercise
    keys = _named(rows) | set(json.loads(batch.made).get("uses", []) if batch.made else [])
    aliases = _aliases(s, user_id)
    ids = {aliases[k] for k in keys if k in aliases} | {
        e.id for e in s.scalars(select(Exercise).where(Exercise.user_id == user_id)) if rules.name_key(e.name) in keys}
    for other, _ in _others(s, user_id, batch):
        if not other.made:
            continue
        held = json.loads(other.made)
        kept = {**held, "aliases": [a for a in held.get("aliases", []) if a[0] not in keys],
                "exercises": [x for x in held.get("exercises", []) if x[0] not in ids],
                "shown": [x for x in held.get("shown", []) if x[0] not in ids]}
        if kept != held:
            other.made = json.dumps(kept, separators=(",", ":")) if any(kept.values()) else None


def end_expired() -> bool:
    """The sweep's step for imports (calllog.sweep): every batch past its end that was never published (staged,
    expired or cancelled), one account at a time, each its own transaction, in the order cancel and the yes take
    their locks: the account first, then its batches, then what hangs from them. A staged one is ended (_clear,
    expired: what its preview made taken back, its proposal and staged rows deleted), then each is deleted, its
    choices with it. False when an account's step failed: the sweep tries again at its retry."""
    B, now, done = import_store.Batch, db.utcnow(), True
    ended, stages = B.status.in_(("staged", "expired", "cancelled")), import_store.stages
    with db.new_session() as s:  # each reads its expiry index
        due = sorted(set(s.scalars(select(B.user_id).where(B.expires_at <= now, ended)))
                     | set(s.scalars(select(stages.c.user_id).where(stages.c.expires_at <= now))))
    for user_id in due:
        try:
            with db.session_scope() as s:
                if lock_user(s, user_id) is None:
                    continue  # the account is gone, and its batches with it
                batches = list(s.scalars(select(B).where(B.user_id == user_id, B.expires_at <= now, ended)
                                         .order_by(B.id).with_for_update()))
                for batch in batches:
                    if batch.status == "staged":
                        _clear(s, user_id, batch, "expired")
                    else:
                        s.execute(delete(import_store.stages).where(import_store.stages.c.user_id == user_id,
                                                                    import_store.stages.c.batch_id == batch.id))
                if batches:
                    s.execute(delete(import_store.batches).where(
                        import_store.batches.c.user_id == user_id,
                        import_store.batches.c.id.in_([b.id for b in batches]),
                        import_store.batches.c.status.in_(("staged", "expired", "cancelled"))))
                # Any staged row left past its end (a published batch's included): its batch is kept
                s.execute(delete(stages).where(stages.c.user_id == user_id, stages.c.expires_at <= now))
        except Exception as exc:  # noqa: BLE001 - one account's failure never costs another's; the sweep retries
            done = False
            log.warning("Could not end an account's expired imports: %s", type(exc).__name__)
    return done


def _save_mappings(s, user_id: int, mappings: list[dict], now) -> None:
    """Each mapping saved against its headers' fingerprint. A name the person chose is kept only when it is on
    Spotter's list now (or LEFT): the next file of this shape is offered it again, and confirms it again."""
    listed = {kind: {e.name for e in common.exercises(s, kind, user_id)} | {LEFT} for kind in NAME_LISTS} if any(
        m.get("names") for m in mappings) else {}  # the person's own list: their own exercises too (Stage 9)
    for mapping in mappings:
        if mapping.get("names"):
            mapping = {**mapping, "names": {kind: {k: v for k, v in chosen.items() if v in listed[kind]}
                                            for kind, chosen in mapping["names"].items()}}
        mark, kept_text = fingerprint(mapping["headers"]), _text(mapping)
        # One statement: a row another send saved a moment ago is updated, never a unique violation
        import_store.upsert(s, import_store.mappings, ("user_id", "fingerprint"),
                            {"user_id": user_id, "fingerprint": mark, "shape": mapping["shape"], "mapping": kept_text,
                             "created_at": now, "used_at": now},
                            {"shape": mapping["shape"], "mapping": kept_text, "used_at": now})
    if mappings:
        s.flush()
        kept = select(import_store.Mapping.id).where(import_store.Mapping.user_id == user_id).order_by(
            import_store.Mapping.used_at.desc(), import_store.Mapping.id.desc()).limit(MAPPINGS_KEPT)
        s.execute(delete(import_store.Mapping).where(import_store.Mapping.user_id == user_id,
                                                     import_store.Mapping.id.not_in(kept.scalar_subquery())))


def page_data(user_id: int) -> dict:
    """What the empty page carries for its script, in the page itself (the script makes no request): the saved
    mappings, newest first, Spotter's exercise names, for lifts and cardio what the page needs to read a file's
    name as Spotter reads it (_resolver), and the account's time zone, which the page reads a file's times in, never
    the device's (zone)."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        saved = [json.loads(text) for text in s.scalars(
            select(import_store.Mapping.mapping).where(import_store.Mapping.user_id == user_id)
            .order_by(import_store.Mapping.used_at.desc(), import_store.Mapping.id.desc()).limit(MAPPINGS_KEPT))]
        # The person's own list (Stage 9, package PX-B): Spotter's names and their own exercises, theirs alone.
        lift_names = [e.name for e in common.exercises(s, "lift", user_id)]
        cardio_names = [e.name for e in common.exercises(s, "cardio", user_id)]
        return {"saved": saved, "lifts": lift_names, "cardio": cardio_names,
                "zone": user.time_zone if user is not None else None,
                "names": {"lift": _resolver(s, user_id, lift_names, True),
                          "cardio": _resolver(s, user_id, cardio_names, False)}}


def _detail_rules(levels: dict) -> dict:
    """What details.check takes, for the page to send no detail it refuses: {level: {name: rule}} for {the page's word for
    a level: the level}, and how many words a label holds. A rule is an amount's ends, steps and places, in the way of
    saying it that has the name (zero and by turn that into what is kept), or the words of a closed list with what each
    means ("" for nothing to keep), or a label's most characters. All of it from shapes.DETAILS."""
    out: dict = {"words": shapes.WORDS}
    for name, level in levels.items():
        out[name] = {}
        for row in shapes.details_of(level):
            if row.kept == shapes.AMOUNT:
                ends = {"above": row.above, "at_most": row.at_most, "places": row.places}
                out[name][row.name] = {"low": row.low, "high": row.high, "step": row.step, **ends}
                for way in row.ways:
                    low, high = sorted((end - way.zero) / way.by for end in (row.low, row.high))
                    out[name][way.name] = {"low": low if way.least is None else max(low, way.least), "high": high,
                                           "step": row.step and row.step / abs(way.by), "zero": way.zero, "by": way.by, **ends}
                continue
            rule = {"letters": shapes.WORD_MAX} if row.kept == shapes.LABEL else {}
            if row.states:
                rule["words"] = {**{shapes.key(word): "" for word in row.nothing},
                                 **{shapes.key(word): one.word for one in row.states for word in (one.word, *one.others)}}
                rule["shown"] = [one.word for one in row.states]
            out[name][row.name] = rule
    return out


AS_LOGGED = {"reps": 1, "weight_kg": 0}  # a set of reps at no added weight: what a plain word's pick is judged on


def _resolver(s, user_id: int, names: list[str], logging: bool) -> dict:
    """One list's matcher, as rules builds it, for the page to read a file's name with no request: the key of each
    name and alias (rules.name_key over "Name (Equipment)" at each place, rules._places), each plain word with its
    candidates, and the texts close names are found among, in rules' own order (rules._closest, difflib's ratio).
    logging (lifts): a plain word comes first and carries the lift log picks for it, as log picks for a person's own
    words (rules.check_session with logging: the candidates that fit a set of reps, the person's history from
    lifts.last_logged); None when two or more of them are logged, where log asks the person. Cardio is matched as
    cardio matches (rules.match_exercise): a name, an alias, then a word, never picked. details: what a detail may be, for
    this list's kind of file (_detail_rules). records: each lift that
    records a time, or a distance and a time, with those words (rules.records); every other records reps.
    The person's own (Stage 9, package PX-B), read first as rules reads them (rules._own_hit): mine, each name of theirs
    for an exercise of this list, and own_keys, each own exercise of this list by its key; own lists those exercises.
    The shared matcher and the close names are over Spotter's names alone (rules._shared)."""
    mine = common.own(s, user_id)
    own = [n for n in names if n in mine.rows]
    look = rules._lookup(tuple(n for n in names if n not in mine.rows))
    last = {}
    if logging:
        last = lifts_service.last_logged(s, user_id, sorted({c for _, cs in look.words.values() for c in cs}))
    words = {key: {"word": word, "candidates": list(candidates),
                   "pick": rules._pick(word, candidates, last, AS_LOGGED)[0] if logging else None}
             for key, (word, candidates) in look.words.items()}
    out = {"details": _detail_rules({"set": "set", "whole": "lift_session"} if logging else {"whole": "cardio_entry"}),
           "logging": logging, "names": look.names, "aliases": look.aliases, "words": words,
           "close": [[text, name] for text, name in look.close.items()], "longest": rules.NAME_MAX,
           "shown": rules.CLOSE_SHOWN,
           "own": own, "own_keys": {rules.name_key(n): n for n in own},
           "mine": {key: name for key, name in mine.aliases.items() if name in names}}
    if logging:
        out["records"] = {n: rules.records(n) for n in names if n not in mine.rows and rules.records(n) != "reps"}
        out["records"].update({n: mine.rows[n].records for n in own if mine.rows[n].records not in (None, "reps")})
    return out


# ---------------------------------------------------------------- the preview

def view(user_id: int, batch_id, review: bool = False) -> dict | None:
    """See the module notes. None when the batch is not this person's. A staged batch whose rows now decide otherwise
    than the preview it is bound to (an entry logged or deleted since, on one of its days) carries a version no yes
    takes (_drifted): its yes writes nothing, binds it afresh and says so, so a yes never writes other than the page
    the person saw said. A batch with a run (P6) is drawn from the run, never decided (_run_view). A staged batch
    whose preview's token ended while its rows live answers expired with again: the page offers Preview again."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        batch = _batch(s, user_id, batch_id) if user is not None else None
        if batch is None:
            return None
        counts, counted_in = counts_said(batch)
        shown = {"batch": batch.id, "status": batch.status, "counts": counts, **_refused_words(batch),
                 **({"not_exact": True} if counted_in == NOT_EXACT else {})}
        if batch.status in ("published", "undone") and (filled := filled_count(s, user.id, batch.id)):
            shown["filled"] = filled
        run = _run_of(s, user.id, batch)
        if run is not None:
            return {**shown, **_run_view(s, user, batch, run, review)}
        pending = _pending(s, user.id, batch) if batch.status == "staged" else None
        now = db.utcnow()
        if batch.status == "staged" and (pending is None or batch.expires_at <= now):
            return {**shown, "status": "expired", **_again_offered(batch, now)}
        if pending is None:
            return shown
        if pending.expires_at <= now:  # the token ended, the rows live on (ROWS_LIFE): offered again
            return {**shown, "status": "expired", **_again_offered(batch, now)}
        meta = _meta(s, batch)
        choices = _choices(s, user.id, batch.id)
        bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
        rows = _rows(s, user.id, batch.id)
        out = imports._run(s, user, rows, True, meta["units"], bound=bound)
        preview = _preview(s, user, batch, out, bound, meta, review, rows)
        if meta.get("waiting"):
            preview["waiting"] = _waiting_view(s, user.id, meta["waiting"], rows)
        if _moved(pending, bound):
            preview["version"] = common.fingerprint("import_page_moved", {"proposal": batch.proposal})
        # A yes that would pass the 24-hour window, or wait behind an unfinished run, is accepted and written in
        # parts (P6): the preview says so in place of today's lines, which a yes that fits keeps word for word
        if not out.get("within_import_limit", True) and "error" not in out:
            parts = _parts()
            fits = parts.window(s, user, parts.Decision(out, bound))  # part by part, as the runner will write it
            preview["window_line"] = _window_line(s, user, preview["writes"], {
                "now": fits.now, "later": fits.later, "next_at": fits.next_at})
        if "error" not in out and (not out.get("within_import_limit", True) or _parts().unfinished(s, user.id)):
            preview["promise"] = PROMISE
        shown.pop("not_exact", None)  # this preview was decided now, and says so of its own counts
        return {**shown, **preview}


def filled_count(s, user_id: int, batch_id: int) -> int:
    """How many entries of the person's a batch gave what nobody had said of them (imports.fill)."""
    item = import_store.Item
    return s.scalar(select(func.count()).select_from(item).where(
        item.user_id == user_id, item.batch_id == batch_id, import_store.is_filled(item)))


# The page's promise for a yes written in parts (P6): the plan path's preview, and a small one whose yes would pass the
# 24-hour window or wait behind an unfinished run. A small yes that fits keeps today's line. An undo counts entries
# more than 90 days old as past its reach (import_undo), so the promise is bounded by that, never "at any time".
PROMISE = ("Your yes writes what this preview shows, in parts, by itself. You can leave this page. If you change a day "
           "this import writes, Spotter leaves that day for you to look at and writes the rest; a day you do not look "
           "at keeps your entries after 30 days. You can undo the whole import while it is written and for 90 days "
           "after.")


def _again_offered(batch, now) -> dict:
    """{again: True} for a staged page batch whose rows live on past its preview's token (P6), else {}: a batch
    already ended (cancelled, expired, refused at its check) has no rows to preview again."""
    live = batch.status == "staged" and batch.page is not None and batch.expires_at > now
    return {"again": True} if live else {}


def _refused_words(batch) -> dict:
    """{refused: words} for a page batch the runner's check refused (P6, 6.1: import_parts kept its words on the batch's
    page details, page.refused, and ended it expired), so the page the person lands on says why; else {}."""
    if batch.status != "expired" or batch.page is None:
        return {}
    words = json.loads(batch.page).get("refused")
    return {"refused": words} if isinstance(words, str) and words else {}


def _window_line(s, user, writes: int, window: dict | None) -> str | None:
    """The preview's words for a yes past the 24-hour window (P6, in place of "This import would be refused now"):
    how many entries are written now, how many later and from when. window: {now, later, next_at}, the one reckoning
    of it (import_parts.window: part by part, as the runner writes them), the plan's own as its stored preview holds
    it, or today's path's worked out by the caller. None when every entry fits now."""
    limit = imports.IMPORT_LIMIT
    if not window:
        return None
    fit, later, next_at = window["now"], window["later"], window["next_at"]
    next_at = datetime.fromisoformat(next_at) if isinstance(next_at, str) else next_at
    if not later or next_at is None:
        return None
    return (f"Spotter imports up to {imports._n(limit, 'entry', 'entries')} in any {imports.IMPORT_HOURS} hours. "
            f"{imports._n(fit, 'is', 'are')} written in the next few minutes, the other "
            f"{formatting.show(later, 'count')} by {'itself' if later == 1 else 'themselves'} from about "
            f"{_at(next_at, user)}. You do not need to come back.")


def _run_view(s, user, batch, run, review: bool) -> dict:
    """A batch with a run, as the page draws it (P6), read and never decided: checking (its rows, behind another,
    tried again); ready, its stored preview (import_run.preview) with the token's version and end; expired, offered
    again while its rows live; accepted, its progress (import_parts.progress) in the page's words."""
    now = db.utcnow()
    if batch.status == "staged":
        if batch.expires_at <= now:
            return {"status": "expired"}
        if run.state == "checking":
            rows = _sent_rows_said(s, batch, run.rows_total)
            return {"status": "checking", "rows": rows, "lines": _checking_lines(s, user, batch, run, rows)}
        pending = _pending(s, user.id, batch)
        if run.state != "ready" or pending is None or pending.expires_at <= now or not run.preview:
            return {"status": "expired", **_again_offered(batch, now)}
        preview = json.loads(run.preview)
        if not review:
            preview["review"] = None  # the review list is drawn on the review page only
        meta = _meta(s, batch)
        if meta.get("waiting"):
            preview["waiting"] = _waiting_view(s, user.id, meta["waiting"], _batch_rows(s, user.id, batch))
        line = _window_line(s, user, preview.get("writes", 0), preview.pop("window", None))
        return {**preview, "status": "staged", "version": batch.proposal, "expires_at": pending.expires_at,
                "promise": PROMISE, **({"window_line": line} if line else {})}
    if batch.status != "published":
        return {}
    return {"progress": _progress_view(s, user, batch, run)}


def _sent_rows_said(s, batch, sent: int) -> int:
    """The rows sent, as the page counts them: the file's rows they were made from once the page sent each row's lines
    (file_rows, the preview's unit), else as sent."""
    meta = _meta(s, batch)
    return _size(meta)(range(1, sent + 1)) if meta.get("row_lines") else sent


def _checking_lines(s, user, batch, run, rows: int) -> list[str]:
    """What the page says of a run being checked (section 9 of P6). rows: the rows sent (_sent_rows_said)."""
    lines = [f"Checking your file: {formatting.show(rows, 'count')} rows. This page updates by itself."]
    if _parts().unfinished(s, user.id):
        lines.append("It is checked once your earlier import is written.")
    if run.attempts:
        lines.append(f"Spotter could not check it yet and tries again by itself until {_at(batch.expires_at, user)}. "
                     "Nothing was saved.")
    return lines


REVIEW_WHY = {"changed": "You changed this day.", "earlier_import": "Your earlier import wrote this day first.",
              "exercise_gone": "Its exercise is no longer there."}
# The progress states the page refreshes on its own, every 3 seconds: something is under way
MOVING = ("queued", "writing", "waiting", "undoing")


def _progress_view(s, user, batch, run) -> dict | None:
    """An accepted run's progress in the page's words (section 9 of P6): {state, lines, stop, refresh, review}, where
    review lists each day left for the person ({number, day, why}) and stop says the page offers Stop and undo. None
    when import_parts has no progress for it."""
    p = _parts().progress(s, user.id, batch.id)
    if p is None:
        return None
    show = formatting.show
    limit = imports.IMPORT_LIMIT
    lines, state = [], p.state
    if state == "queued":
        lines.append("Accepted. It starts once your earlier import is written.")
    elif state in ("writing", "waiting") and not p.entries_total:  # it writes no entry: it only fills
        lines.append("Filling in your entries that are already there. You can leave this page: Spotter carries on.")
    elif state == "writing":
        lines.append(f"Writing: {show(p.entries_written, 'count')} of {show(p.entries_total, 'count')} entries "
                     "written. You can leave this page: Spotter carries on.")
    elif state == "waiting":
        # Still to write: neither written nor on a day left for the person, kept as theirs or skipped (F11)
        part = import_store.Part
        settled = s.scalar(select(func.coalesce(func.sum(part.entries), 0)).where(
            part.user_id == user.id, part.batch_id == batch.id, part.state.in_(("review", "kept", "skipped"))))
        later = max(0, p.entries_total - p.entries_written - settled)
        when = f" from about {_at(p.next_at, user)}" if p.next_at else ""
        lines.append(f"{show(p.entries_written, 'count')} of {show(p.entries_total, 'count')} written. The other "
                     f"{show(later, 'count')} {'is' if later == 1 else 'are'} written by "
                     f"{'itself' if later == 1 else 'themselves'}{when}: Spotter imports up to "
                     f"{imports._n(limit, 'entry', 'entries')} in any {imports.IMPORT_HOURS} hours.")
    elif state == "paused" and p.reason == "stuck":
        lines.append(f"Spotter could not write the rest of this import and stopped trying. "
                     f"{show(p.entries_written, 'count')} {'entry is' if p.entries_written == 1 else 'entries are'} "
                     "written. You can undo it.")
    elif state == "paused":
        lines.append("Spotter stopped writing this import: this account does not allow it now. It carries on once "
                     "it does.")
    elif state == "undoing":
        lines.append(f"Undoing: {show(p.undo_done, 'count')} of {show(p.undo_total, 'count')} entries taken back. "
                     "Nothing more of this import is written.")
        if run.attempts:
            lines.append("Spotter is trying again by itself.")
        elif run.next_attempt_at is not None:  # import_parts._open_part: the account may not write
            lines.append("It waits: this account does not allow it now. It carries on once it does.")
    review = []
    if p.review and state != "undoing":
        today = users.today_for(user)
        held = list(s.scalars(select(import_store.Part).where(
            import_store.Part.user_id == user.id, import_store.Part.batch_id == batch.id,
            import_store.Part.state == "review").order_by(import_store.Part.from_date, import_store.Part.number)))
        for part in held:
            days = (json.loads(part.payload).get("days") or [{}]) if part.payload else [{}]
            kind = KIND_WORDS.get(days[0].get("kind"), "")
            review.append({"number": part.number, "day": formatting.day(part.from_date, today)
                           + (f": {kind}" if kind else ""), "why": REVIEW_WHY.get(part.reason, "")})
        n = len(review)
        ends = min((part.settles_at for part in held if part.settles_at is not None), default=None)
        settles = f" on {_on(ends, user)}" if ends is not None else ""
        if n:
            lines.append(f"{show(n, 'count')} {'day was' if n == 1 else 'days were'} not written: "
                         f"{'it' if n == 1 else 'they'} changed after the preview. "
                         f"{'It keeps' if n == 1 else 'Each keeps'} your entries; Spotter settles it that way by "
                         f"itself{settles}.")
    return {"state": state, "reason": p.reason, "lines": lines, "review": review,
            "stop": state in ("queued", "writing", "waiting", "paused", "done"),
            "refresh": state in MOVING or (state == "paused" and p.reason == "account"),
            "done": state in ("done", "stopped") and not review}


def _moved(pending, bound: dict) -> bool:
    """Whether the rows, decided now (imports._run, which fills bound), decide otherwise than the evidence the batch's
    proposal is bound to."""
    return pending.evidence != common.fingerprint("baseline", {"rows": bound["evidence"]})


def _drifted(s, user, batch) -> bool:
    """A staged batch whose page was drawn after Spotter changed under its preview (view's version for it, or any
    page drawn before), bound afresh (_pend) when its rows now decide otherwise than its proposal: True when it was.
    A yes or a choice sent from such a page is refused, and the page drawn next carries the new preview's version.
    A batch with a run (P6) never: its preview is the plan's, and a change under it is the runner's to find."""
    pending = _pending(s, user.id, batch)
    if pending is None or _run_of(s, user.id, batch) is not None:
        return False
    meta, choices, rows = _meta(s, batch), _choices(s, user.id, batch.id), _rows(s, user.id, batch.id)
    bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
    imports._run(s, user, rows, True, meta["units"], bound=bound)
    if not _moved(pending, bound):
        return False
    return "error" not in _pend(s, user, batch, rows, meta, choices)


# What a batch's counts count (counts_said), as import_batches.csv says it in counted_in
IN_FILE, NOT_EXACT, AS_SENT = "rows of the file", "rows of the file, not exact", "rows as sent"


def counts_said(batch) -> tuple[dict, str]:
    """(the batch's counts, what they count), the one reading of them for the page and the export: in the file's rows
    where its preview counted them so (keep_file_counts), exact or not (missing reads as not: a batch bound before it
    was kept), else the rows as sent (a chat's import, rows pasted with scripts off, a batch from before file counts
    were kept). left_out is always the file's rows, as the page counted them before sending. by_row, only when there
    are any: of the held rows, those left out for another row of the file (BY_ROW)."""
    page = json.loads(batch.page) if batch.page else {}
    file, mine = page.get("file_counts"), {BY_ROW: page[BY_ROW]} if page.get(BY_ROW) else {}
    if isinstance(file, dict):
        return {**file, "left_out": batch.excluded, **mine}, IN_FILE if page.get(EXACT) is True else NOT_EXACT
    return {"ready": batch.ready, "duplicate": batch.duplicate, "changed": batch.changed, "held": batch.ambiguous,
            "left_out": batch.excluded, "invalid": batch.invalid, **mine}, AS_SENT


def _preview(s, user, batch, out: dict, bound: dict, meta: dict, review: bool, sent: list) -> dict:
    """The preview's dict. version: the batch's proposal; expires_at: its token's end (P6: never the batch's, which is
    now its rows' end), None with no token (a plan being built: bind sets both)."""
    today = users.today_for(user)
    pending = _pending(s, user.id, batch)
    ends = pending.expires_at if pending is not None else None
    decided, failed, fills = bound["decided"], bound["failed"], bound.get("fills", ())
    by = {"ready": [], "duplicate": [], "changed": [], "held": []}
    for r in sorted(decided, key=lambda r: r["n"]):
        by[{"written": "ready", "already_there": "duplicate", "changed": "changed", "day_taken": "held"}[r["outcome"]]
           ].append(r)
    # Once the page sent each row's file lines (G3), every count of rows the preview shows is of the file's rows
    # (file_rows): the groups, the summary and the choices alike, so no two counts of the same rows differ in unit.
    # Without them, each count is of the rows as sent.
    at, made = meta.get("row_lines"), dict(meta.get("line_sets") or ())
    size = _size(meta) if at else len
    groups = []
    for key, name in NAMES:
        if key == "left_out":
            rows, examples = batch.excluded, _left_examples(meta["left_out"], meta.get("left_lines") or [], today)
        elif key == "invalid":
            rows = size([imports.in_part(f, out=True) for f in failed])
            # A refusal says the file's line (G3). bound's refusals are the answer's (out["failed"]), in its order,
            # each with its place kept (imports.AT_KEY)
            examples = [f["message"] if at is None else _at_line(f, _runs_of(at, f), sent, made.get(f["row"]))
                        for f in failed[:EXAMPLES]]
        else:
            rows, examples = size([imports.in_part(r) for r in by[key]]), [_line(r, today) for r in by[key][:EXAMPLES]]
        why = WHY[key]
        if key == "held" and (beaten := [r["n"] for r in by["held"] if imports.by_row(r)]):
            why = BEATEN if len(beaten) == len(by["held"]) else (
                f"{WHY['held']} {_count_rows(size(beaten))} left out for another row of this file: {ONE_VALUE}")
        if key == "ready" and (held := sum(imports._written_count(r) for r in by[key])) != rows:
            why += " " + _entries_line(rows, held, bool(at))
        groups.append({"key": key, "name": name, "rows": rows, "why": why, "examples": examples})
    days = {r["date"] for r in decided}
    clash = sorted({(r["date"], r["kind"]) for r in decided
                    if (r["outcome"] == "day_taken" and not imports.by_row(r)) or r.get("chosen")})
    clash_days = {on for on, _ in clash}
    chosen = {key: size([imports.in_part(r) for r in decided if r.get("chosen") == key]) for key in ("file", "both")}
    review_out = _review(s, user, decided, bound["choices"], today) if review else None
    weights = out.get("weight_review")
    summary = out["summary"] if not at else imports.summary_of(
        True, len(sent), decided, failed, today, size, fills)
    return {
        "version": batch.proposal, "expires_at": ends, "summary": summary, "groups": groups,
        "units": _units_line(_units_used(sent, meta["units"])), "from": out["from"], "to": out["to"],
        "writes": sum(imports._written_count(r) for r in decided if r["outcome"] == "written"),
        **({"fills": len(fills)} if fills else {}),  # entries already there that the yes gives something, said in summary
        "clash_days": len(clash_days), "file_days": len(days), "many": 3 * len(clash_days) > len(days),
        "chosen": chosen, "weigh_ins": _weigh_ins(s, user, weights, decided, today),
        "lifts": _lifts(s, user, decided, today),
        "unknown": [name_rows(key, group, sent, meta) for key, group in bound["missed"].items()] if at
        else out["unknown_names"],
        **({"not_exact": True} if at and not _exact(meta, decided, failed) else {}),  # said only when it is so
        "quota": {"imported": out["imported_last_24h"], "limit": out["import_limit"],
                  "within": out["within_import_limit"]},
        "review": review_out, "own": meta.get("said", []), "notes_cut": _cut_line(meta.get("notes_cut")),
        "keeps": _keeps(batch), "names_cut": _names_cut_line(meta.get("names_cut")),
        **({"read_as": meta["read_as"]} if meta.get("read_as") else {}),  # how the page read the file, where it said
    }


def _count_rows(n: int) -> str:
    return "1 row is" if n == 1 else f"{formatting.show(n, 'count')} rows are"


def _entries_line(rows: int, held: int, in_file: bool) -> str:
    """The ready group's line when its rows and the entries a yes writes differ: the yes counts entries and the undo
    takes back entries. in_file: rows are the file's (file_rows), where a session's sets, a row each, make one entry."""
    n = formatting.show(held, "count")
    if not in_file:
        these = "This row holds" if rows == 1 else f"These {formatting.show(rows, 'count')} rows hold"
        return f"{these} {n} entries: a row of food holds one entry for each food."
    these = "This row of the file makes" if rows == 1 else f"These {formatting.show(rows, 'count')} rows of the file make"
    return (f"{these} {n} {'entry' if held == 1 else 'entries'}: each session, weigh-in, measurement, cardio entry "
            "and food is one entry, however many rows of the file it was made from.")


def _left_examples(left_out: list[dict], left_lines: list[dict], today) -> list[str]:
    """The left-out group's lines: each reason with its count, and, where the page sent them (G2), its rows' file
    lines and days on a line of their own beneath it."""
    where = {x["reason"]: x for x in left_lines}
    out = []
    for x in left_out:
        out.append(f"{x['reason']}: {formatting.show(x['rows'], 'count')}")
        said = where.get(x["reason"])
        if said is not None:
            line = _left_where(said["lines"], said["dates"], x["rows"], today)
            if line:
                out.append(line)
    return out


def _left_where(lines: list[int], dates: list[str], rows: int, today) -> str:
    """'Lines 14, 15 and 22, and 6 more. Their days: Tue 1 Dec and Wed 2 Dec.': the lines the page named, how many
    rows of the reason it did not name, and the days it read; '' when it named neither."""
    words = []
    if lines:
        more = rows - len(lines)
        words.append(f"{'Line' if len(lines) == 1 else 'Lines'} "
                     f"{lifts_service._joined([str(n) for n in lines])}"
                     + (f", and {formatting.show(more, 'count')} more." if more > 0 else "."))
    days = list(dict.fromkeys(dates))
    if days:
        words.append(f"{'Its day' if len(days) == 1 and rows == 1 else 'Their days'}: "
                     f"{lifts_service._joined([formatting.day(rules.to_date(d), today) for d in days])}.")
    return " ".join(words)


def _runs_of(row_lines: list, failed: dict) -> list:
    """The runs of file lines the page sent for a refused row, [] when it sent none for it."""
    n = failed.get("row")
    return row_lines[n - 1] if isinstance(n, int) and 0 < n <= len(row_lines) else []


def _lines_in(runs: list) -> int:
    """The file rows a sent row was made from: its runs' lines, or 1 when the page sent none for it."""
    return sum(last - first + 1 for first, last in runs) or 1


def _sets_in(row: dict) -> int:
    """The sets a sent session writes, each item's times counted, as its own check reads them (imports._counted)."""
    return sum(imports._counted(item) for item in row["sets"])


def set_lines(row: dict, runs: list, made: list | None = None) -> list[int] | None:
    """Which line made each set of a sent session, times counted, in order: for each set, its line's place among the
    row's lines (0 the first). By made, the sets each line made as the page sent them (line_sets), else one set a line
    when the two numbers agree. None when nothing says it: never a guess."""
    if not runs or not isinstance(row, dict) or not isinstance(row.get("sets"), list):
        return None
    total = _sets_in(row)
    if made is None:
        return list(range(total)) if total == _lines_in(runs) else None
    return [at for at, count in enumerate(made) for _ in range(count)] if sum(made) == total else None


def _line_at(runs: list, place: int) -> int | None:
    """The number of the row's line at a place (0 the first), or None past the runs the page kept."""
    return _nth_line(runs, place + 1) if place < _lines_in(runs) else None


def _lines_counted(spans: list[tuple], alone: int) -> int:
    """How many lines (file, first, last) spans hold, each (file, line) once, with alone lines more."""
    total, file, end = 0, None, 0
    for at, first, last in sorted(spans):
        if at != file:
            file, end = at, 0
        if last > end:
            total += last - max(first, end + 1) + 1
            end = last
    return total + alone


def file_rows(row_lines: list, ns, files: list | None = None, line_sets: list | None = None) -> int:
    """How many of the file's rows the sent rows numbered ns (imports.in_part) were made from (row_lines, as the page
    sent them): each line of each file (files, row_files: two files share line numbers) once, however many of the rows share it (one
    line can make a weigh-in and a measurement); the lines past the RUNS_A_ROW runs a row keeps, which line_sets
    counts; and a row the page sent no lines for as one. The one count of rows the page shows once the page sent each
    row's lines (G3): the preview's groups and summary (imports.summary_of) and the published page's counts
    (file_counts). Of a session with some sets refused, only the lines that made the sets counted (_lines_of_sets)."""
    spans, alone, made = [], 0, dict(line_sets or ())
    for n in set(ns):
        n, *part = n if isinstance(n, tuple) else (n,)
        runs = row_lines[n - 1] if isinstance(n, int) and 0 < n <= len(row_lines) else []
        if not runs:
            alone += 1
            continue
        file = files[n - 1] if files else 0
        lines = _lines_of_sets(runs, made.get(n), *part) if part else None
        if lines is not None:
            spans += [(file, line, line) for line in lines if line is not None]
            alone += lines.count(None)
            continue
        spans += [(file, first, last) for first, last in runs]
        alone += max(0, len(made.get(n, ())) - _lines_in(runs))
    return _lines_counted(spans, alone)


def _lines_of_sets(runs: list, made: list | None, places: tuple, total: int) -> list | None:
    """The lines that made some of a session's sets, once each, None for one past the runs the page kept: places, the
    sets' among the total it was sent with. None when nothing says which line made each (set_lines' rule): then all
    the session's lines count, and the counts are not exact (_exact)."""
    if made is None:
        at = list(range(total)) if total == _lines_in(runs) else None
    else:
        at = [k for k, count in enumerate(made) for _ in range(count)] if sum(made) == total else None
    return None if at is None else [_line_at(runs, place) for place in sorted({at[k] for k in places})]


def _size(meta: dict):
    """file_rows of a send's own lines (meta, the page's details), as size(ns)."""
    return lambda ns: file_rows(meta["row_lines"], ns, meta.get("row_files"), meta.get("line_sets"))


def name_rows(key: tuple, group: dict, sent: list, meta: dict) -> dict:
    """A name Spotter does not know, as the preview shows it: its group (imports._check_rows) with rows the file's rows
    whose sets name it (set_lines), or its cardio rows. Where the page did not say which line made each set, every
    line of the rows that hold it, marked whole: the page then says the entries, never that so many rows name it. key:
    (imports' key of the name, its list)."""
    files, made = meta.get("row_files"), dict(meta.get("line_sets") or ())
    spans, alone, whole = [], 0, []
    for n in group[imports.SENT_KEY]:
        row, runs = sent[n - 1], meta["row_lines"][n - 1]
        places = set_lines(row, runs, made.get(n)) if key[1] == "lift" else None
        if places is None:
            whole.append(n)
            continue
        named = [imports._name_key(imports._sent_name(item.get("exercise"))) == key[0] if isinstance(item, dict)
                 else False for item in row["sets"] for _ in range(imports._counted(item))]
        lines = [_line_at(runs, place) for place in {at for at, mine in zip(places, named) if mine}]
        spans += [(files[n - 1] if files else 0, line, line) for line in lines if line is not None]
        alone += lines.count(None)
    for n in whole:
        spans += [(files[n - 1] if files else 0, first, last) for first, last in meta["row_lines"][n - 1]]
        alone += max(0, len(made.get(n, ())) - _lines_in(meta["row_lines"][n - 1])) if meta["row_lines"][n - 1] else 1
    return {**{k: v for k, v in group.items() if k != imports.SENT_KEY}, "rows": _lines_counted(spans, alone),
            **({"whole": True} if whole and key[1] == "lift" else {})}


# The counts the page keeps in the file's rows (file_counts), by the batch's own count of the same rows (_counts)
FILE_COUNTED = {"ready": "written", "duplicate": "already_there", "changed": "changed", "held": "day_taken"}


def file_counts(row_lines: list, decided: list[dict], failed: list[dict], files: list | None = None,
                line_sets: list | None = None) -> dict:
    """The preview's counts in the file's rows (file_rows): {ready, duplicate, changed, held, invalid}. Kept on the batch's
    page details at each binding (meta["file_counts"]), so the published page says the counts its preview said."""
    out = {key: file_rows(row_lines, [imports.in_part(r) for r in decided if r["outcome"] == outcome], files, line_sets)
           for key, outcome in FILE_COUNTED.items()}
    out["invalid"] = file_rows(row_lines, [imports.in_part(f, out=True) for f in failed], files, line_sets)
    return out


def _at_line(failed: dict, runs: list, sent: list, made: list | None = None) -> str:
    """A refusal's message with its sent row said as the file's lines (G3): 'Line 11: ' where its set or entry is
    the one line the page made it from (set_lines, by made, the sets each line made; a day's food is one entry a
    line, in order), else the row's lines, 'Lines 10 to 12, set 2: ', the set kept; the message as it is when the page
    sent no line for the row. The row's place and the words after it are read from the refusal's own record of them
    (imports.AT_KEY), never parsed back out of its sentence."""
    at = failed.get(imports.AT_KEY)
    if at is None or not runs:
        return failed["message"]
    rest, item = at["rest"], at["item"]
    what, k = (item[0], item[1]) if item else (None, None)
    if what is not None:
        row = sent[failed["row"] - 1] if 0 < failed["row"] <= len(sent) else None
        line = _item_line(row, what, int(k), runs, made)
        if line is not None:
            return f"Line {line}: {rest}"
    head = _runs_words(runs)
    return f"{head}, {what} {k}: {rest}" if what is not None and head.startswith("Lines") else f"{head}: {rest}"


def _item_line(row, what: str, k: int, runs: list, made: list | None) -> int | None:
    """The one line of the file the k-th set item or food of a sent row was made from, or None when it was made from
    several, or nothing says which."""
    items = row.get("sets" if what == "set" else "entries") if isinstance(row, dict) else None
    if not isinstance(items, list) or not 0 < k <= len(items):
        return None
    if what != "set":
        return _line_at(runs, k - 1) if len(items) == _lines_in(runs) else None
    places = set_lines(row, runs, made)
    if places is None:
        return None
    before = sum(imports._counted(item) for item in items[:k - 1])
    mine = set(places[before:before + imports._counted(items[k - 1])])
    return _line_at(runs, mine.pop()) if len(mine) == 1 else None


def _nth_line(runs: list, k: int) -> int:
    """The k-th line (1-based) of runs, read in order."""
    for first, last in runs:
        if k <= last - first + 1:
            return first + k - 1
        k -= last - first + 1
    return runs[-1][1]


def _runs_words(runs: list) -> str:
    """'Line 14', 'Lines 10 and 11', 'Lines 10 to 12', 'Lines 3, 7 and 10 to 12': a file's line numbers as an
    editor shows them, with no comma."""
    said = []
    for a, b in runs:
        said += [str(a)] if a == b else [str(a), str(b)] if b == a + 1 else [f"{a} to {b}"]
    return f"{'Line' if _lines_in(runs) == 1 else 'Lines'} {lifts_service._joined(said)}"


def _names_cut_line(n) -> str | None:
    """The preview's line for names a saved mapping could not hold, or None when it kept them all."""
    if not n:
        return None
    return (f"{formatting.show(n, 'count')} of the file's exercise names {'was' if n == 1 else 'were'} not saved "
            f"with this mapping: a mapping keeps at most {formatting.show(NAMES_SAVED, 'count')}. The next file with "
            f"these columns asks for {'it' if n == 1 else 'them'} again.")


def _keeps(batch) -> int:
    """The own exercises and own names this preview made or showed again, kept for good by its yes and taken back by
    its cancel or end: what a yes says it keeps when the batch writes no entry (an archive of own exercises only)."""
    made = json.loads(batch.made) if batch.made else {}
    return sum(len(made.get(name, [])) for name in ("exercises", "shown", "aliases"))


def _cut_line(cut: dict | None) -> str | None:
    """The preview's line for notes the page cut to an entry's 2,000 characters, or None when it cut none: the page
    cuts only a note it made itself, of the columns kept as notes or of a day's notes joined."""
    if not cut or not cut.get("entries"):
        return None
    entries, characters = cut["entries"], cut["characters"]
    return (f"{formatting.show(entries, 'count')} {'entry' if entries == 1 else 'entries'} ran past 2,000 characters "
            f"of notes with the columns kept as notes or a day's notes joined: {formatting.show(characters, 'count')} "
            f"{'character was' if characters == 1 else 'characters were'} cut from the end.")


def _own_units(value, kind=None) -> dict:
    """A row's or a set's own units (imports.row_units), or {} when it names none or names one Spotter refuses."""
    units, err = imports.row_units(value, kind)
    return {} if err else units


def _units_used(rows: list, units: dict) -> dict:
    """{field: [unit, ...]}: each unit the rows' numbers are read in, the send's or a row's or a set's own, in the
    order first met (the page sends each file's numbers as written, in the unit chosen for that file)."""
    out: dict[str, list] = {}

    def note(field, unit):
        if unit and unit not in out.setdefault(field, []):
            out[field].append(unit)
    for r in rows:
        if not isinstance(r, dict):
            continue
        mine = {**units, **_own_units(r.get("units"), r.get("kind"))}
        if r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            for x in r["sets"]:
                if isinstance(x, dict):
                    named = {**mine, **_own_units(x.get("units"))}
                    for field, value in (("weight_unit", "weight"), ("distance_unit", "distance")):
                        if not imports._blank(x.get(value)):
                            note(field, named.get(field))
            continue
        if r.get("kind") == "cardio_entry" and imports.SPEED_UNIT in mine:  # its two numbers, each in its own unit
            for value, unit in (("distance", "distance_unit"), ("speed", imports.SPEED_UNIT)):
                if not imports._blank(r.get(value)):
                    note("distance_unit", mine.get(unit))
            continue
        for field in imports._held_quantity(r):
            note(field, mine.get(field))
    return {field: out[field] for field in UNIT_FIELDS if out.get(field)}


def _units_line(units: dict) -> str:
    if not units:
        return "No row holds a weight, distance or body size."
    said = {"st": "stones", "st_lb": "stones and pounds"}  # stone (imports.STONE_UNITS): its words, not its key
    # stones and pounds holds stones: a file of both says it once
    named = [f"{UNIT_WORDS[k.removesuffix('_unit')]} in "
             + " and ".join(dict.fromkeys(said["st_lb" if u == "st" and "st_lb" in v else u] if u in said else u
                                          for u in v)) for k, v in units.items()]
    return (f"Read as you chose: {', '.join(named)}. Spotter keeps kg, km and cm, and converts each number once.")


def _line(r: dict, today) -> str:
    """One checked row in words, with its day."""
    on, kind = formatting.day(r["date"], today), r["kind"]
    if kind == "bodyweight":
        return f"{on}: weigh-in {formatting.show(r['kg'], 'weigh_in')}"
    if kind == "measurement":
        words = rules.KIND_WORDS[r["measurement_kind"]].lower()
        value = formatting.show(r["value"], "cm") if r["unit"] == "cm" else f"{rules.as_sent(r['value'])} {r['unit']}"
        return f"{on}: {words} {value}"
    if kind == "lift_session":
        heaviest = metrics.max_weight([(x["weight_kg"], x["reps"]) for x in r["sets"]])
        whole = lifting.whole(r["sets"], lambda x: x["exercise"], lambda x: x.get("details") or {})
        return (f"{on}: lift session, {imports._n(len(whole), 'set', 'sets')}, " + (
            f"heaviest {formatting.show(heaviest, 'weight_kg')}" if heaviest is not None else "no weighted set"))
    if kind == "food_entry":
        kcal = sum(e["kcal"] for e in r["entries"])
        return f"{on}: {imports._n(len(r['entries']), 'food entry', 'food entries')}, {formatting.show(kcal, 'kcal')}"
    values = r["values"]
    km = "" if values["distance_km"] is None else f", {formatting.show(values['distance_km'], 'km')}"
    return f"{on}: {r['exercise'].name}, {formatting.show(values['minutes'], 'session_time')} long{km}"


def _weigh_ins(s, user, review, decided: list[dict], today) -> dict | None:
    """The file's weigh-ins beside the person's own: their range, the person's latest, and those P1's review asks a
    look at (more than 3% from their 7-day average, or more than 2 years old)."""
    kgs = [r["kg"] for r in decided if r["kind"] == "bodyweight" and r["outcome"] == "written"]
    if not kgs and not review:
        return None
    readings = body.weigh_ins(s, user.id, today)
    latest = readings[-1] if readings else None
    unusual = [f"{formatting.day(u['date'], today)}: {formatting.show(u['kg'], 'weigh_in')}, against "
               f"{formatting.show(u['average_kg'], 'weigh_in')} on average over the 7 days before"
               for u in (review or {}).get("unusual", [])]
    older = (review or {}).get("older")
    return {"lowest": formatting.show(min(kgs), "weigh_in") if kgs else None,
            "highest": formatting.show(max(kgs), "weigh_in") if kgs else None,
            "latest": f"{formatting.show(latest.kg, 'weigh_in')} on {formatting.day(latest.date, today)}"
            if latest else None,
            "unusual": unusual,
            "older": (f"{formatting.show(older['rows'], 'count')} weigh-ins are more than 2 years old, from "
                      f"{formatting.days(date.fromisoformat(older['from']), date.fromisoformat(older['to']), today)}."
                      if older else None)}


def _lifts(s, user, decided: list[dict], today) -> list[dict]:
    """Each lift of the file's sessions to write: its heaviest set beside the person's heaviest of that lift in the last
    LIFT_DAYS, flagged when it is more than LIFT_HIGH times it or less than LIFT_LOW times it. A heaviest set is a
    weight lifted, as Spotter's bests read it (metrics.max_weight): above 0 kg, for at least 1 rep. A bodyweight set
    (0 kg, Spotter's own way to hold one), a help weight or a set with no reps is no weight lifted, on either side."""
    by_lift: dict[int, list] = {}
    for r in decided:
        if r["kind"] == "lift_session" and r["outcome"] == "written":
            for ex, _, kg, reps, *_ in r["keyed"]:
                by_lift.setdefault(ex, []).append((kg, reps))
    heaviest = {ex: kg for ex, kg in ((ex, metrics.max_weight(sets)) for ex, sets in by_lift.items()) if kg is not None}
    if not heaviest:
        return []
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    own = dict(s.execute(select(Set.exercise_id, func.max(Set.weight_kg)).join(Session, Set.session_id == Session.id)
                         .where(Session.user_id == user.id, Session.deleted_at.is_(None),
                                Session.date >= today - timedelta(days=LIFT_DAYS), Set.exercise_id.in_(heaviest),
                                Set.weight_kg > 0, Set.reps >= 1)
                         .group_by(Set.exercise_id)).all())
    names = {e.id: e.name for e in common.exercises(s, "lift", user.id)}  # an own lift by its name too
    out = []
    for ex, kg in sorted(heaviest.items(), key=lambda item: names.get(item[0], "")):
        mine = own.get(ex)
        flag = bool(mine) and (kg > LIFT_HIGH * mine or kg < LIFT_LOW * mine)
        out.append({"name": names.get(ex, "?"), "file": formatting.show(kg, "weight_kg"),
                    "spotter": formatting.show(mine, "weight_kg") if mine is not None else None, "flag": flag})
    return out


def _review(s, user, decided: list[dict], choices: list[dict], today) -> dict:
    """Each held day side by side: Spotter's entries of that day and kind, all the file's rows of it, which are what the
    day will hold if the person takes the file's, with the one number they come to, and the choice in force."""
    groups: dict[tuple, list] = {}
    ordered = sorted(decided, key=lambda r: (r["date"], r["kind"], r["n"]))
    # A day only another row of the file holds has no choice to make, and is not one Spotter holds
    days_held = {(r["date"], r["kind"], imports.part_of(r)) for r in ordered
                 if (r["outcome"] == "day_taken" and not imports.by_row(r)) or r.get("chosen")}
    for r in ordered:
        key = (r["date"], r["kind"], imports.part_of(r))
        if key in days_held:
            groups.setdefault(key, []).append(r)
    days = []
    for (on, kind, part), rows in list(groups.items())[:REVIEW_DAYS]:
        mine = [_entry_line(row, today) for row in imports.live_on(s, user.id, kind, on, part)]
        days.append({"date": on.isoformat(), "day": formatting.day(on, today), "kind": kind,
                     "kind_words": KIND_WORDS[kind], "spotter": mine,
                     "file": [_line(r, today) for r in rows] + _number_line(rows),
                     "part": part, "choice": imports.chosen(choices, kind, on, part),
                     "both": kind in imports.BOTH_KINDS})
    return {"days": days, "more": max(0, len(groups) - REVIEW_DAYS)}


def _number_line(rows: list[dict]) -> list[str]:
    """The number a held day of measurements will have by the file's rows of it, when there are several: one line, else
    none. Steps and water are added together; of any other kind a day keeps one, the first in the file."""
    if len(rows) < 2 or rows[0]["kind"] != "measurement":
        return []
    kind = rows[0]["measurement_kind"]
    if imports.adding(rows[0]):
        return [f"Added together: {measurements.shown(kind, imports.day_sum(rows))}"]
    return [f"The first is taken: {measurements.shown(kind, rows[0]['value'])}"]


def _entry_line(row, today) -> str:
    words = entries.entry_words(row, today)
    if words:
        return words
    on = formatting.day(row.date, today)  # every line carries its day, as entry_words' lines do
    if isinstance(row, fitness_store.FoodLog):
        return f"{row.meal.capitalize()} on {on}: {row.description}, {formatting.show(row.kcal, 'kcal')}."
    kind = getattr(row, "kind", "")
    value = measurements.shown(kind, row.value) if kind in rules.MEASUREMENTS else f"{row.value} {row.unit}"
    return f"{measurements.kind_word(kind) if kind else 'Entry'} {value} on {on}."


# ---------------------------------------------------------------- the person's choices, the yes and cancel

def choose(user_id: int, batch_id, version, scope, on, kind, choice, part=None) -> dict:
    return _as_web(user_id, lambda: _choose(user_id, batch_id, version, scope, on, kind, choice, part))


def _parsed(scope, on, kind, choice, part) -> dict:
    """A choice as the form sent it, read: {kind, part, from, to, choice}, or the refusal."""
    if choice not in import_store.CHOICES or scope not in ("day", "all"):
        return _fail("invalid_choice", "Choose to keep Spotter's entries, take the file's, or keep both.")
    if scope == "day":
        day = rules.to_date(on) if isinstance(on, str) and rules.ISO_DAY.fullmatch(on) else None
        if day is None or kind not in imports.ORDER:
            return _fail("invalid_choice", "That day could not be read. Open the review again.")
        if choice == "both" and kind not in imports.BOTH_KINDS:
            return _fail("invalid_choice", "Food and measurements are totals: Spotter never adds two sources' totals "
                                           "for a day. Keep Spotter's or take the file's.")
        start, end = day, day
        if part not in (None, ""):  # one activity of the day, or one measurement's kind: never the day's others
            part = _part(kind, part)
            if part is None:
                return _fail("invalid_choice", "That day could not be read. Open the review again.")
        else:
            part = None
    else:
        part = None
        kind, start, end = None, imports.EARLIEST, date.max
    return {"kind": kind, "part": part, "from": start, "to": end, "choice": choice}


def _part(kind, part):
    """A held day's part as the form sends it: a cardio entry's activity (its exercise id), a measurement's kind
    (waist, hips), else None."""
    if kind == "cardio_entry":
        return common.entry_id(part)
    if kind == "measurement":
        return part if isinstance(part, str) and part in rules.MEASUREMENTS else None
    return None


def chosen_already(user_id, batch_id, version, scope, on, kind, choice, part=None) -> bool:
    """A read: whether this form is a second send of the batch's last choice (a double click), sent from the page
    drawn before it. Then nothing is done again, and the page says so."""
    sent = _parsed(scope, on, kind, choice, part)
    if "error" in sent or not isinstance(version, str):
        return False
    with db.new_session() as s:
        batch = _batch(s, user_id, batch_id)
        if batch is None or batch.status != "staged" or version == batch.proposal:
            return False
        made = _choices(s, user_id, batch.id)
        return bool(made) and made[-1] == sent


def undone_already(user_id, batch_id) -> bool:
    """A read: whether this batch of the person's is undone already (a second click of its undo)."""
    with db.new_session() as s:
        batch = _batch(s, user_id, batch_id)
        return batch is not None and batch.status == "undone"


def _choose(user_id, batch_id, version, scope, on, kind, choice, part=None) -> dict:
    sent = _parsed(scope, on, kind, choice, part)
    if "error" in sent:
        return sent
    kind, part, start, end, choice = sent["kind"], sent["part"], sent["from"], sent["to"], sent["choice"]
    with db.session_scope() as s:
        user = lock_user(s, user_id)  # the account first, then the batch: the yes's order, so neither waits in a circle
        if user is None:
            return no_account()
        if not weight._allowed(s, user, "web"):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        batch = _batch(s, user.id, batch_id, lock=True)
        if batch is None:
            return _fail("not_found", "That import is not there. Start again from the file.")
        pending = _pending(s, user.id, batch) if batch.status == "staged" else None
        now = db.utcnow()
        # A token that ended answers as before, and the batch is left for Preview again while its rows live (P6)
        if pending is None or pending.expires_at <= now or batch.expires_at <= now:
            return _fail("expired", "This preview has ended. Pick the file again.")
        meta = _meta(s, batch)
        if meta.get("waiting"):
            return {**_fail("own_waiting", OWN_WAITING), "batch": batch.id}
        if version != batch.proposal:
            _drifted(s, user, batch)  # bound afresh when Spotter changed under it: the next page carries its version
            return {**_fail("preview_changed", "This preview changed since that page was drawn. Read it again."),
                    "batch": batch.id}
        made = s.scalar(select(func.count()).select_from(import_store.Choice).where(
            import_store.Choice.user_id == user.id, import_store.Choice.batch_id == batch.id))
        if made >= CHOICES_MAX:
            return _fail("too_many_choices", f"An import takes at most {CHOICES_MAX} choices. Choose for the whole "
                                             "range instead.")
        cardio_part = part if kind == "cardio_entry" else None
        s.add(import_store.Choice(user_id=user.id, batch_id=batch.id, kind=kind, part=cardio_part,
                                  measure=part if kind == "measurement" else None, from_date=start, to_date=end,
                                  choice=choice, created_at=db.utcnow()))
        s.flush()
        run = _run_of(s, user.id, batch, lock=True)
        if run is not None:  # a plan's preview (P6): the choice recorded, the runner plans it afresh
            _recheck(s, user.id, batch, run)
            return {"batch": batch.id}
        out = _pend(s, user, batch, _rows(s, user.id, batch.id), meta, _choices(s, user.id, batch.id))
        return out if "error" in out else {"batch": batch.id}


def confirm(user_id: int, batch_id, version) -> dict:
    return _as_web(user_id, lambda: _confirm(user_id, batch_id, version))


def _confirm(user_id: int, batch_id, version) -> dict:
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, "web"):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        batch = _batch(s, user.id, batch_id, lock=True)
        if batch is None:
            return _fail("not_found", "That import is not there. Start again from the file.")
        if batch.status in ("published", "undone"):
            return {"batch": batch.id, "published": True}  # a second yes, or a reload: the one batch
        if batch.status != "staged" or batch.expires_at <= db.utcnow():
            if batch.status == "staged":  # ended unpublished: what its preview made is taken back now
                _clear(s, user.id, batch, "expired")
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        meta = _meta(s, batch)
        if meta.get("waiting"):
            return {**_fail("own_waiting", OWN_WAITING), "batch": batch.id}  # nothing is written while it waits
        run = _run_of(s, user.id, batch, lock=True)
        if version != batch.proposal:
            if run is None and _drifted(s, user, batch):  # the page was drawn after Spotter changed under its preview
                return {"batch": batch.id, "changed": True}
            return {**_fail("preview_changed", "This preview changed since that page was drawn. Nothing was saved. "
                                               "Read it again, then say yes."), "batch": batch.id}
        pending = _pending(s, user.id, batch)
        item = weight.take(s, user, pending.token, "web") if pending is not None else None
        if item is None:  # the token ended: its rows live on (ROWS_LIFE), and the page offers Preview again (P6)
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        if run is not None:
            return _accepted(s, user, batch, run, json.loads(item.payload))
        rows, choices = _rows(s, user.id, batch.id), _choices(s, user.id, batch.id)
        if imports._digest(rows, meta["units"], meta["source"]) != batch.source_digest:
            _clear(s, user.id, batch, "expired")
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        bound = {"namespace": meta["source"], "batch": batch, "choices": choices, "by": "web", "page": True}
        out = imports._run(s, user, rows, False, meta["units"], approved=item.evidence, bound=bound)
        if "error" in out:  # proposal_expired: something it rested on changed. Decided again, nothing written
            again = _pend(s, user, batch, rows, meta, choices)
            return again if "error" in again else {"batch": batch.id, "changed": True}
        if "defer" in out:  # past the 24-hour window or behind an unfinished run (P6): accepted, written in parts
            return _deferred(s, user, batch, rows, meta, choices, out["defer"])
        published(s, user.id, batch, rows)  # its hidden marks kept, and what it rests on no other preview's to take
        _clear(s, user.id, batch, None)
        return {"batch": batch.id, "published": True}


CHANGED_SAID = "This preview changed since that page was drawn. Nothing was saved. Read it again, then say yes."


def _accepted(s, user, batch, run, payload: dict) -> dict:
    """A plan's yes (P6, 6.3), its token just taken: the plan version the token names accepted (import_parts.accept),
    in this transaction, or nothing. A run that is not ready, or a token for another version, is refused as a changed
    preview; an exercise the plan names that changed since sends the run back to checking ({batch, changed})."""
    if run.state != "ready" or payload.get("plan") != run.plan_version:
        return {**_fail("preview_changed", CHANGED_SAID), "batch": batch.id}
    receipt = _parts().accept(s, user, batch, run.plan_version, "web")
    return _receipt_answer(batch, receipt)


def _receipt_answer(batch, receipt) -> dict:
    if receipt.accepted:
        return {"batch": batch.id, "accepted": True}
    if receipt.state == "checking":  # something the plan rested on changed: a new plan, a new preview
        return {"batch": batch.id, "changed": True}
    return {**_fail(receipt.error or "preview_changed", CHANGED_SAID), "batch": batch.id}


def _deferred(s, user, batch, rows: list, meta: dict, choices: list, decision) -> dict:
    """A small yes that would pass the 24-hour window, or wait behind an unfinished run (P6, 6.3): the plan built from
    the decision just checked (import_parts.prepare), bound with no token (the yes took its own), and accepted, all
    in this transaction. Nothing is written here: the runner writes it. The batch has no run yet: bind makes it, the
    one owner of that insert on this path (a plan path's run is made at its send)."""
    parts = _parts()
    try:
        plan = parts.prepare(s, user, batch, rows, meta, choices, decision=decision)
    except parts.Refused as refused:  # the send's own check applies the same day rule, so not expected here
        _clear(s, user.id, batch, "expired")
        return {**_fail("day_too_large", refused.words), "batch": batch.id}
    parts.bind(s, user, batch, plan, "web", token=False)
    receipt = parts.accept(s, user, batch, plan.version, "web")
    return _receipt_answer(batch, receipt)


def cancel(user_id: int, batch_id) -> dict:
    """A staged batch cancelled, and what its preview made taken back (_undoes), under the account's lock."""
    with db.session_scope() as s:
        if lock_user(s, user_id) is None:
            return no_account()
        batch = _batch(s, user_id, batch_id, lock=True)
        if batch is None:
            return _fail("not_found", "That import is not there.")
        if batch.status == "staged":
            _clear(s, user_id, batch, "cancelled")
        return {"batch": batch.id}


def again(user_id: int, batch_id) -> dict:
    """Preview again (P6, 6.2): a staged page batch whose preview's token ended while its rows live is previewed
    afresh from its own details (_meta) and rows, by today's path (_pend) or, with a run, by the runner (checking).
    A live preview, or a run already checking, is left as it is. {batch} or the refusal."""
    return _as_web(user_id, lambda: _again(user_id, batch_id))


def _again(user_id: int, batch_id) -> dict:
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, "web"):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        batch = _batch(s, user.id, batch_id, lock=True)
        if batch is None:
            return _fail("not_found", "That import is not there. Start again from the file.")
        now = db.utcnow()
        meta = _meta(s, batch)
        if batch.status != "staged" or batch.expires_at <= now or not meta:
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        run = _run_of(s, user.id, batch, lock=True)
        pending = _pending(s, user.id, batch)
        live = pending is not None and pending.expires_at > now
        if run is not None:
            if run.state == "ready" and not live:
                _recheck(s, user.id, batch, run)
            return {"batch": batch.id}
        if live:
            return {"batch": batch.id}  # a second click: the preview the first made
        out = _pend(s, user, batch, _rows(s, user.id, batch.id), meta, _choices(s, user.id, batch.id))
        return out if "error" in out else {"batch": batch.id}


def keep_yours(user_id: int, batch_id, number) -> dict:
    """A day an import being written left for the person (a review part, P6 6.5), settled as their entries now:
    import_parts.keep_yours under the account's lock and the batch's. {batch} or the refusal."""
    return _as_web(user_id, lambda: _keep_yours(user_id, batch_id, number))


def _keep_yours(user_id: int, batch_id, number) -> dict:
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, "web"):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        batch = _batch(s, user.id, batch_id, lock=True)
        if batch is None or _run_of(s, user.id, batch) is None:
            return _fail("not_found", "That import is not there. Start again from the file.")
        part = common.entry_id(number)
        if part is None:
            return {**_fail("not_found", "That day is not there. Reload the page."), "batch": batch.id}
        receipt = _parts().keep_yours(s, user, batch, part)
        if receipt.error:
            return {**_fail(receipt.error, "That day is settled already, or is not there. Reload the page."),
                    "batch": batch.id}
        return {"batch": batch.id}


# ---------------------------------------------------------------- more own exercises than the person has room for

# A send that keeps more names as the person's own exercises than they have room for (exercises_own.CAP, hidden ones
# counted) is never turned away (the owner's rule, 2026-12-20): its rows are staged, nothing is made, and the preview
# waits (WAIT) with every name kept and every choice the person made on the page. For each name the waiting page
# offers its ways on: keep it as their own, use an exercise they already have (the file's name is kept as their name
# for it), or leave its rows out; or they make room on Your exercises and come back to the same preview. resolve
# takes the choices: once the names left fit, they are made, the names kept, and the preview is the usual one.
OWN_WAITING = ("This import waits for room for your own exercises. Choose for the names it lists, or make room on "
               "Your exercises, then preview again. Nothing was imported.")
PICKS = ("own", "leave", "use")
LEFT_REASON = "A set or activity of an exercise you chose to leave out"


def _new_own(s, user_id: int, wanted: list[dict]) -> list[int]:
    """The places in wanted (a send's own list) of the names that would each make a new own exercise: not one of the
    person's own already (shown or hidden, any kind: create brings back or refuses those), not a name of theirs, not
    a name Spotter's list takes (keep_named leaves those to Spotter's), and each name once."""
    from app.services import exercises_own
    mine = common.own(s, user_id)
    have = {rules.name_key(name) for name in mine.rows} | set(mine.aliases)
    seen, out = set(), []
    for at, x in enumerate(wanted):
        kept = rules.keepable(x.get("name")) or x.get("name")
        key = rules.name_key(kept) if isinstance(kept, str) else None
        if not key or key in have or key in seen:
            continue
        seen.add(key)
        if exercises_own._shared_takes(kept):
            continue
        out.append(at)
    return out


def _room(s, user_id: int) -> tuple[int, int]:
    """(own exercises the person holds, hidden ones too; room left under exercises_own.CAP)."""
    from app.models import Exercise
    from app.services import exercises_own
    held = s.scalar(select(func.count()).select_from(Exercise).where(Exercise.user_id == user_id))
    return held, max(0, exercises_own.CAP - held)


def _over_cap(user_id: int, wanted: list[dict]) -> dict | None:
    """{adds, held, room} when making wanted's own exercises would pass exercises_own.CAP, else None. A read."""
    if not wanted:
        return None
    with db.session_scope() as s:  # the caller's transaction when there is one
        adds = len(_new_own(s, user_id, wanted))
        held, room = _room(s, user_id)
    return {"adds": adds, "held": held, "room": room} if adds > room else None


def _rows_naming(rows: list, key: str, kind: str) -> int:
    """How many sets (a set item as its times) and cardio rows of rows name this exercise key, of this kind."""
    n = 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        if kind == "lift" and r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            n += sum(imports._counted(x) for x in r["sets"] if isinstance(x, dict) and isinstance(
                x.get("exercise"), str) and rules.name_key(x["exercise"]) == key)
        elif kind == "cardio" and r.get("kind") == "cardio_entry" and isinstance(r.get("exercise"), str) \
                and rules.name_key(r["exercise"]) == key:
            n += 1
    return n


def _without(rows: list, left: set, lines: dict | None = None) -> tuple[list, int, dict]:
    """rows with every set and cardio row of a left (name key, kind) taken out, and a session left with no set taken
    out with them, and the file's lines sent beside them (lines, the FILE_LINES of the page's details): (the rows
    kept, how much was taken out, the lines of the rows kept). A set taken out takes its line out of its row's
    row_lines and line_sets, and what was taken out is counted in lines, never sets. Where the page did not say which
    line made each set, a session keeps every line and its sets out are counted: the counts say they are not exact
    (_placed). With no lines at all, sets and cardio rows are counted, as sent."""
    lines = lines or {}
    row_lines, made = lines.get("row_lines"), dict(lines.get("line_sets") or ())
    kept, out, places, runs_kept, made_kept = [], 0, [], [], []

    def keep(at, row, runs, counts):
        kept.append(row)
        places.append(at)
        runs_kept.append(runs)
        if counts is not None and (len(counts) > _lines_in(runs) or any(count != 1 for count in counts)):
            made_kept.append([len(kept), counts])

    def size(at):  # the lines a whole row was made from
        return max(_lines_in(row_lines[at]), len(made.get(at + 1, ()))) if row_lines else None

    for at, r in enumerate(rows):
        runs, counts = row_lines[at] if row_lines else [], made.get(at + 1)
        if isinstance(r, dict) and r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            stays = [not (isinstance(x, dict) and isinstance(x.get("exercise"), str)
                          and (rules.name_key(x["exercise"]), "lift") in left) for x in r["sets"]]
            sets = [x for x, stay in zip(r["sets"], stays) if stay]
            gone = sum(imports._counted(x) for x, stay in zip(r["sets"], stays) if not stay)
            if not gone:
                keep(at, r, runs, counts)
                continue
            if not sets:
                out += size(at) if runs else gone
                continue
            by_line = set_lines(r, runs, counts)
            if by_line is None:
                out += gone
                keep(at, {**r, "sets": sets}, runs, None)
                continue
            each = [stay for x, stay in zip(r["sets"], stays) for _ in range(imports._counted(x))]
            staying: dict[int, int] = {}  # each line kept, by its place, and the sets of it that stay
            for place, stay in zip(by_line, each):
                if stay:
                    staying[place] = staying.get(place, 0) + 1
            out += len(set(by_line)) - len(staying)
            keep(at, {**r, "sets": sets}, _as_runs([n for n in (_line_at(runs, p) for p in staying) if n is not None]),
                 list(staying.values()))
        elif isinstance(r, dict) and r.get("kind") == "cardio_entry" and isinstance(r.get("exercise"), str) \
                and (rules.name_key(r["exercise"]), "cardio") in left:
            out += size(at) if runs else 1
        else:
            keep(at, r, runs, counts)
    of = {"row_lines": runs_kept, "line_sets": made_kept,
          "row_files": [lines["row_files"][at] for at in places] if lines.get("row_files") else None}
    return kept, out, {name: of[name] for name in FILE_LINES if name in lines}


def _as_runs(numbers: list[int]) -> list[list[int]]:
    """Line numbers, in order, as runs: [2, 3, 7] is [[2, 3], [7, 7]]."""
    runs: list[list[int]] = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return runs


def _waiting_view(s, user_id: int, waiting: dict, rows: list) -> dict:
    """What the waiting page shows: how many own exercises the file would add and the room left, in the person's
    words, each name with its rows, and what each list offers to use instead."""
    from app.services import exercises_own
    places = _new_own(s, user_id, waiting["own"])
    held, room = _room(s, user_id)
    adds = len(places)
    names = []
    for at in places:
        x = waiting["own"][at]
        name = rules.keepable(x["name"]) or x["name"]
        n = _rows_naming(rows, rules.name_key(name), x["kind"])
        what = ("set" if n == 1 else "sets") if x["kind"] == "lift" else ("entry" if n == 1 else "entries")
        names.append({"at": at, "name": name, "kind": x["kind"], "rows": f"{formatting.show(n, 'count')} {what}"})
    count = formatting.show
    room_said = (f"You have room for {count(room, 'count')} more" if room else "You have no room for more")
    message = (f"This file would add {count(adds, 'count')} "
               f"{'exercise' if adds == 1 else 'exercises'} of your own. {room_said}: Spotter keeps "
               f"{count(exercises_own.CAP, 'count')} of your own exercises, hidden ones too, and you have "
               f"{count(held, 'count')}.")
    if adds <= room:
        message = (f"This file would add {count(adds, 'count')} {'exercise' if adds == 1 else 'exercises'} of your "
                   f"own, and you have room for {count(room, 'count')} more now. Preview again to make "
                   f"{'it' if adds == 1 else 'them'}.")
    return {"adds": adds, "held": held, "room": room, "most": exercises_own.CAP, "fits": adds <= room,
            "message": message, "names": names,
            "lists": {kind: [e.name for e in common.exercises(s, kind, user_id)] for kind in NAME_LISTS}}


def waiting_imports(user_id: int) -> list[dict]:
    """The person's previews waiting for room ({batch, adds, room}), oldest first: Your exercises links each, so the
    person comes back to the same preview once they made room."""
    out = []
    with db.new_session() as s:
        for batch in s.scalars(select(import_store.Batch).where(
                import_store.Batch.user_id == user_id, import_store.Batch.status == "staged",
                import_store.Batch.expires_at > db.utcnow()).order_by(import_store.Batch.id)):
            waiting = _meta(s, batch).get("waiting")  # the batch's own record: a plan's token carries no page (P6)
            if waiting:
                _, room = _room(s, user_id)
                out.append({"batch": batch.id, "adds": len(_new_own(s, user_id, waiting["own"])), "room": room})
    return out


def resolve(user_id: int, batch_id, version, picks: dict) -> dict:
    """A waiting preview's choices taken (see OWN_WAITING's notes). picks: {place in the waiting own list: (pick,
    the exercise named for use)}, pick one of PICKS; a name with no pick stays kept as the person's own. Leave takes
    the name's sets and cardio rows out of the staged rows, said as left out. Use keeps the file's name as the
    person's name for the exercise named, which must be on their list for that kind. When the names still kept fit
    the room, they are made and the names kept (_keep_names), in the one transaction under the account's lock, then
    the stage's hold (exercises_own.all_or_none), and the preview is bound afresh for HOLD; else the choices are kept
    and the preview still waits. A batch with a run (P6) is not decided here: its rows and details are kept on the
    batch, its token deleted, and the runner plans it afresh (checking). {batch} or the refusal."""
    from app.services import exercises_own

    def work():
        with db.session_scope() as s:
            user = s.get(User, user_id)
            if user is None:
                return no_account()
            if not weight._allowed(s, user, "web"):
                return weight._refused()
            limited = check_write_limit(s, user.id)
            if limited:
                return limited
            batch = _batch(s, user.id, batch_id, lock=True)
            if batch is None:
                return _fail("not_found", "That import is not there. Start again from the file.")
            pending = _pending(s, user.id, batch) if batch.status == "staged" else None
            now = db.utcnow()
            if pending is None or pending.expires_at <= now or batch.expires_at <= now:
                return _fail("expired", "This preview has ended. Pick the file again.")
            if version != batch.proposal:
                return {**_fail("preview_changed", "This preview changed since that page was drawn. Read it again."),
                        "batch": batch.id}
            meta = _meta(s, batch)
            planned = _run_of(s, user.id, batch) is not None
            waiting = meta.get("waiting")
            if not waiting:
                return {"batch": batch.id}  # a second send of the same choices: done already
            own, aliases = list(waiting["own"]), list(waiting.get("aliases", []))
            places = set(_new_own(s, user.id, own))
            left, used, dropped = set(), [], set()
            chosen = {int(k): v for k, v in picks.items() if str(k).isdigit() and isinstance(v, (list, tuple))
                      and len(v) == 2}
            for at, (pick, target) in sorted(chosen.items()):
                if at not in places or pick not in PICKS or pick == "own":
                    continue
                x = own[at]
                name = rules.keepable(x["name"]) or x["name"]
                if pick == "leave":
                    left.add((rules.name_key(name), x["kind"]))
                else:
                    listed = [e.name for e in common.exercises(s, x["kind"], user.id)]
                    hit = rules.match_exercise(target, listed)[0] if isinstance(target, str) and target.strip() \
                        else None
                    if hit is None:
                        what = "a lift" if x["kind"] == "lift" else "a cardio activity"
                        return {**_fail("invalid_choice", f"For {name}, name {what} you already have, as your list "
                                                          f"writes it, or keep it or leave it out."),
                                "batch": batch.id}
                    used.append({"words": x["name"], "exercise": hit})
                dropped.add(at)
            own = [x for at, x in enumerate(own) if at not in dropped]
            aliases += used
            rows = _batch_rows(s, user.id, batch) if planned else _rows(s, user.id, batch.id)
            if left:
                # each row kept keeps its own file lines (G3), less those of the sets taken out
                rows, out, lines = _without(rows, left, {name: meta[name] for name in FILE_LINES if name in meta})
                meta = {**meta, **lines}  # PLACED as it was: lines not told apart before are not told apart now
                if out:
                    reasons = [x for x in meta["left_out"] if x["reason"] != LEFT_REASON]
                    before = next((x["rows"] for x in meta["left_out"] if x["reason"] == LEFT_REASON), 0)
                    meta["left_out"] = (reasons + [{"reason": LEFT_REASON, "rows": before + out}])[-LEFT_OUT:]
                    batch.excluded += out
                if planned:  # a plan path's rows are stored afresh, as its send stored them
                    chunks = import_store.row_chunks
                    s.execute(delete(chunks).where(chunks.c.user_id == user.id, chunks.c.batch_id == batch.id))
                    _parts().put_rows(s, user.id, batch.id, rows)
                else:
                    s.execute(delete(import_store.stages).where(import_store.stages.c.user_id == user.id,
                                                                import_store.stages.c.batch_id == batch.id))
                    s.add_all(import_store.Stage(user_id=user.id, batch_id=batch.id, position=k,
                                                 expires_at=batch.expires_at,
                                                 payload=json.dumps(row, separators=(",", ":"), default=str))
                              for k, row in enumerate(rows, start=1))
                batch.source_digest = imports._digest(rows, meta["units"], meta["source"])
                s.flush()
            meta["waiting"] = {"own": own, "aliases": aliases}
            choices = _choices(s, user.id, batch.id)
            if _over_cap(user.id, own) is not None:
                if planned:  # still more than the room: it waits, as chosen, on a plan made afresh
                    _keep_meta(batch, meta)
                    _recheck(s, user.id, batch, _run_of(s, user.id, batch, lock=True))
                    return {"batch": batch.id}
                out = _pend(s, user, batch, rows, meta, choices)  # still more than the room: it waits, as chosen
                return out if "error" in out else {"batch": batch.id}
        said = _keep_names(user_id, {"own": own, "aliases": aliases})
        if "error" in said:
            return {**said, "batch": batch_id}
        with db.session_scope() as s:
            user = s.get(User, user_id)
            batch = _batch(s, user_id, batch_id, lock=True)
            meta.pop("waiting", None)
            if said["lines"]:
                meta = {**meta, "said": meta.get("said", []) + said["lines"],
                        "notes_cut": meta.get("notes_cut") or {"entries": 0, "characters": 0}}
            _hand(batch, said["made"])
            if planned:  # the names made: the runner plans it afresh, and its preview is the usual one
                _keep_meta(batch, meta)
                _recheck(s, user_id, batch, _run_of(s, user_id, batch, lock=True))
                return {"batch": batch.id}
            out = _pend(s, user, batch, rows, meta, _choices(s, user_id, batch.id))
            return out if "error" in out else {"batch": batch.id}

    return _as_web(user_id, lambda: exercises_own.all_or_none(
        user_id, work, first=lambda s: _one_stage(s, user_id)))

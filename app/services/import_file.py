"""The import page on the folded surface (Stage 9, package P4a): a file's rows, read in the person's browser, staged,
previewed and published as one batch. Live only on the folded surface (import_store.folded: the rebuild on and every
store switched); in every other state /settings/import is the pilot page (context_import), as before.

The file never reaches Spotter. app/static/import.js reads it on the person's device, the person maps its columns, and
the page posts only the mapped rows, as JSON in a form field, in the shape import_entries takes (posted). With scripts
off, pasted text is read here instead (pasted): a header naming Spotter's fields, as the pilot's generic CSV.

stage(user_id, data) -> {batch} | {error, message}
    Every row checked and decided by import_entries' own code (imports._run, bound): the six counts, a held day kept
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
    The import page's lift sets also take a time and a distance (imports._check_lift, timed), bound page.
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
"""

import csv
import hashlib
import json
import logging
import re
from datetime import date, timedelta
from io import StringIO

from sqlalchemy import delete, func, or_, select, update

from app import db, fitness_store, formatting, import_store, metrics, rules, users
from app import weight_store as store
from app.models import ExerciseAlias, User
from app.services import body, common, context_import, entries, import_shapes, imports, measurements, weight
from app.services import lifts as lifts_service
from app.services.common import check_write_limit, lock_user, no_account

log = logging.getLogger(__name__)

HOLD = timedelta(minutes=30)  # a staged preview's life on the page: the pilot page's 30 minutes
WAIT = timedelta(hours=24)  # a preview waiting for room for the person's own exercises (_over_cap): time to make room
ROWS = (1, 2_000)  # rows a send holds: a session, a weigh-in, a measurement, a cardio entry or a day's food is one
ITEMS = 10_000  # sets and food entries a send holds, a set item counted as its times (import_entries' own is 1,000)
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
NAMES = (("ready", "Ready"), ("duplicate", "Already there"), ("changed", "Changed"), ("held", "Held"),
         ("left_out", "Left out"), ("invalid", "Invalid"))


def _fail(code: str, message: str) -> dict:
    return {"error": code, "message": message}


def _plain(text, most: int) -> bool:
    return isinstance(text, str) and 0 < len(text) <= most and not any(ord(c) < 32 or ord(c) == 127 for c in text)


# ---------------------------------------------------------------- what a send holds

def posted(text) -> tuple[dict | None, str | None]:
    """The rows field of a send, read and bounded: ({rows, units, source, left_out, mappings}, None) or (None, why)."""
    again = "The rows could not be read. Pick the file again."
    if not isinstance(text, str) or not text.strip():
        return None, "Nothing was sent. Pick a file or paste rows first."
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None, again
    if not isinstance(data, dict) or set(data) - {"rows", "units", "source", "left_out", "mappings", "own", "aliases",
                                                  "notes_cut", "shapes"}:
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
        return None, (f"This send holds {formatting.show(count, 'count')} rows. A send takes {lo} to "
                      f"{formatting.show(hi, 'count')}: send the file in date ranges.")
    if not isinstance(units, dict) or set(units) - set(UNIT_FIELDS) or not all(isinstance(v, str) for v in units.values()):
        return None, again
    items = sum(imports._counted(item) if field == "sets" else 1 for r in rows if isinstance(r, dict)
                for field in ("sets", "entries") if isinstance(r.get(field), list) for item in r[field])
    if items > ITEMS:
        return None, (f"This send holds {formatting.show(items, 'count')} sets and food entries. A send takes at most "
                      f"{formatting.show(ITEMS, 'count')}: send the file in date ranges.")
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
    kept = [_mapping_kept(m) for m in mappings]
    return {"rows": rows, "units": units, "source": imports._namespace(source) if source else None,
            "left_out": [{"reason": x["reason"], "rows": x["rows"]} for x in left],
            "mappings": [m for m, _ in kept if m is not None], "names_cut": sum(n for _, n in kept),
            "shapes": [x for x in map(_shape, shapes) if x is not None],
            "own": own, "aliases": aliases, "notes_cut": cut}, None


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


def _mapping(raw) -> dict | None:
    """A mapping as it is saved, or None when it is not one: its headers in order and the choices made for them."""
    return _mapping_kept(raw)[0]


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


def pasted(text, units: dict) -> tuple[dict | None, str | None]:
    """Pasted rows, read here when the page's script is off: CSV or tab separated, the first line naming Spotter's
    fields (kind, date, and each kind's own, as the pilot's generic CSV). Lift sets of one date are one session. A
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
        header = [context_import._key(h) for h in next(reader, [])]
        if not header or not all(header) or len(set(header)) != len(header) or len(header) > context_import.MAX_COLUMNS:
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
                row, _ = context_import._generic({k: v.strip() for k, v in zip(header, cells)})
            except context_import.UploadError as e:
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

def stage(user_id: int, data: dict) -> dict:
    """See the module notes. The names the person keeps as their own exercises are made first, then their own names
    for exercises saved (_keep_names), so the rows that name them are read as theirs. Those and the staging are one
    transaction under the account lock (exercises_own.all_or_none), the staging's own hold first (_one_stage), then
    the account lock, then the consent check: a refusal of any part leaves nothing made, and an erasure that commits
    first leaves the staging nothing to stage (erasure wins)."""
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
    return context_import._as_web(user_id, work)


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
        with db.session_scope() as s:  # each hidden one's link and category now: a cancel puts them back
            was = {e.id: (e.linked_id, e.category) for e in s.scalars(select(Exercise).where(
                Exercise.user_id == user_id, Exercise.retired.is_(True)))}
        out = exercises_own.keep_named(user_id, wanted, "web")
        if "error" in out:
            why = out["message"].replace("The person has", "You have").replace("the person's", "your")
            return _fail(out["error"], f"{why} Nothing was sent. Choose a Spotter exercise for that name, "
                                       "or leave its rows out, then preview again.")
        for item in out["made"]:
            if item.get("brought_back"):  # [id, revision, link before, category before]
                made["shown"].append([item["id"], item["revision"], *was.get(item["id"], (None, None))])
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
    first to commit, then finds its batch and answers it, so two at once make one batch. Taken first in the
    transaction, before the account lock (stage's own path takes it next), so a staging and a write never wait on
    each other in a circle."""
    import_store.hold(s, user_id, f"import_stage:{user_id}")


def _stage(user_id: int, data: dict, said: list[str] | None = None, made: dict | None = None,
           waiting: dict | None = None) -> dict:
    with db.session_scope() as s:
        _one_stage(s, user_id)
        user = s.get(User, user_id)  # the account's lock is stage's own (all_or_none), taken after the hold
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
        units, _ = imports._units(data["units"])
        digest = imports._digest(data["rows"], units, data["source"])
        now = db.utcnow()
        # The file's names each mapping reads as a Spotter exercise: the rows rest on the person's own name for any of
        # them, so once this batch is published no other preview's end takes that name away (published)
        uses = sorted({rules.name_key(name) for m in data["mappings"] for chosen in (m.get("names") or {}).values()
                       for name, value in chosen.items() if value != LEFT} | set((made or {}).get("uses", [])))
        if uses:
            made = {**(made or {}), "uses": uses}
        same = None  # the same rows sent again, with the same rows left out on the page: their one batch
        for candidate in s.scalars(select(import_store.Batch).where(
                import_store.Batch.user_id == user.id, import_store.Batch.status == "staged",
                import_store.Batch.source_digest == digest, import_store.Batch.expires_at > now)
                .order_by(import_store.Batch.id)):
            pending = _pending(s, user.id, candidate)
            if pending is not None and json.loads(pending.payload)["page"].get("left_out") == data["left_out"]:
                same = candidate
                break
        _save_mappings(s, user.id, data["mappings"], now)
        if same is not None:
            _hand(same, made)  # anything this send made goes with that batch: its cancel takes it away too
            import_shapes.record(s, user.id, data.get("shapes", []), now)
            return {"batch": same.id}  # the same rows sent again: their one batch
        batch = import_store.Batch(user_id=user.id, namespace=data["source"], source_digest=digest, status="staged",
                                   created_at=now, expires_at=now + HOLD,
                                   made=json.dumps(made, separators=(",", ":")) if made else None,
                                   **dict.fromkeys(import_store.COUNTS, 0))
        batch.excluded = sum(x["rows"] for x in data["left_out"])
        s.add(batch)
        s.flush()
        s.add_all(import_store.Stage(user_id=user.id, batch_id=batch.id, position=k, expires_at=now + HOLD,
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
            for r in data["rows"]):  # a set's distance in the call's unit: never assumed (imports._check_lift, timed)
        return _fail("missing_unit", "distance_unit is missing, and a set holds a distance. Choose the unit on the "
                                     "page, then send again.")
    return None


def _pend(s, user, batch, rows: list, meta: dict, choices: list[dict]) -> dict:
    """The batch's rows decided as a write would decide them, nothing written, and the batch bound afresh: a new
    proposal for HOLD (any earlier one of this batch deleted), its counts, its namespace and its staged rows' end."""
    bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
    out = imports._run(s, user, rows, True, meta["units"], bound=bound)
    if "error" in out:
        return out
    old = _pending(s, user.id, batch)
    if old is not None:
        s.execute(delete(store.pending).where(store.pending.c.user_id == user.id, store.pending.c.token == old.token))
    payload = {"operation": imports.KIND, "batch": batch.id, "digest": batch.source_digest, "page": meta}
    token, ends = weight.pend(s, user, "web", payload, bound["evidence"],
                              duration=WAIT if meta.get("waiting") else HOLD)
    batch.proposal, batch.expires_at = imports._proposal(token), ends
    batch.namespace = imports._batch_namespace(meta["source"], bound["decided"])
    for name, value in imports._six(bound["decided"], bound["failed"]).items():
        if name != "excluded":
            setattr(batch, name, value)
    stages = import_store.stages
    s.execute(update(stages).where(stages.c.user_id == user.id, stages.c.batch_id == batch.id).values(expires_at=ends))
    s.flush()
    return out


def _pending(s, user_id: int, batch):
    """The web proposal that binds this staged batch now (its token's hash is the batch's proposal), or None."""
    if batch.proposal is None:
        return None
    for row in s.execute(select(store.pending).where(store.pending.c.user_id == user_id,
                                                     store.pending.c.channel == "web")):
        if imports._proposal(row.token) == batch.proposal:
            return row
    return None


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
    if found is None or not import_store.folded():
        return None
    query = select(import_store.Batch).where(import_store.Batch.user_id == user_id, import_store.Batch.id == found)
    return s.scalar(query.with_for_update() if lock else query)


def _clear(s, user_id: int, batch, status: str | None) -> None:
    """A staged batch's proposal and staged rows deleted, and its status set (None: left as it is). A batch that ends
    unpublished (cancelled or expired) first takes away what its preview made (_undoes); the caller holds the
    account's lock."""
    if status in ("cancelled", "expired"):
        _undoes(s, user_id, batch)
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
    exercise another staged preview's rows name goes to that batch's record instead, to be taken back when that one
    ends, with its hidden mark when it has one. One the person had before, or that an entry now uses, stays. A hidden
    mark a published batch handed here (_hide_kept) is kept now. Each change keeps its version first."""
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
    hide = {exercise_id: revision for exercise_id, revision in made.get("hide", [])}
    for name, entries in (("exercises", made.get("exercises", [])), ("shown", made.get("shown", []))):
        for entry in entries:
            exercise_id, revision = entry[0], entry[1]
            row = s.scalar(select(Exercise).where(Exercise.user_id == user_id, Exercise.id == exercise_id))
            if row is None or row.revision != revision or (name == "shown" and row.retired):
                continue  # gone, or changed by the person since
            heir = _heir(s, user_id, row, others)
            if heir is not None:
                _hand(heir, {name: [entry],
                             **({"hide": [[exercise_id, hide[exercise_id]]]} if exercise_id in hide else {})})
                continue
            if name == "shown":
                exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
                row.retired = True
                if len(entry) == 4:  # the link and category it had before the preview brought it back
                    row.linked_id, row.category = entry[2], entry[3]
                continue
            if exercises_own._in_use(s, user_id, row) or s.scalar(select(ExerciseAlias.id).where(
                    ExerciseAlias.user_id == user_id, ExerciseAlias.exercise_id == row.id).limit(1)) is not None:
                continue
            exercises_own._keep(s, row, exercises_own.REVISION_KIND, "web")
            s.delete(row)
    s.flush()
    # A hidden mark handed here by a published batch whose exercise this batch's rows named: kept now this one ends
    mine = {entry[0] for entry in made.get("exercises", []) + made.get("shown", [])}
    _hide_kept(s, user_id, [x for x in made.get("hide", []) if x[0] not in mine], others)
    common.own(s, user_id)  # the person's list read afresh in this transaction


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
    """A staged batch's rows: a page's staged rows, or an assistant's, as its proposal holds them."""
    rows = _rows(s, user_id, batch.id)
    if rows:
        return rows
    pending = _proposal_row(s, user_id, batch)
    try:
        payload = json.loads(pending.payload) if pending is not None else {}
        return json.loads(payload["sent"])["rows"] if "sent" in payload else []
    except (TypeError, ValueError, KeyError):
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


def _hide_kept(s, user_id: int, marks: list, others: list[tuple]) -> None:
    """Each own exercise a Spotter export held hidden ([id, revision], made or shown again by a preview so its rows
    could match it) hidden again once that batch is published, as it was in the file: a version kept first, then
    hidden, never deleted (one with no live entry under it comes back hidden too). Only while it is as the preview
    left it: one gone, hidden already or changed by the person since stays as it is. One another live staged batch's
    rows name stays shown for that batch, and the mark goes to that batch's record, kept when it ends."""
    from app.models import Exercise
    from app.services import exercises_own
    for exercise_id, revision in marks:
        row = s.scalar(select(Exercise).where(Exercise.user_id == user_id, Exercise.id == exercise_id))
        if row is None or row.retired or row.revision != revision:
            continue
        heir = _heir(s, user_id, row, others)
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
    _hide_kept(s, user_id, marks, _others(s, user_id, batch))
    batch.made = json.dumps(made, separators=(",", ":"))
    common.own(s, user_id)


def published(s, user_id: int, batch, rows: list) -> None:
    """A batch just published, a page's or an assistant's: its hidden marks kept (_published_hides), and what its rows
    rest on taken off every other live preview's record, so no other preview's cancel or end takes it away: an own
    exercise its rows name (as the alias lookup reads a name) and a name of the person's its send kept or confirmed."""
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
    if not import_store.folded():
        return True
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
        except Exception:  # noqa: BLE001 - one account's failure never costs another's; the sweep retries
            done = False
            log.warning("Could not end an account's expired imports")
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


AS_LOGGED = {"reps": 1, "weight_kg": 0}  # a set of reps at no added weight: what a plain word's pick is judged on


def _resolver(s, user_id: int, names: list[str], logging: bool) -> dict:
    """One list's matcher, as rules builds it, for the page to read a file's name with no request: the key of each
    name and alias (rules.name_key over "Name (Equipment)" at each place, rules._places), each plain word with its
    candidates, and the texts close names are found among, in rules' own order (rules._closest, difflib's ratio).
    logging (lifts): a plain word comes first and carries the lift log picks for it, as log picks for a person's own
    words (rules.check_session with logging: the candidates that fit a set of reps, the person's history from
    lifts.last_logged); None when two or more of them are logged, where log asks the person. Cardio is matched as
    cardio matches (rules.match_exercise): a name, an alias, then a word, never picked. records: each lift that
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
    out = {"logging": logging, "names": look.names, "aliases": look.aliases, "words": words,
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
    the person saw said."""
    with db.new_session() as s:
        user = s.get(User, user_id)
        batch = _batch(s, user_id, batch_id) if user is not None else None
        if batch is None:
            return None
        shown = {"batch": batch.id, "status": batch.status, "counts": _counts(batch)}
        pending = _pending(s, user.id, batch) if batch.status == "staged" else None
        if batch.status == "staged" and (pending is None or batch.expires_at <= db.utcnow()):
            return {**shown, "status": "expired"}
        if pending is None:
            return shown
        meta = json.loads(pending.payload)["page"]
        choices = _choices(s, user.id, batch.id)
        bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
        rows = _rows(s, user.id, batch.id)
        out = imports._run(s, user, rows, True, meta["units"], bound=bound)
        preview = _preview(s, user, batch, out, bound, meta, review, rows)
        if meta.get("waiting"):
            preview["waiting"] = _waiting_view(s, user.id, meta["waiting"], rows)
        if _moved(pending, out, bound):
            preview["version"] = common.fingerprint("import_page_moved", {"proposal": batch.proposal})
        return {**shown, **preview}


def _moved(pending, out: dict, bound: dict) -> bool:
    """Whether the rows, decided now (imports._run with bound), decide otherwise than the evidence the batch's
    proposal is bound to."""
    return "error" not in out and "evidence" in bound and \
        pending.evidence != common.fingerprint("baseline", {"rows": bound["evidence"]})


def _drifted(s, user, batch) -> bool:
    """A staged batch whose page was drawn after Spotter changed under its preview (view's version for it, or any
    page drawn before), bound afresh (_pend) when its rows now decide otherwise than its proposal: True when it was.
    A yes or a choice sent from such a page is refused, and the page drawn next carries the new preview's version."""
    pending = _pending(s, user.id, batch)
    if pending is None:
        return False
    meta, choices, rows = json.loads(pending.payload)["page"], _choices(s, user.id, batch.id), _rows(s, user.id, batch.id)
    bound = {"namespace": meta["source"], "choices": choices, "by": "web", "page": True}
    if not _moved(pending, imports._run(s, user, rows, True, meta["units"], bound=bound), bound):
        return False
    return "error" not in _pend(s, user, batch, rows, meta, choices)


def _counts(batch) -> dict:
    return {"ready": batch.ready, "duplicate": batch.duplicate, "changed": batch.changed, "held": batch.ambiguous,
            "left_out": batch.excluded, "invalid": batch.invalid}


def _preview(s, user, batch, out: dict, bound: dict, meta: dict, review: bool, sent: list) -> dict:
    today = users.today_for(user)
    decided, failed = bound["decided"], bound["failed"]
    by = {"ready": [], "duplicate": [], "changed": [], "held": []}
    for r in sorted(decided, key=lambda r: r["n"]):
        by[{"written": "ready", "already_there": "duplicate", "changed": "changed", "day_taken": "held"}[r["outcome"]]
           ].append(r)
    groups = []
    for key, name in NAMES:
        if key == "left_out":
            rows, examples = batch.excluded, [f"{x['reason']}: {formatting.show(x['rows'], 'count')}"
                                             for x in meta["left_out"]]
        elif key == "invalid":
            rows, examples = len(failed), [f["message"] for f in out["failed"][:EXAMPLES]]
        else:
            rows, examples = len(by[key]), [_line(r, today) for r in by[key][:EXAMPLES]]
        why = WHY[key]
        if key == "ready" and (held := sum(imports._written_count(r) for r in by[key])) != rows:
            # The yes counts entries and the undo takes back entries: a row of food is one entry for each food
            these = "This row holds" if rows == 1 else f"These {formatting.show(rows, 'count')} rows hold"
            why += f" {these} {formatting.show(held, 'count')} entries: a row of food holds one entry for each food."
        groups.append({"key": key, "name": name, "rows": rows, "why": why, "examples": examples})
    days = {r["date"] for r in decided}
    clash = sorted({(r["date"], r["kind"]) for r in decided if r["outcome"] == "day_taken" or r.get("chosen")})
    clash_days = {on for on, _ in clash}
    chosen = {"file": 0, "both": 0}
    for r in decided:
        if r.get("chosen"):
            chosen[r["chosen"]] += 1
    review_out = _review(s, user, decided, bound["choices"], today) if review else None
    weights = out.get("weight_review")
    return {
        "version": batch.proposal, "expires_at": batch.expires_at, "summary": out["summary"], "groups": groups,
        "units": _units_line(_units_used(sent, meta["units"])), "from": out["from"], "to": out["to"],
        "writes": sum(imports._written_count(r) for r in decided if r["outcome"] == "written"),
        "clash_days": len(clash_days), "file_days": len(days), "many": 3 * len(clash_days) > len(days),
        "chosen": chosen, "weigh_ins": _weigh_ins(s, user, weights, decided, today),
        "lifts": _lifts(s, user, decided, today), "unknown": out["unknown_names"],
        "quota": {"imported": out["imported_last_24h"], "limit": out["import_limit"],
                  "within": out["within_import_limit"]},
        "review": review_out, "own": meta.get("said", []), "notes_cut": _cut_line(meta.get("notes_cut")),
        "keeps": _keeps(batch), "names_cut": _names_cut_line(meta.get("names_cut")),
    }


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
    """The preview's line for notes the page cut to an entry's 2,000 characters, or None when it cut none."""
    if not cut or not cut.get("entries"):
        return None
    entries, characters = cut["entries"], cut["characters"]
    return (f"{formatting.show(entries, 'count')} {'entry' if entries == 1 else 'entries'} ran past 2,000 characters "
            f"of notes with the columns kept as notes: {formatting.show(characters, 'count')} "
            f"{'character was' if characters == 1 else 'characters were'} cut from the end.")


def _own_units(value) -> dict:
    """A row's or a set's own units (imports.row_units), or {} when it names none or names one Spotter refuses."""
    units, err = imports.row_units(value)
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
        mine = {**units, **_own_units(r.get("units"))}
        if r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            for x in r["sets"]:
                if isinstance(x, dict):
                    named = {**mine, **_own_units(x.get("units"))}
                    for field, value in (("weight_unit", "weight"), ("distance_unit", "distance")):
                        if not imports._blank(x.get(value)):
                            note(field, named.get(field))
            continue
        for field in imports._held_quantity(r):
            note(field, mine.get(field))
    return {field: out[field] for field in UNIT_FIELDS if out.get(field)}


def _units_line(units: dict) -> str:
    if not units:
        return "No row holds a weight, distance or body size."
    said = {"st": "stones", "st_lb": "stones and pounds"}  # stone (imports.STONE_UNITS): its words, not its key
    named = [f"{UNIT_WORDS[k.removesuffix('_unit')]} in {' and '.join(said.get(u, u) for u in v)}"
             for k, v in units.items()]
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
        return (f"{on}: lift session, {formatting.show(len(r['sets']), 'count')} sets, " + (
            f"heaviest {formatting.show(heaviest, 'weight_kg')}" if heaviest is not None else "no weighted set"))
    if kind == "food_entry":
        kcal = sum(e["kcal"] for e in r["entries"])
        return f"{on}: {formatting.show(len(r['entries']), 'count')} food entries, {formatting.show(kcal, 'kcal')}"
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
    Session, Set = fitness_store.lifts()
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
    """Each held day side by side: Spotter's entries of that day and kind, the file's rows, and the choice in force."""
    groups: dict[tuple, list] = {}
    for r in sorted(decided, key=lambda r: (r["date"], r["kind"], r["n"])):
        if r["outcome"] == "day_taken" or r.get("chosen"):
            groups.setdefault((r["date"], r["kind"], imports.part_of(r)), []).append(r)
    days = []
    for (on, kind, part), rows in list(groups.items())[:REVIEW_DAYS]:
        mine = [_entry_line(row, today) for row in imports.live_on(s, user.id, kind, on, part)]
        days.append({"date": on.isoformat(), "day": formatting.day(on, today), "kind": kind,
                     "kind_words": KIND_WORDS[kind], "spotter": mine, "file": [_line(r, today) for r in rows],
                     "part": part, "choice": imports.chosen(choices, kind, on, part),
                     "both": kind in imports.BOTH_KINDS})
    return {"days": days, "more": max(0, len(groups) - REVIEW_DAYS)}


def _entry_line(row, today) -> str:
    words = entries.entry_words(row, today)
    if words:
        return words
    on = formatting.day(row.date, today)  # every line carries its day, as entry_words' lines do
    if isinstance(row, fitness_store.FOOD_ENTRIES):
        return f"{row.meal.capitalize()} on {on}: {row.description}, {formatting.show(row.kcal, 'kcal')}."
    kind = getattr(row, "kind", "")
    value = measurements.shown(kind, row.value) if kind in rules.MEASUREMENTS else f"{row.value} {row.unit}"
    return f"{measurements.kind_word(kind) if kind else 'Entry'} {value} on {on}."


# ---------------------------------------------------------------- the person's choices, the yes and cancel

def choose(user_id: int, batch_id, version, scope, on, kind, choice, part=None) -> dict:
    return context_import._as_web(user_id, lambda: _choose(user_id, batch_id, version, scope, on, kind, choice, part))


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
        if pending is None or batch.expires_at <= db.utcnow():
            return _fail("expired", "This preview has ended. Pick the file again.")
        if json.loads(pending.payload)["page"].get("waiting"):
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
        meta = json.loads(pending.payload)["page"]
        out = _pend(s, user, batch, _rows(s, user.id, batch.id), meta, _choices(s, user.id, batch.id))
        return out if "error" in out else {"batch": batch.id}


def confirm(user_id: int, batch_id, version) -> dict:
    return context_import._as_web(user_id, lambda: _confirm(user_id, batch_id, version))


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
        waiting = _pending(s, user.id, batch)
        if waiting is not None and json.loads(waiting.payload)["page"].get("waiting"):
            return {**_fail("own_waiting", OWN_WAITING), "batch": batch.id}  # nothing is written while it waits
        if version != batch.proposal:
            if _drifted(s, user, batch):  # the page was drawn after Spotter changed under its preview
                return {"batch": batch.id, "changed": True}
            return {**_fail("preview_changed", "This preview changed since that page was drawn. Nothing was saved. "
                                               "Read it again, then say yes."), "batch": batch.id}
        pending = _pending(s, user.id, batch)
        item = weight.take(s, user, pending.token, "web") if pending is not None else None
        if item is None:
            _clear(s, user.id, batch, "expired")
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        meta = json.loads(item.payload)["page"]
        rows, choices = _rows(s, user.id, batch.id), _choices(s, user.id, batch.id)
        if imports._digest(rows, meta["units"], meta["source"]) != batch.source_digest:
            _clear(s, user.id, batch, "expired")
            return {**_fail("expired", "This preview has ended. Nothing was saved. Pick the file again."),
                    "batch": batch.id}
        bound = {"namespace": meta["source"], "batch": batch, "choices": choices, "by": "web", "page": True}
        out = imports._run(s, user, rows, False, meta["units"], approved=item.evidence, bound=bound)
        if out.get("error") == "proposal_expired":  # something it rested on changed: decided again, nothing written
            again = _pend(s, user, batch, rows, meta, choices)
            return again if "error" in again else {"batch": batch.id, "changed": True}
        if "error" in out:
            _clear(s, user.id, batch, "expired")
            return {**_fail(out["error"], f"{out['message']} {out.get('fix', '')}".strip()), "batch": batch.id}
        published(s, user.id, batch, rows)  # its hidden marks kept, and what it rests on no other preview's to take
        _clear(s, user.id, batch, None)
        return {"batch": batch.id, "published": True}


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


def _without(rows: list, left: set) -> tuple[list, int]:
    """rows with every set and cardio row of a left (name key, kind) taken out, and a session left with no set taken
    out with them: (the rows kept, how many sets and cardio rows were taken out)."""
    kept, out = [], 0
    for r in rows:
        if isinstance(r, dict) and r.get("kind") == "lift_session" and isinstance(r.get("sets"), list):
            sets = [x for x in r["sets"] if not (isinstance(x, dict) and isinstance(x.get("exercise"), str)
                                                  and (rules.name_key(x["exercise"]), "lift") in left)]
            gone = [x for x in r["sets"] if x not in sets]
            out += sum(imports._counted(x) for x in gone)
            if gone and not sets:
                continue
            kept.append({**r, "sets": sets} if gone else r)
        elif isinstance(r, dict) and r.get("kind") == "cardio_entry" and isinstance(r.get("exercise"), str) \
                and (rules.name_key(r["exercise"]), "cardio") in left:
            out += 1
        else:
            kept.append(r)
    return kept, out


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
    person comes back to the same preview once they made room. [] off the folded surface."""
    if not import_store.folded():
        return []
    out = []
    with db.new_session() as s:
        for batch in s.scalars(select(import_store.Batch).where(
                import_store.Batch.user_id == user_id, import_store.Batch.status == "staged",
                import_store.Batch.expires_at > db.utcnow()).order_by(import_store.Batch.id)):
            pending = _pending(s, user_id, batch)
            waiting = json.loads(pending.payload)["page"].get("waiting") if pending is not None else None
            if waiting:
                held, room = _room(s, user_id)
                out.append({"batch": batch.id, "adds": len(_new_own(s, user_id, waiting["own"])), "room": room})
    return out


def resolve(user_id: int, batch_id, version, picks: dict) -> dict:
    """A waiting preview's choices taken (see OWN_WAITING's notes). picks: {place in the waiting own list: (pick,
    the exercise named for use)}, pick one of PICKS; a name with no pick stays kept as the person's own. Leave takes
    the name's sets and cardio rows out of the staged rows, said as left out. Use keeps the file's name as the
    person's name for the exercise named, which must be on their list for that kind. When the names still kept fit
    the room, they are made and the names kept (_keep_names), in the one transaction under the stage's hold and the
    account's lock (exercises_own.all_or_none), and the preview is bound afresh for HOLD; else the choices are kept
    and the preview still waits. {batch} or the refusal."""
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
            if pending is None or batch.expires_at <= db.utcnow():
                return _fail("expired", "This preview has ended. Pick the file again.")
            if version != batch.proposal:
                return {**_fail("preview_changed", "This preview changed since that page was drawn. Read it again."),
                        "batch": batch.id}
            meta = json.loads(pending.payload)["page"]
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
            rows = _rows(s, user.id, batch.id)
            if left:
                rows, out = _without(rows, left)
                if out:
                    reasons = [x for x in meta["left_out"] if x["reason"] != LEFT_REASON]
                    before = next((x["rows"] for x in meta["left_out"] if x["reason"] == LEFT_REASON), 0)
                    meta["left_out"] = (reasons + [{"reason": LEFT_REASON, "rows": before + out}])[-LEFT_OUT:]
                    batch.excluded += out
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
            out = _pend(s, user, batch, rows, meta, _choices(s, user_id, batch.id))
            return out if "error" in out else {"batch": batch.id}

    return context_import._as_web(user_id, lambda: exercises_own.all_or_none(
        user_id, work, first=lambda s: _one_stage(s, user_id)))

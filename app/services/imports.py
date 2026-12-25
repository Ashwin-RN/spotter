"""Import: a person's history brought over from another app, many dated rows in one call.

import_entries(user_id, data, by)
    data: rows (1 to 200 dated rows of mixed kinds), dry_run (true unless false is sent), weight_unit
    (kg or lb), distance_unit (km or mi), length_unit (cm or in). A unit is never assumed: a call whose
    rows hold a weight (a weigh-in's or a set's) needs weight_unit, a distance or a speed needs
    distance_unit, a body size (waist, hips, chest, arm, thigh) needs length_unit. A call that holds a
    quantity without its unit is refused whole, missing_unit, a preview too. A call that holds none of a
    quantity needs no unit for it, and a unit sent that no row needs is taken.
    by is checked as every write's is (web or claude). Every row is stored with logged_by "import",
    whoever calls.

    Each row: kind (lift_session, bodyweight, measurement, food_entry or cardio_entry) and date, plus
    the fields its own log function takes. Only the fields that carry a unit are renamed: weight (a
    weigh-in, or a set), distance and speed (cardio), and value for a body size, each in the call's
    unit. Spotter converts them (lb x 0.45359237, mi x 1.609344, in x 2.54), and the existing checks
    keep them at the column's 2 dp, so the same file gives the same stored numbers every time. A
    refusal of a converted number quotes it as sent, with the range, in the call's unit.
      lift_session  sets [{exercise, weight, reps, times?}] (times 1 to 20: one item for "3 sets of
                    5"), notes?. At most 60 sets once times is counted. Sets of reps only: a lift that
                    records a time, or a distance and time, fails its row (exercise-list.md R11). The
                    import page's sets (bound page) also take time_s and distance_m or distance, and
                    every lift's sets (_check_lift, timed: R11's later change, Stage 9). Fix job F: so does
                    an assistant's bound import, in the call's units, and an own lift it makes records
                    what its sets show (_own_records).
      bodyweight    weight
      measurement   measurement_kind, value
      food_entry    entries [{description, kcal, meal}] (1 to 30): the other app's own numbers, stored
                    as you_said, estimated false. Bound (fix job F): also protein_g, carbs_g, fat_g and
                    portion, as the file gives them, each food's own notes, and from a Spotter export who
                    supplied the number (_food_kept).
      cardio_entry  exercise, minutes, distance?, incline_pct?, speed? (in the call's distance unit an
                    hour, converted as distance is), avg_hr?, machine_kcal?, notes?

    Each row is checked by the rules its own log function uses (app.rules, lifts, body, food,
    cardio); a refusal names the row by its number as sent, from 1. A row that fails is left out, and
    the others go on. A session with one bad set fails whole (a bound import leaves out that set alone:
    below). A name not on the exercise list is never
    guessed: the row fails with the closest names, and unknown_names groups each name once.

    The date: YYYY-MM-DD is that date. A timestamp with a non-zero offset keeps its own local date.
    One in UTC (Z or +00:00) is turned into the person's zone. One with no offset is refused. A timestamp
    starts with YYYY-MM-DD (rules.ISO_DAY); any other form of a date (20261116, 2026-W01-1) is invalid_date.
    Then the usual check: never after today, at most two years back.

    The rule for every kind, judged against what the person held before the call:
      already there  the row matches an entry of that kind on that date: a live one, or a soft-deleted
                     one that was imported, so a row the person deleted never comes back. Or an
                     imported row of this person, on any date, live or deleted, holds the key this row
                     would be stored under: an edit keeps an imported row's key (entries.edit_entry),
                     so a row the person edited, moved or deleted is not written again, while the
                     person's time zone stays as it was (a UTC row can land on another date after a change; a
                     bound import reads it on the date it was stored under: below)
      day taken      no match, and that date holds a live entry of that kind: never added to, never
                     replaced. The result names the entry.
      written        otherwise
    Weigh-ins and measurements allow one live row a day (the schema's own indexes), so for them a row
    written earlier in the call counts as held for the rows after it. For sessions, food and cardio
    each held entry matches one row only, and rows of the same call do not take each other's day, so
    two identical sessions in one call both go in, and both match when it runs again. For them every row of
    the call first takes the imported rows that hold its own key, and only then does the value match run
    for what is left, so a row the person moved onto the day of another row is matched by its own row.

    Order of work: weigh-ins, measurements, lift sessions, food, cardio; within a kind by date. So
    imported cardio gets its calorie estimate from body weight now, imported weigh-ins included.

    Whole-call refusals, nothing written: the write limit (the call is one write, a dry run too),
    time_zone_not_set, invalid_field (a field the call does not take, a dry_run
    that is neither true nor false), invalid_unit, rows_out_of_range, missing_unit, items_out_of_range (more than
    1,000 sets and food entries, a set item counted as its times, security part 2, D34), and too_many_imported
    (more than 10,000 imported rows created in any 24 hours, counted over the five entry tables, deleted ones
    included).

    dry_run true or left out writes nothing (only true, false or left out are taken): it reads what the person holds and reports what a real run
    would do, the import limit included. The same rows sent with dry_run false then write exactly what it counted.

With the new weight store active (app.weight_store; until then none of this applies):
    Weigh-ins go to that store unrounded, with the number, unit and time they were written with. Several readings
    of one day in one call all go in, the timed ones first. A day held before the call is still "day taken".
    A weigh-in to be written needs a review when it is more than 3% from the average of its 7 days
    (weight.unusual), judged in the order the readings happened, or is more than two years old. A preview lists
    these under weight_review. A real call that holds one writes nothing of any kind: it answers ask_first with a
    proposal, and weight.resolve writes the same rows through confirm_weight, or nothing if anything they were
    judged against has changed. Every other kind keeps its two years.
    hold_for: a file's preview (context_import), bound to a proposal for that long whatever it holds.

With the new measurement store active as well (app.measure_store):
    A measurement row is written as one event, mode total, with the number and the unit it was sent in (in for a
    body size sent in inches). A day held before the call is held as its value (measure_store.days): a row that
    gives that value is already there, any other is day taken. Imported events are found by their key as before,
    and a deleted one by its value too. Measurements need no review. The import limit counts both tables.

With the new activity and food stores active (app.fitness_store): sessions, cardio and food go to the new tables, with
logged_by import and the same keys; what is held is read there, never in the old tables. The import limit counts both
generations.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit), before any other read or work.

On the folded surface (import_store.folded: the rebuild on and every store switched), a call by an assistant is bound
(Stage 9, the owner's picks D5 and D6). Every other caller, and every other surface, works as above, byte for byte.
    A preview (dry_run true or left out) returns token, expires_at and batch: the token is a proposal (weight.pend)
    bound to the account, its authority and the evidence each row was decided on, for weight.HOLD; the batch is staged,
    with the six counts (ready, duplicate, changed, ambiguous, excluded, invalid). A write (dry_run false) that sends
    the token writes exactly the previewed set, the rows sent being the previewed rows, or nothing at all and
    proposal_expired when the token ran out, was spent, or anything the rows were decided on has changed: the evidence
    is each row's outcome, the readings its weigh-ins were judged against, which of them need a review, the person's
    today, and with cardio to write every live weigh-in its calorie estimate rests on. A write with no token writes
    nothing: it answers missing_field, field token, with a fresh preview and its token, as entries.revision_asked does
    for a revision. A token sent again after its batch was published answers already_done with that batch, and writes
    nothing. The token is taken here only: log's confirm and cancel (weight.resolve) answer it as expired and leave it;
    cancel() cancels it.
    A bound row may carry any past date back to EARLIEST, whatever its kind; a future date stays invalid. Ordinary
    logging and every unbound import keep their two years.
    A row may carry source {namespace, id}, the call source, a namespace for every row. A row with an id is matched by
    the account, namespace and id first: the same id with the content it was imported with (every stored field, a
    time and an unrounded number too) is already there, and holds the entry that id wrote, never another; with other
    content it is changed, shown, and never written. With no id the content rules above hold, and two identical rows
    of one call are two rows (occurrence), weigh-ins too.
    A published write records its batch and one item for each entry written (its kind, id and revision once
    committed), in the write's own transaction. The import limit is counted then, as above, at FOLDED_IMPORT_LIMIT
    (50,000) on this surface. Its entries and items take their ids by kind at once and go CHUNK rows to a statement
    (_write_many, _ledger), with the same values the one-row path writes.
    A row that holds several things, a day's foods or a session's sets, keeps the others when some are refused, but
    for an exercise name Spotter does not know (_check_lift): they go in, and the row is listed as failed too, what was
    refused of it with the reasons; the summary counts the row once, as in, and says beside it how many were refused
    (_refused_in_part). A row given as an exact moment in UTC is the entry it wrote before, whatever the person's time
    zone is now (_as_stored). A deleted entry an undo took back holds no row (_undone): an import after an undo writes
    again, and none of the undone entries is already there.
    The import page (app/services/import_file.py) stages a file's rows and binds its preview the same way, with bound
    choices: the person's choice for a held day (day taken), the last that covers it. "file" writes the file's rows of
    that day and deletes, through the delete's own path, the person's entries of that day and kind (a cardio entry's
    exercise too, a measurement's kind too: waist and hips of one day are two choices) that no row of the call
    matched; each is an updated item, so an undo restores it, and the file's measurement is the day's one live event
    of its kind. An entry a changed row's source id wrote is never one of them. "both" writes the file's rows beside
    the person's, for weigh-ins, sessions and cardio only: food and measurements are totals, never added to another
    source's. The choices and the revisions of the entries "file" deletes are part of the evidence.
    A bound row of every kind may carry a note (migration 0035): notes on the row, a food's on its own entry. One form
    for none: a checked row or food holds notes only with text (_noted), so a file read in before notes were kept has
    the same content and is still already there. A note past its limit refuses the row and is never cut here. With a
    source id, a changed note is changed content, as above. A row matched by its key or values writes nothing, its note
    included: the notes the matched entries lack are counted (_notes_left), and the summary says so (NOTES_LEFT_LINE).
    A Spotter export read back on the import page or in a chat (namespace spotter) may carry each cardio entry's own estimate,
    estimated_kcal and estimate_weight_kg: with both, the entry keeps them as the file has them, so a round trip leaves
    them as they were; with both sent blank it keeps none, as the export had none; with either left out, and for every
    other app's file, it is estimated from body weight now.
"""

import bisect
import hashlib
import json
import logging
from types import SimpleNamespace
import math
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, func, null, or_, select, update
from sqlalchemy.orm import selectinload

from app import db, fitness_store, formatting, import_store, links, measure_store, metrics, rules, users, weight_store
from app.models import FOOD_SOURCES, IMPORTED, Bodyweight, CardioEntry, FoodEntry, LiftSession, Measurement, User
from app.services import body, cardio, common, food, lifts, measurements, weight
from app.services.common import check_by, check_data, check_write_limit, exercises, is_key, lock_user, no_account
from app.services.entries import SESSION_NOTE

log = logging.getLogger(__name__)

KIND = "import"
ROWS = (1, 200)
ITEMS_MAX = 1_000          # set items and food entries together, in one call
IMPORT_LIMIT = common.IMPORT_LIMIT          # imported rows created in any IMPORT_HOURS, off the folded surface
FOLDED_IMPORT_LIMIT = common.FOLDED_IMPORT_LIMIT  # the same on the folded surface (import_store.folded), the owner's word
CHUNK = 500                # rows one INSERT writes on the folded surface (_write_many, _ledger)
IN_LIST = 500              # the most values one IN list of a read holds (P6): longer lists go in chunks of this many
IMPORT_HOURS = common.IMPORT_WINDOW_HOURS
LISTED = 50                # the most rows failed and day_taken each list
TIMES = (1, 20)
PROBLEMS_SHOWN = 3         # the most problems one row's message repeats
EARLIEST = rules.EARLIEST  # a reviewed weigh-in may be this old: before it, the year is a mistake
NO_TIME = datetime.min.replace(tzinfo=timezone.utc)  # sorts rows with no time; never compared with a real one
PROPOSED = ("rows", "from", "to", "units", "counts", "row_outcomes", "ranges", "weight_review", "summary")
BOTH_KINDS = ("bodyweight", "lift_session", "cardio_entry")  # "keep both": never for a total (food, a measurement)
ACTIVITIES = ("lift_session", "cardio_entry")  # two of these with other source ids are two, whatever their numbers

ORDER = ("bodyweight", "measurement", "lift_session", "food_entry", "cardio_entry")
MODELS = {"bodyweight": Bodyweight, "measurement": Measurement, "lift_session": LiftSession,
          "food_entry": FoodEntry, "cardio_entry": CardioEntry}
ROW_FIELDS = {
    "lift_session": ("sets", "notes"),
    "bodyweight": ("weight",),
    "measurement": ("measurement_kind", "value"),
    "food_entry": ("entries",),
    "cardio_entry": ("exercise", "minutes", "distance", "incline_pct", "speed", "avg_hr", "machine_kcal", "notes"),
}
SET_FIELDS = ("exercise", "weight", "reps", "times")
TIMED_SET_FIELDS = (*SET_FIELDS, "time_s", "distance_m", "distance", "units")  # a set on the import page (_check_lift, timed)
FOOD_FIELDS = ("description", "kcal", "meal")
# On the folded surface, page and chat alike (Stage 9, fix job F): what log keeps of a food, each as the file gives it.
BOUND_FOOD_FIELDS = (*FOOD_FIELDS, *rules.MACROS, "portion", "notes")
# A Spotter export read back (namespace spotter): who supplied the number, the macros' mark, and a saved or USDA food's
# amount and USDA id, as its food_entries.csv names them (_food_kept).
SPOTTER_FOOD_FIELDS = (*BOUND_FOOD_FIELDS, "source", "macros_estimated", "servings", "grams", "usda_fdc_id")
CALL_FIELDS = ("rows", "dry_run", "weight_unit", "distance_unit", "length_unit")
BOUND_FIELDS = (*CALL_FIELDS, "token", "source", "own")  # what a call takes on the folded surface
NAMESPACE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,31}")  # a source's namespace: the app, such as hevy
SPOTTER_SOURCE = "spotter"  # a Spotter export's own namespace, as the import page names it (import.js SHAPES)
SOURCE_ID = (1, 128)  # characters of a source id
UNITS = rules.UNITS  # the one table of factors, and its helpers below, are rules' (contract units.md, decision 15)
BODY_SIZES = tuple(k for k, (unit, *_rest) in rules.MEASUREMENTS.items() if unit == "cm")
NOUNS = {"bodyweight": ("weigh-in", "weigh-ins"), "measurement": ("measurement", "measurements"),
         "lift_session": ("lift session", "lift sessions"), "food_entry": ("food entry", "food entries"),
         "cardio_entry": ("cardio session", "cardio sessions")}
# A bound call's summary, when a row already there came with a note its entry does not have (_notes_left)
NOTES_LEFT_LINE = "The notes on {rows} already there were not added."
DATE_NOUNS = {"bodyweight": "weigh-ins", "measurement": "measurements", "lift_session": "sessions",
              "food_entry": "meals", "cardio_entry": "cardio sessions"}

DATE_FIX = "Give each row its date: YYYY-MM-DD, or its timestamp with its offset."
UNIT_FIX = "Use kg or lb for weight_unit, km or mi for distance_unit, cm or in for length_unit."
MEAL_FIX = "Give meal on each entry: breakfast, lunch, dinner or snack, as the export names it."
CARDIO_ESTIMATE_NOTE = "Calorie estimates for imported cardio use body weight now, as every earlier-dated entry's does."
NO_WEIGH_IN_NOTE = "No weigh-in yet, so imported cardio has no calorie estimate."

_AT = re.compile(r"^(Set|Entry) (\d+): ")
# A lift whose sets are not sets of reps, a hold, a carry or a sled, fails its row once a lift (exercise-list.md R11):
# the words after "Plank records time: ", and the fix. Time and distance in the import are a later change.
REPS_ONLY = ("an import takes sets of reps.", "Leave it out and tell the person.")


# ---------------------------------------------------------------- small pieces

def _count(n: int) -> str:
    return formatting.show(n, "count")


def _n(n: int, one: str, many: str) -> str:
    """'1 row', '214 rows': the count through the formatter, then the word."""
    return f"{_count(n)} {one if n == 1 else many}"


def _at(n: int, message: str) -> str:
    """'Row 4: ' before a message, or 'Row 4, set 2: ' where the message names its set or entry."""
    item, rest = _item_of(message)
    return f"{row_head(n, item)}: {rest}"


def _item_of(message: str) -> tuple[tuple[str, int] | None, str]:
    """(the set or entry a check's message names, as ("set", 2), or None; the message after it)."""
    m = _AT.match(message)
    return ((m.group(1).lower(), int(m.group(2))), message[m.end():]) if m else (None, message)


def row_head(n: int, item: tuple[str, int] | None = None) -> str:
    """'Row 4', or 'Row 4, set 2' where a refusal names its set or entry: where every refusal of a call starts. A
    refused row's place is kept beside its message (_failure's AT_KEY), so a page that says the row another way (the
    file's lines, import_file._at_line) reads the place, never the sentence."""
    return f"Row {n}" if item is None else f"Row {n}, {item[0]} {item[1]}"


# A refused row's place and its words after it ({"item": ["set", 2] or None, "rest": text}), kept beside its message
# for the import page (import_file._at_line). Never in an answer: _result leaves it out, as it leaves out entries and on.
AT_KEY = "at"
# A name Spotter does not know, in _check_rows' groups: the numbers of the sent rows that hold it, for the import page,
# which counts it in the file's rows (import_file.name_rows). Never in an answer: _result leaves it out.
SENT_KEY = "sent"


def _renamed(err: dict, old: str, new: str, fix: bool = True) -> dict:
    """A reused check's refusal with its field named as the import names it ('weight', not 'weight_kg'): in
    the message, and in the fix unless fix is False (where the old word is a unit, not the field)."""
    word = re.compile(rf"(?<![\w.]){re.escape(old)}(?![\w])")
    return {**err, "message": word.sub(new, err["message"]), "fix": word.sub(new, err["fix"]) if fix else err["fix"]}


# rules' converted, inward and call_unit, under the names this module has always used.
_converted, _inward, _call_unit = rules.converted, rules.inward, rules.call_unit

# Stone, on the folded surface only (Stage 9, job U): st, a weight in stones (14 lb, 6.35029318 kg, exactly), and
# st_lb, a weight in stones and pounds as one value, such as "12 st 4 lb", read as its pounds first (read_stones).
# Every other surface takes kg and lb alone, as before. A weigh-in sent in either keeps its original in pounds, exactly
# (weight_reading's original_unit holds kg or lb).
# rules' reader of stones and its names, as this module has always used them.
STONE, STONE_UNITS, STONES_AND_POUNDS = rules.STONE, rules.STONE_UNITS, rules.STONES_AND_POUNDS
WHOLE_STONES, read_stones = rules.WHOLE_STONES, rules.read_stones
STONE_FIX = ("Use kg, lb, st or st_lb for weight_unit (st_lb: stones and pounds as one value, such as 12 st 4 lb), km "
             "or mi for distance_unit, cm or in for length_unit.")


def _table(field: str) -> dict:
    """The units a field takes here: rules' table, and on the folded surface stone for a weight (STONE_UNITS)."""
    return {**UNITS[field], **STONE_UNITS} if field == "weight_unit" and import_store.folded() else UNITS[field]


def _unit_fix() -> str:
    return STONE_FIX if import_store.folded() else UNIT_FIX


def _pounds(value):
    """read_stones' first part: the pounds of a weight in stones and pounds, or what does not read as it came."""
    return read_stones(value)[0]


def _from_stones(raw: dict, unit: str | None, page: bool) -> tuple[dict, list[dict]]:
    """(the row with each weight sent in st_lb read as its pounds (read_stones), so lb's factor converts it; the
    refusals of those that do not read): a weigh-in's under the row's unit, and a set's under its own unit on the
    import page, else the row's. A refused weight is never checked as pounds: a refused weigh-in goes back with its
    weight as sent, and its row's weight check is skipped (_check_rows); a refused set goes on at 0, so its weight is
    refused once and its other faults are still said. Any other row as it came. Only the folded surface names st_lb
    (_table): anywhere else the row goes on as it came."""
    if not import_store.folded():
        return raw, []
    if raw.get("kind") == "bodyweight":
        if unit != "st_lb" or "weight" not in raw:
            return raw, []
        pounds, refused = read_stones(raw.get("weight"))
        return {**raw, "weight": pounds}, [refused] if refused else []
    if raw.get("kind") != "lift_session" or not isinstance(raw.get("sets"), list):
        return raw, []
    sets, errors = [], []
    for k, item in enumerate(raw["sets"], start=1):
        named = unit
        if page and isinstance(item, dict) and item.get("units") is not None:
            own, err = row_units(item.get("units"))
            named = own.get("weight_unit", unit) if err is None else unit
        if named == "st_lb" and isinstance(item, dict) and "weight" in item:
            pounds, refused = read_stones(item.get("weight"), f"Set {k}")
            errors += [refused] if refused else []
            item = {**item, "weight": 0 if refused else pounds}
        sets.append(item)
    return {**raw, "sets": sets}, errors


def _stone_source(value) -> str | None:
    """A weigh-in sent in st (STONE) as its pounds, exactly (14 a stone), for its original: None when not a number."""
    try:
        total = Decimal(str(value).strip()) * 14
    except (ArithmeticError, ValueError, TypeError):
        return None
    if not total.is_finite():
        return None
    return str(int(total)) if total == total.to_integral_value() else str(total.normalize())


def _weight_unit_said(err: dict, field: str, raw, factor: float, *args, **kwargs) -> dict:
    """_call_unit for a weight, with st named for a weight in stones (STONE: no unit of rules' own)."""
    if factor == STONE and "word" not in kwargs:
        kwargs["word"] = "st"
    return _call_unit(err, field, raw, factor, *args, **kwargs)


_SPEED_SENT = re.compile(r"^(speed_kmh \S+) does not match ")
# A speed out of range on a km call: "speed_kmh 70 is outside 0.1 to 60." lost its unit with the rename to speed.
_SPEED_RANGE = re.compile(r"^(speed_kmh \S+) is outside (\S+ to \S+)\.$")


def _speed_in_call_unit(err: dict, raw: dict, values: dict, factor: float, own: float | None = None) -> dict:
    """with_speed's two refusals on a mi call, in miles: otherwise they quote the converted distance and speed.
    On a km call the log function's words, with the speed sent given its unit, as on a mi call. own: the speed's own
    factor where its unit is not the distance's (SPEED_UNIT): each number is then quoted in the unit it was sent in,
    and the speed worked out in the speed's."""
    if own is not None and own != factor:
        return _speed_in_own_unit(err, raw, values, factor, own)
    if factor == 1.0:
        return {**err, "message": _SPEED_SENT.sub(r"\1 km/h does not match ", err["message"], count=1)}
    worked = metrics.speed(values["distance_km"], values["minutes"])
    shown = formatting.show(worked / factor, "speed", unit=False)
    ran = f"{rules.as_sent(raw.get('distance'))} mi in {formatting.field(values['minutes'], 'session_time')} minutes"
    if values.get("speed_kmh") is not None and "does not match" in err["message"]:
        return {**err, "message": f"speed {rules.as_sent(raw.get('speed'))} mi an hour does not match {ran}, "
                                  f"which is {shown} mi an hour."}
    lo, hi = _inward(rules.NUMBERS["speed_kmh"][:2], factor, "speed")
    return {**err, "message": f"{ran} is {shown} mi an hour, outside {lo} to {hi} mi an hour."}


def _speed_in_own_unit(err: dict, raw: dict, values: dict, factor: float, own: float) -> dict:
    """_speed_in_call_unit for a row whose distance and speed are in two units: one is km and the other mi."""
    worked = metrics.speed(values["distance_km"], values["minutes"])
    shown = formatting.show(worked / own, "speed", unit=False)
    an_hour = "km/h" if own == 1.0 else "mi an hour"
    ran = (f"{rules.as_sent(raw.get('distance'))} {'km' if factor == 1.0 else 'mi'} in "
           f"{formatting.field(values['minutes'], 'session_time')} minutes")
    if values.get("speed_kmh") is not None and "does not match" in err["message"]:
        return {**err, "message": f"speed {rules.as_sent(raw.get('speed'))} {an_hour} does not match {ran}, "
                                  f"which is {shown} {an_hour}."}
    lo, hi = _inward(rules.NUMBERS["speed_kmh"][:2], own, "speed")
    return {**err, "message": f"{ran} is {shown} {an_hour}, outside {lo} to {hi} {an_hour}."}


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _sent_name(name) -> str:
    """A missed name as unknown_names gives it: stripped text, or a value that is not text as a message quotes it."""
    return name.strip() if isinstance(name, str) else rules.quote(name)


def _name_key(name) -> str:
    return " ".join(name.split()).casefold() if isinstance(name, str) else ""


def _dry_run(value) -> tuple[bool | None, dict | None]:
    """True, false or left out (true). Anything else, text and 0 or 1 included, is refused: a write is never
    a guess."""
    if value is None or value is True:
        return True, None
    if value is False:
        return False, None
    return None, rules.error("invalid_field", f"dry_run '{rules.quote(value)}' is not true or false.",
                             "Send dry_run true to check the rows, or false to write them after the person has said yes.")


def _units(data: dict) -> tuple[dict, dict | None]:
    """The units the call named, each as the field's own key. A unit left out is not in it: never assumed."""
    chosen = {}
    for field in UNITS:
        table = _table(field)
        raw = data.get(field)
        if _blank(raw):
            continue
        key = raw.strip().casefold() if isinstance(raw, str) else None
        if key not in table:
            return {}, rules.error("invalid_unit", f"{field} '{rules.quote(raw)}' is not a unit Spotter takes.",
                                   _unit_fix())
        chosen[field] = key
    return chosen, None


# What each unit measures, in a refusal: "2 rows hold a weight."
UNIT_HELD = {"weight_unit": "a weight", "distance_unit": "a distance or a speed", "length_unit": "a body size"}


def _held_quantity(row, set_distance: bool = False) -> set[str]:
    """The units this row needs, from the row as sent: a weigh-in's or a set's weight, a cardio entry's distance
    or speed, a body size's value. A field left out or blank holds nothing. A row that is not what its kind
    takes needs nothing here: its own checks refuse it as before. set_distance (an assistant's bound import, fix
    job F): a set's distance, in the call's distance unit, needs distance_unit too."""
    if not isinstance(row, dict):
        return set()
    kind, needs = row.get("kind"), set()
    if kind == "bodyweight" and not _blank(row.get("weight")):
        needs.add("weight_unit")
    elif kind == "lift_session" and isinstance(row.get("sets"), list):
        if any(isinstance(x, dict) and not _blank(x.get("weight")) for x in row["sets"]):
            needs.add("weight_unit")
        if set_distance and any(isinstance(x, dict) and not _blank(x.get("distance")) for x in row["sets"]):
            needs.add("distance_unit")
    elif kind == "cardio_entry" and any(not _blank(row.get(f)) for f in ("distance", "speed")):
        needs.add("distance_unit")
    elif kind == "measurement" and not _blank(row.get("value")):
        measured, _ = rules.match_kind(row.get("measurement_kind"))
        if measured in BODY_SIZES:
            needs.add("length_unit")
    return needs


SPEED_UNIT = "speed_unit"  # a cardio row's own units only: km or mi (an hour), where its distance is in the other one


def row_units(value, kind=None) -> tuple[dict, dict | None]:
    """The import page only (Stage 9, the owner's ruling of 2026-12-20: units are converted on the server): the units a
    row, or a set of a session, names for its own numbers, as the person chose them for its file. ({}, None) when it
    names none; each field and unit as the call's own (_units). kind: the row's kind. A cardio row holds two numbers
    in units of distance, so it may name its speed's by itself (SPEED_UNIT): one unit for both could not carry metres
    beside miles an hour. With none, its speed is in its distance_unit, as before."""
    if value is None:
        return {}, None
    speed = kind == "cardio_entry"
    if not isinstance(value, dict) or set(value) - set(UNITS) - ({SPEED_UNIT} if speed else set()):
        return {}, rules.error("invalid_field", "units must name weight_unit, distance_unit or length_unit"
                               + (", or speed_unit for a cardio entry's speed." if speed else "."), _unit_fix())
    out, err = _units(value)
    if err is None and not _blank(value.get(SPEED_UNIT)):
        raw = value[SPEED_UNIT]
        key = raw.strip().casefold() if isinstance(raw, str) else None
        if key not in _table("distance_unit"):
            return {}, rules.error("invalid_unit", f"{SPEED_UNIT} '{rules.quote(raw)}' is not a unit Spotter takes.",
                                   "Use km or mi for speed_unit: the distance of the speed, an hour.")
        out[SPEED_UNIT] = key
    return out, err


def _missing_units(rows: list, units: dict, page: bool = False, set_distance: bool = False) -> dict | None:
    """missing_unit when the rows hold a quantity whose unit the call did not name: one refusal for every such
    unit, each with how many rows hold it. page (the import page): a row's or a set's own units name it too.
    set_distance: see _held_quantity."""
    held = {field: 0 for field in UNITS}
    for row in rows:
        own = (row_units(row.get("units"), row.get("kind"))[0] if page and isinstance(row, dict) else {})
        for field in _held_quantity(row, set_distance):
            if page and field == "weight_unit" and row.get("kind") == "lift_session":
                named = {**units, **own}
                if all(_blank(x.get("weight")) or "weight_unit" in {**named, **row_units(x.get("units"))[0]}
                       for x in row["sets"] if isinstance(x, dict)):
                    continue
            elif page and field in own:
                continue
            elif page and field == "distance_unit" and SPEED_UNIT in own and _blank(row.get("distance")):
                continue  # a speed alone, in its own unit
            held[field] += 1
    missing = [field for field in UNITS if held[field] and field not in units]
    if not missing:
        return None
    said = " ".join(f"{field} is missing, and {_n(held[field], 'row holds', 'rows hold')} {UNIT_HELD[field]}."
                    for field in missing)
    if len(missing) == 1:
        fix = f"Send {missing[0]} as the export writes it: {' or '.join(_table(missing[0]))}."
    else:
        fix = (f"Send {lifts._joined(missing)} as the export writes them: "
               + ", ".join(f"{field} {' or '.join(_table(field))}" for field in missing) + ".")
    fix += " If the export does not say which unit, ask the person. Spotter never assumes a unit."
    return rules.error("missing_unit", said, fix, missing_units=missing)


# ---------------------------------------------------------------- the date rule

def _date(raw, user, today: date, noun: str, lifetime: bool = False) -> tuple[date | None, dict | None]:
    """The stored date for a row's date: see the module notes. lifetime: a date more than two years back passes,
    for a row that is then reviewed."""
    if _blank(raw):
        return None, rules.error("missing_field", "date is missing.", DATE_FIX)
    if not isinstance(raw, str):  # a number such as 20261109 is not a date, whatever it reads as
        return None, rules.error("invalid_date", f"date '{rules.quote(raw)}' is not a date.", DATE_FIX)
    text = raw.strip()
    on = None
    # inputs.md decision 7: the date alone is YYYY-MM-DD (rules.ISO_DAY), and a timestamp starts with it. Any other
    # form, such as 20261116 or 2026-W01-1, is invalid_date.
    if rules.ISO_DAY.fullmatch(text):
        on = rules.to_date(text)
    elif rules.ISO_DAY.match(text):
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            moment = None
        if moment is not None:
            offset = moment.utcoffset()
            if offset is None:
                return None, rules.error("timestamp_without_offset", f"'{rules.quote(text)}' has no offset.",
                                         "Send the timestamp with its offset, such as +05:30, or the date alone "
                                         "when it is the person's local date.")
            try:
                on = moment.astimezone(users.zone_for(user.time_zone)).date() if offset == timedelta(0) \
                    else moment.date()
            except OverflowError:  # near year 1 or 9999 there is no local date: its own date is refused below
                on = moment.date()
    if on is None:
        _, err = rules.entry_date(text, today, noun)
        return None, {**err, "fix": DATE_FIX}
    kept, err = rules.entry_date(on, today, noun)
    if lifetime and err is not None and err["error"] == "date_too_old":
        if on >= EARLIEST:
            return on, None
        return None, rules.error("date_too_old", f"date {on.isoformat()} is before {EARLIEST.isoformat()}.",
                                 "Check the year.")
    return kept, err


def _utc_moment(raw) -> datetime | None:
    """The moment of a row's date sent in UTC, whose date is therefore the person's time zone's to say (_date); None
    for a date alone, or a timestamp with an offset of its own, whose date is its own whatever the zone."""
    text = raw.strip() if isinstance(raw, str) else ""
    if not rules.ISO_DAY.match(text) or rules.ISO_DAY.fullmatch(text):
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.utcoffset() == timedelta(0) else None


def _instant(raw: str) -> datetime | None:
    """Keep the source offset even when the person recorded it while travelling."""
    text = raw.strip()
    return None if rules.ISO_DAY.fullmatch(text) else datetime.fromisoformat(text)


def _unknown_fields(raw: dict, allowed: tuple, what: str, takes: str, where: str = "") -> list[dict]:
    at = f"{where}: " if where else ""
    return [rules.error("invalid_field", f"{at}'{rules.quote(k)}' is not a field of {what}.", f"{takes}.")
            for k in raw if k not in allowed]


def _check_lift(raw: dict, on, today, by_name: dict, factor: float,
                lifetime: bool = False, timed: float | None = None,
                own_units: bool = True) -> tuple[dict | None, list[dict], list]:
    """(checked, errors, missed names): a session through rules.check_session, set by set as sent, then
    times counted out. Weights are converted first. lifetime: the date was checked already, back to EARLIEST (a bound
    import), so check_session judges the sets on today's date and never the date's two years.
    timed (the import page only, Stage 9: the call's distance factor): R11's later change, read against real exports.
    A set may also carry time_s (whole seconds) and a distance, as distance_m (metres, as Spotter's own export and
    log name it) or as distance in the call's distance unit, and every lift is taken, each set checked by what its
    lift records (R6): a hold's time, a carry's distance and time. None, every other caller: sets of reps only (R11).
    Fix job F: timed on the whole folded surface, an assistant's bound import too, so a chat takes what the page takes.
    own_units: a set may name its own units (the page's row_units); an assistant's set takes the call's units only.
    A bound import (lifetime): a refused set is left out and the session's other sets go in, as a food row's other
    entries do (_check_food), with left_out saying which sets and why. The session is refused whole, as every other
    call's is, when no set of it is left, when what is wrong is not one set's (its note, its number of sets), and, the
    one special case, when a set names an exercise Spotter does not know: the answer to that is to choose the name and
    send the session again, and one already written without those sets would hold its day against it."""
    errors = []
    items = raw.get("sets")
    sent = items if isinstance(items, list) else []
    converted, times, missed, factors = [], [], [], []
    names = list(by_name)
    lo, hi = rules.SESSION_SETS
    if len(sent) > hi:  # as log_lifts refuses it: never a session cut short
        return None, [rules.error("sets_count_out_of_range", f"The session has {_count(len(sent))} set items. It needs "
                                  f"{lo} to {hi}.", f"Send {lo} to {hi} items a session: one a set, or one with times "
                                  "for sets that repeat.")], missed
    for k, item in enumerate(sent, start=1):
        item = item if isinstance(item, dict) else {}
        where = f"Set {k}"
        if timed is None:
            errors += _unknown_fields(item, SET_FIELDS, "a set", "A set takes: exercise, weight, reps, times", where)
        else:
            takes = TIMED_SET_FIELDS if own_units else tuple(f for f in TIMED_SET_FIELDS if f != "units")
            errors += _unknown_fields(item, takes, "a set", "A set takes: " + ", ".join(takes), where)
        count = 1
        if not _blank(item.get("times")):
            count, err = rules.number(item.get("times"), int, "times", where)
            if err is None and not TIMES[0] <= count <= TIMES[1]:
                err = rules.error("invalid_field", f"{where}: times {rules.as_sent(item.get('times'))} is outside "
                                  f"{TIMES[0]} to {TIMES[1]}.", f"Give times on set {k} from {TIMES[0]} to {TIMES[1]}.")
            if err:
                errors.append(err)
                count = 1
        times.append(count)
        weighed, far = factor, timed
        if timed is not None and item.get("units") is not None:  # the set's own units (row_units): the import page
            own, err = row_units(item.get("units"))
            if err:
                errors.append({**err, "message": f"{where}: {err['message']}"})
            weighed = _table("weight_unit")[own["weight_unit"]] if "weight_unit" in own else factor
            far = UNITS["distance_unit"][own["distance_unit"]] if "distance_unit" in own else timed
        factors.append(weighed)
        one = {"exercise": item.get("exercise"), "weight_kg": _converted(item.get("weight"), weighed),
               "reps": item.get("reps")}
        if timed is not None:
            one["time_s"], one["distance_m"] = item.get("time_s"), item.get("distance_m")
            if not _blank(item.get("distance")):
                if not _blank(item.get("distance_m")):
                    errors.append(rules.error("invalid_field", f"{where}: distance and distance_m are both sent.",
                                              f"Send one distance on set {k}."))
                km = rules.to_float(_converted(item.get("distance"), far))
                one["distance_m"] = item.get("distance") if km is None else km * 1000
        converted.append(one)
    if not isinstance(items, list):
        converted = items  # check_session refuses it in its own words
    _, sets, err = rules.check_session(today if lifetime else (on or today), converted, names, today, pounds=False,
                                       reps_only=REPS_ONLY if timed is None else None)
    if err:
        for e in err["errors"]:
            at = _AT.match(e["message"])
            if e["error"] == "weight_out_of_range" and at:
                k = int(at.group(2))
                lift = rules.match_exercise(converted[k - 1].get("exercise"), names)[0]
                tail = ": the help as a minus weight" if rules.takes_help(lift) else ", 0 for bodyweight"  # R6
                e = _weight_unit_said(e, "weight", sent[k - 1].get("weight"), factors[k - 1],
                                      rules.weight_range(lift), "weight_kg", f"Set {k}", tail)
            errors.append(_renamed(e, "weight_kg", "weight"))
        for e in err["errors"]:  # the set a missed name came from, by the number its message names
            at = _AT.match(e["message"]) if e["error"] == "unknown_exercise" else None
            if at:
                missed.append(_sent_name(converted[int(at.group(2)) - 1]["exercise"]))
    notes, err = common.entry_notes(raw)
    if lifetime and errors and err is None and not missed:
        rest = _good_sets(errors, times)
        if rest is not None:
            keep, places = rest
            row, errs, _ = _check_lift({**raw, "sets": [sent[k] for k in keep]}, on, today, by_name, factor, lifetime,
                                       timed, own_units)
            if row is not None:
                row["left_out"] = {"errors": errors, "entries": len(places), "part": (tuple(places), sum(times))}
                return row, [], missed
    errors += [err] if err else []
    if errors:
        return None, errors, missed
    expanded = [x for x, count in zip(sets, times) for _ in range(count)]
    if len(expanded) > hi:
        return None, [rules.error("sets_count_out_of_range",
                                  f"The session has {_count(len(expanded))} sets once times is counted. It needs {lo} "
                                  f"to {hi}.", f"Send at most {hi} sets a session, times counted.")], missed
    keyed = lifts.number_sets(expanded, by_name)
    return {"sets": expanded, "notes": notes, "keyed": keyed, "match": _set_match(keyed)}, [], missed


def _good_sets(errors: list[dict], times: list[int]) -> tuple[list[int], list[int]] | None:
    """(the places of the set items no refusal names, from 0; the places of the refused items' sets among the
    session's, times counted, from 0), or None when a refusal is not one set's or no set is left. Each refusal's set
    is the one its message names (_AT), as everywhere here."""
    named = [_AT.match(e["message"]) for e in errors]
    if not all(at and at.group(1) == "Set" for at in named):
        return None
    refused = {int(at.group(2)) - 1 for at in named}
    keep = [k for k in range(len(times)) if k not in refused]
    if not keep:
        return None
    starts = [sum(times[:k]) for k in range(len(times))]
    return keep, [starts[k] + n for k in sorted(refused) for n in range(times[k])]


def in_part(r: dict, out: bool = False):
    """A row's number for a count of the file's rows (summary_of's size): its n, or, of a session with some sets
    refused, (n, the places of the sets counted, how many it was sent with): the refused ones (out), or the rest."""
    n = r["row"] if out else r["n"]
    if not r.get("part"):
        return n
    places, total = r["part"]
    return n, places if out else tuple(k for k in range(total) if k not in set(places)), total


def _sets_out_said(places: tuple) -> str:
    these = "this set is" if len(places) == 1 else f"these {_count(len(places))} sets are"
    return f"Only {these} left out of the session."


def _set_match(sets) -> tuple:
    """A session's sets as a held session is matched by: (exercise id, set number, weight to 2 dp, reps, seconds,
    metres to 2 dp) each, sorted. Two holds that differ only in time are two sessions, as in the key."""
    return tuple(sorted((ex, n, round(w, 2), r, t, None if d is None else round(d, 2))
                        for ex, n, w, r, t, d in sets))


def _row_fields(kind: str, noted: tuple) -> tuple:
    """What a row of this kind takes beside its kind and date. noted: the kinds a bound call takes a note on, none on
    any other call. A food's note is its entry's own field (BOUND_FOOD_FIELDS), never the row's."""
    fields = ROW_FIELDS[kind]
    return (*fields, "notes") if kind in noted and kind != "food_entry" and "notes" not in fields else fields


def _noted(values: dict) -> dict:
    """{"notes": the note} of a checked row or food entry, or {} with none: the one form of "no note" in what a row's
    content is (_content), what is frozen of it (unit_values) and what is written (_write). The row builders read a
    missing one as "", so a part frozen before notes were kept is written with none."""
    return {"notes": values["notes"]} if values.get("notes") else {}


def _check_bodyweight(raw: dict, factor: float) -> tuple[dict | None, list[dict]]:
    if _blank(raw.get("weight")):
        lo, hi = rules.BODYWEIGHT_KG
        return None, [rules.error("missing_field", "weight is missing.",
                                  f"Give the weight in weight_unit: {lo} to {hi} kg once converted.")]
    kg, err = body.check_kg(_converted(raw.get("weight"), factor))
    if err:
        err = _renamed(err, "kg", "weight", fix=False) if err["message"].startswith("kg ") else err
        return None, [_weight_unit_said(err, "weight", raw.get("weight"), factor, rules.BODYWEIGHT_KG, "weigh_in")]
    if not weight_store.active():
        return {"kg": kg, "match": kg}, []
    kg = rules.to_float(_converted(raw.get("weight"), factor))  # unrounded: judged and stored as it is
    if factor == STONE:  # a weigh-in in stones keeps its original in pounds, exactly (weight_reading holds kg or lb)
        return {"kg": kg, "match": round(kg, 2), "source": {"lb": _stone_source(raw["weight"]) or raw["weight"]}}, []
    return {"kg": kg, "match": round(kg, 2), "source": {"kg" if factor == 1.0 else "lb": raw["weight"]}}, []


def _check_measurement(raw: dict, factor: float) -> tuple[dict | None, list[dict]]:
    if _blank(raw.get("measurement_kind")):
        return None, [rules.error("missing_field", "measurement_kind is missing.",
                                  f"Use one of: {', '.join(rules.MEASUREMENTS)}.")]
    kind, err = rules.match_kind(raw.get("measurement_kind"))
    if err:
        return None, [err]
    value = raw.get("value")
    if kind in BODY_SIZES:
        value = _converted(value, factor)
    value, err = rules.measurement_value(kind, value)
    if err:
        if kind in BODY_SIZES:
            err = _call_unit(err, kind, raw.get("value"), factor, rules.MEASUREMENTS[kind][1:3], "cm")
        return None, [err]
    unit = rules.MEASUREMENTS[kind][0]
    out = {"measurement_kind": kind, "value": value, "unit": unit, "match": (kind, float(value))}
    if measure_store.active():  # the number and unit as the export wrote them, kept beside the value
        sent_in = "in" if kind in BODY_SIZES and factor != 1.0 else unit
        text = str(raw["value"]).strip()  # as measure.record keeps it
        out["source"] = (text if 0 < len(text) <= 48 else str(value), sent_in)
    return out, []


def _check_food(s, user_id: int, raw: dict, bound: bool = False,
                spotter: bool = False) -> tuple[dict | None, list[dict]]:
    """Each entry through food._check_entry, as log_food checks it, with a meal required and no ids:
    the other app's own number, stored as you_said. bound (the folded surface, page and chat): an entry also takes
    protein_g, carbs_g, fat_g, portion and notes, kept as the file gives them, and spotter (a Spotter export) what
    _food_kept reads."""
    allowed = SPOTTER_FOOD_FIELDS if spotter else BOUND_FOOD_FIELDS if bound else FOOD_FIELDS
    items = raw.get("entries")
    lo, hi = food.ENTRIES
    if not isinstance(items, list) or not lo <= len(items) <= hi:
        count = len(items) if isinstance(items, list) else 0
        return None, [rules.error("invalid_field", f"entries holds {_count(count)}. It needs {lo} to {hi}.",
                                  "Send entries as a list: one object per food, each with description, kcal and meal.")]
    errors, checked, ordinals = [], [], []
    for k, item in enumerate(items, start=1):
        mine = _check_food_entry(s, user_id, item, allowed, bound, spotter, f"Entry {k}")
        if isinstance(mine, list):
            errors += mine
        else:
            checked.append(mine)
            ordinals.append(k)
    if errors and not (bound and checked):
        return None, errors
    # ordinals: each checked entry's place in the row as sent, from 1, aligned with entries and never inside one
    # (_content hashes the entries): an item's key past a refused entry keeps the file's order (P6)
    out = {"entries": checked, "ordinals": ordinals, "match": [_food_match(e) for e in checked]}
    if errors:  # bound: the day's other entries go in; the ones refused are left out, each with its reason (T-C)
        out["left_out"] = {"errors": errors, "entries": len(items) - len(checked)}
    return out, []


def _food_match(e: dict) -> tuple:
    """What a food entry is matched by: its meal, words and kcal."""
    return e["meal"], e["description"].casefold(), int(e["kcal"])


def _check_food_entry(s, user_id: int, item, allowed: tuple, bound: bool, spotter: bool, where: str):
    """One food entry of a row, checked as _check_food describes: the entry, or the list of its problems."""
    if not isinstance(item, dict):
        return [rules.error("invalid_field", f"{where}: an entry must be an object of named fields.",
                            "Send each entry with description, kcal and meal.")]
    bad = _unknown_fields(item, allowed, "an imported food entry",
                          "An imported food entry takes: " + ", ".join(allowed), where)
    if bad:
        return bad
    if _blank(item.get("meal")):
        return [rules.error("missing_field", f"{where}: meal is missing.", MEAL_FIX)]
    meal, err = rules.match_meal(item.get("meal"), where)
    if err:
        return [{**err, "fix": MEAL_FIX}]
    # The number and its words through log's own check, as a stated number: who supplied it is set after
    sent = {k: v for k, v in item.items() if k in BOUND_FOOD_FIELDS}
    entry, errs = food._check_entry(s, user_id, {**sent, "meal": meal}, where, meal, {})
    if entry is not None and bound:
        entry, errs = _food_kept(item, entry, spotter, where)
    if errs or entry is None:
        return errs
    return entry


FOOD_SOURCE_FIX = "Send source as Spotter's export writes it: " + ", ".join(FOOD_SOURCES) + ", or leave it out."
FOOD_AMOUNTS = {"servings": "saved_food", "grams": "usda", "usda_fdc_id": "usda"}  # each kept with this source only
FOOD_KEPT = (*rules.MACROS, "macros_estimated", "portion", *FOOD_AMOUNTS)  # written beside the number (_write)


def _food_beside(e: dict) -> dict:
    """What a checked food entry holds beside its number: each of FOOD_KEPT with a value, and its note."""
    return {**{k: e[k] for k in FOOD_KEPT if e.get(k) is not None}, **_noted(e)}


def _food_kept(item: dict, entry: dict, spotter: bool, where: str) -> tuple[dict | None, list[dict]]:
    """A food entry of a bound import, checked by log's rules as a stated number, given what the file says of it
    (Stage 9, fix job F). Nothing is estimated or worked out: each number is the file's.
    The macros' mark: null with no macro. Another app's macros are the file's numbers, so false. A Spotter export's
    mark is its own, true or false; left blank, true, as log reads a mark left out.
    Who supplied the number: another app's file, and a Spotter row with no source, stays you_said with estimated
    false, as an import always stored it: the model has no value for "from a file", and the entry's logged_by import
    says where it came from. A Spotter row keeps its source: you_said, claude_estimate (estimated true), saved_food
    with its servings, or usda with its grams and USDA id. The saved food's id is not kept: saved foods are not
    imported, so an id from another account names nothing here."""
    errors, out = [], dict(entry)
    held = any(out[m] is not None for m in rules.MACROS)
    out["macros_estimated"] = (True if held else None) if spotter else (False if held else None)
    if spotter and held and not _blank(item.get("macros_estimated")):
        mark = item["macros_estimated"]
        text = mark.strip().casefold() if isinstance(mark, str) else mark
        if text in (True, "true"):
            out["macros_estimated"] = True
        elif text in (False, "false"):
            out["macros_estimated"] = False
        else:
            errors.append(rules.error("invalid_field", f"{where}: macros_estimated '{rules.quote(mark)}' is not true or "
                                                       "false.", "Send macros_estimated as true or false, or leave it out."))
    source = None
    if spotter and not _blank(item.get("source")):
        source = item["source"].strip() if isinstance(item["source"], str) else item["source"]
        if source not in FOOD_SOURCES:
            errors.append(rules.error("invalid_field", f"{where}: source '{rules.quote(item['source'])}' is not one "
                                                       "Spotter writes.", FOOD_SOURCE_FIX))
            source = None
    for field, goes_with in FOOD_AMOUNTS.items():
        if _blank(item.get(field)):
            continue
        if source != goes_with:
            errors.append(rules.error("invalid_field", f"{where}: {field} goes only with source {goes_with}.",
                                      f"Leave {field} out, or send source {goes_with} with it."))
            continue
        if field == "usda_fdc_id":
            value = common.entry_id(item[field])
            err = None if value is not None else rules.error(
                "invalid_field", f"{where}: usda_fdc_id '{rules.quote(item[field])}' is not an id.",
                "Send the USDA id as the export writes it, or leave it out.")
        else:
            value, err = rules.bounded(field, item[field], where)
        if err:
            errors.append(err)
        else:
            out[field] = value
    if errors:
        return None, errors
    if source is not None:
        out["source"], out["estimated"] = source, source == "claude_estimate"
    return out, []


KEPT_ESTIMATE = {"estimated_kcal": (0, 5_000, "kcal"), "estimate_weight_kg": (*rules.BODYWEIGHT_KG, "goal_target")}
KEPT_ESTIMATE_FIX = ("Leave estimated_kcal and estimate_weight_kg out, and Spotter estimates the calories from body "
                     "weight now.")


def _estimate_most(s) -> int:
    """The largest estimate Spotter's own sum can make (cardio.estimate): the highest MET on Spotter's list, the
    heaviest body weight a weigh-in takes and the longest session a log takes. A Spotter export's own estimate is
    never refused for a bound meant for what a person types (KEPT_ESTIMATE's 5,000 kcal)."""
    from app.models import Exercise
    met = s.scalar(select(func.max(Exercise.met)).where(Exercise.user_id.is_(None), Exercise.kind == "cardio"))
    return max(KEPT_ESTIMATE["estimated_kcal"][1],
               metrics.cardio_kcal(float(met or 0), rules.BODYWEIGHT_KG[1], rules.NUMBERS["minutes"][1]))


def _kept_estimate(raw: dict, most: int | None = None) -> tuple[dict | None, list[dict]]:
    """A Spotter export's own calorie estimate for a cardio entry, read back on the import page (Stage 9): kept as the
    file has it, with the body weight it used, only when the row carries both. Both sent blank: the export's entry
    had none, and none is made ({both: None}). With either left out the entry is estimated as any other app's is,
    from body weight now. Each a number in its range: the kcal Spotter's own sum can make (most, _estimate_most), and
    a body weight a weigh-in can be (rules.BODYWEIGHT_KG)."""
    sent = {field: raw.get(field) for field in KEPT_ESTIMATE}
    if all(field in raw and isinstance(raw[field], str) and not raw[field].strip() for field in KEPT_ESTIMATE):
        # Both sent, both blank: the export's entry had no estimate (logged before any weigh-in), and none is made
        return dict.fromkeys(KEPT_ESTIMATE), []
    if any(_blank(value) for value in sent.values()):
        return None, []
    kept, errors = {}, []
    for field, value in sent.items():
        lo, hi, quantity = KEPT_ESTIMATE[field]
        if field == "estimated_kcal" and most is not None:
            hi = most
        number = rules.to_float(value)
        if number is None or not lo <= number <= hi:
            errors.append(rules.error("invalid_field", f"{field} '{rules.quote(value)}' is not a number from "
                                                       f"{rules.span(lo, hi, quantity)}.", KEPT_ESTIMATE_FIX))
        else:
            kept[field] = number
    return (None if errors else kept), errors


def _check_cardio(s, raw: dict, factor: float, activities: dict, user_id: int | None = None, estimate: bool = False,
                  speed: float | None = None) -> tuple[dict | None, list[dict], list]:
    """cardio.match_cardio, check_numbers and with_speed, as log_cardio runs them, distance converted. estimate: a
    Spotter export on the import page, whose own estimate a row may carry (_kept_estimate). speed: the factor of the
    speed's own unit (SPEED_UNIT); None, the distance's."""
    errors, missed = [], []
    speed = factor if speed is None else speed
    name = raw.get("exercise")
    key = (type(name).__name__, name if isinstance(name, str) else repr(name))  # as sent: the refusal echoes it
    if key not in activities:
        activities[key] = cardio.match_cardio(s, name, user_id)
    exercise, err = activities[key]
    if err:
        errors.append(err)
        if err["error"] == "unknown_exercise":
            missed.append(_sent_name(name))
    data = {f: raw.get(f) for f in cardio.NUMBER_FIELDS if f not in ("distance_km", "speed_kmh")}
    data["distance_km"] = _converted(raw.get("distance"), factor)
    data["speed_kmh"] = _converted(raw.get("speed"), speed)
    values, errs = cardio.check_numbers(data)
    for e in errs:
        if e["message"].startswith("distance_km "):
            e = _call_unit(e, "distance", raw.get("distance"), factor, rules.NUMBERS["distance_km"][:2], "km")
        elif e["message"].startswith("speed_kmh ") and speed == 1.0:  # the log function's words, with the unit
            e = {**e, "message": _SPEED_RANGE.sub(r"\1 km/h is outside \2 km/h.", e["message"], count=1)}
        elif e["message"].startswith("speed_kmh "):
            e = _call_unit(e, "speed", raw.get("speed"), speed, rules.NUMBERS["speed_kmh"][:2], "speed",
                           per="an hour")
        errors.append(_renamed(_renamed(e, "distance_km", "distance"), "speed_kmh", "speed"))
    notes, err = common.entry_notes(raw)
    errors += [err] if err else []
    kept = None
    if estimate:
        if ("most", "estimate") not in activities:  # read once a call
            activities[("most", "estimate")] = _estimate_most(s)
        kept, errs = _kept_estimate(raw, activities[("most", "estimate")])
        errors += errs
    if not errors:
        values, err = cardio.with_speed(values)
        if err:
            errors.append(_renamed(_speed_in_call_unit(err, raw, values, factor, speed), "speed_kmh", "speed"))
    if errors:
        return None, errors, missed
    given = {f: values[f] if not _blank(data.get(f)) else None for f in cardio.NUMBER_FIELDS}
    km = values["distance_km"]
    out = {"exercise": exercise, "values": values, "given": given, "notes": notes,
           "match": (exercise.id, round(values["minutes"], 1), None if km is None else round(km, 2))}
    if kept is not None:
        out["kept"] = kept
    return out, [], missed


def _failure(n: int, kind, on, raw_date, errors: list[dict], left_out: str = "") -> dict:
    """One failed row: its number, kind and date, the first problem's code, every problem's message up to
    PROBLEMS_SHOWN, what of the row is left out with it (left_out), and the closest names where a name missed."""
    if len(errors) == 1:
        item, rest = _item_of(errors[0]["message"])
    else:
        shown = " ".join(e["message"] for e in errors[:PROBLEMS_SHOWN])
        more = len(errors) - PROBLEMS_SHOWN
        item, rest = None, f"{_count(len(errors))} problems. {shown}" + (f" And {_count(more)} more." if more > 0 else "")
    rest += f" {left_out}" if left_out else ""
    out = {"row": n, "kind": kind if kind in ORDER else (rules.quote(kind) if isinstance(kind, str) else None),
           "date": on.isoformat() if on else (rules.quote(raw_date) if isinstance(raw_date, str) else None),
           "error": errors[0]["error"], "message": f"{row_head(n, item)}: {rest}",
           "fix": " ".join(dict.fromkeys(e["fix"] for e in errors[:PROBLEMS_SHOWN])),
           AT_KEY: {"item": list(item) if item else None, "rest": rest}}
    closest = next((e.get("closest") for e in errors if e["error"] == "unknown_exercise"), None)
    if closest is not None:
        out["closest"] = closest
    return out


# ---------------------------------------------------------------- what the person already holds

class _Held:
    """One kind's entries on the call's dates (live ones and soft-deleted imported ones), and this person's
    imported rows on any date that hold one of the call's keys. Each with its match value, and for an
    imported row the key it was stored under. live_days: (date, part) to a live entry, for "day taken". notes: the
    notes an entry holds, one at most, but a measurement day's (_held_events)."""

    # P6: indexed by (date, part, match), by (date, part), by key and by id, each index a list in the order the
    # entries were held, so every look-up returns the first match in that order, as the scan of entries did.

    def __init__(self, kind: str):
        self.kind = kind
        self.entries: list[dict] = []
        self.ids: set[int] = set()
        self.live_days: dict[tuple, dict] = {}
        self._by_match: dict[tuple, list[dict]] = {}
        self._by_day: dict[tuple, list[dict]] = {}
        self._by_key: dict = {}
        self._by_id: dict = {}

    def hold(self, held: dict) -> dict:
        """An entry held, last in the order, in every index."""
        self.entries.append(held)
        self._by_match.setdefault((held["date"], held["part"], held["match"]), []).append(held)
        self._by_day.setdefault((held["date"], held["part"]), []).append(held)
        self._by_key.setdefault(held["key"], []).append(held)
        self._by_id.setdefault(held["id"], []).append(held)
        return held

    def add(self, on: date, part, match, entry_id, live: bool, by_row: int | None = None, key: str | None = None,
            notes: tuple = ()) -> dict:
        held = self.hold({"date": on, "part": part, "match": match, "id": entry_id, "used": False, "by_row": by_row,
                          "key": key, "live": live, "notes": notes})
        if entry_id is not None:
            self.ids.add(entry_id)
        if live and (on, part) not in self.live_days:
            self.live_days[(on, part)] = held
        return held

    def find_key(self, key: str, consume: bool, origin: tuple | None = None) -> dict | None:
        """An imported row stored under this key, wherever the person has since moved, changed or deleted it. origin:
        a row's own source, which never matches an entry imported from another source id (_other)."""
        for held in self._by_key.get(key, ()):
            if not (consume and held["used"]) and not _other(held, origin):
                if consume:
                    held["used"] = True
                return held
        return None

    def take_id(self, entry_id: int) -> None:
        """The held entry with this id, taken (a bound row's own, by its source), so no other row matches it."""
        for held in self._by_id.get(entry_id, ()):
            held["used"] = True

    def drop(self, entry_id: int) -> None:
        """The deleted entry with this id held no more (drop_many of one id)."""
        self.drop_many((entry_id,))

    def drop_many(self, entry_ids) -> None:
        """The deleted entries with these ids held no more: ones an undo took back, which no row of a corrected file
        after the undo matches. A live one is never dropped. One pass over the entries and over each index list an
        entry dropped sits in, however many ids: dropping a large undo's entries one at a time rebuilt the list for
        each (P6 fix round, F3)."""
        gone = [h for entry_id in set(entry_ids) for h in self._by_id.get(entry_id, ()) if not h.get("live")]
        if not gone:
            return
        out = {id(h) for h in gone}
        self.entries = [h for h in self.entries if id(h) not in out]
        for index, key in ((self._by_match, lambda h: (h["date"], h["part"], h["match"])),
                           (self._by_day, lambda h: (h["date"], h["part"])), (self._by_key, lambda h: h["key"]),
                           (self._by_id, lambda h: h["id"])):
            for k in {key(h) for h in gone}:
                kept = [x for x in index.get(k, ()) if id(x) not in out]
                if kept:
                    index[k] = kept
                else:
                    index.pop(k, None)

    def find(self, on: date, part, match, consume: bool, origin: tuple | None = None,
             gone: bool = False) -> dict | None:
        """The first entry held on this day (and part) with this value. gone: a deleted one only."""
        for held in self._by_match.get((on, part, match), ()):
            if not (consume and held["used"]) and not _other(held, origin) and not (gone and held.get("live")):
                if consume:
                    held["used"] = True
                return held
        return None

    def on_day(self, on: date, part) -> list[dict]:
        """The entries held on this day (and part), in the order held."""
        return list(self._by_day.get((on, part), ()))


def _other(held: dict, origin: tuple | None) -> bool:
    """Whether a held entry came from another source id than the row's: then they are two activities, whatever their
    numbers (the owner's ruling, 2026-12-20). An entry or a row with no source id is never another one's."""
    return origin is not None and held.get("source") is not None and held["source"] != origin


def chunks(values) -> list[list]:
    """The values, sorted, in lists of at most IN_LIST: one IN list a query (P6)."""
    ordered = sorted(values, key=lambda v: (v is None, str(type(v)), v))
    return [ordered[start:start + IN_LIST] for start in range(0, len(ordered), IN_LIST)]


def _sources(s, user_id: int, held: dict) -> None:
    """Each held session's and cardio entry's source, (namespace, id), from the items that wrote it."""
    for kind in ACTIVITIES:
        ids = {h["id"] for h in held[kind].entries if h["id"] is not None}
        if not ids:
            continue
        Item = import_store.Item
        source = {}
        for some in chunks(ids):
            source.update({entry_id: (namespace, source_id) for entry_id, namespace, source_id in s.execute(
                select(Item.entry_id, Item.namespace, Item.source_id).where(
                    Item.user_id == user_id, Item.kind == kind, Item.entry_id.in_(some), Item.outcome == "written",
                    Item.source_id.is_not(None)))})
        for h in held[kind].entries:
            h["source"] = source.get(h["id"])


def _origin(r: dict) -> tuple | None:
    """A session's or cardio row's own source, (namespace, id), or None: what _other compares."""
    return (r["origin"]["namespace"], r["origin"]["id"]) if r.get("origin") and r["kind"] in ACTIVITIES else None


def _held(s, user_id: int, kind: str, dates: set, keys: set) -> _Held:
    LiftSession, _ = fitness_store.lifts()
    model = weight_store.model() if kind == "bodyweight" else fitness_store.pick(MODELS[kind])
    out = _Held(kind)
    if not dates:
        return out
    if kind == "measurement" and measure_store.active():
        return _held_events(s, user_id, out, dates, keys)
    def on_dates(some):
        return select(model).where(model.user_id == user_id, model.date.in_(some),
                                   or_(model.deleted_at.is_(None), model.logged_by == IMPORTED))

    def by_key(some):
        return select(model).where(model.user_id == user_id, model.logged_by == IMPORTED, model.dedupe_key.in_(some))

    # Every date chunk read, merged and sorted by id, then every key chunk the same: the order one query of each gave,
    # which find returns the first match of (P6)
    for query, values in ((on_dates, dates), (by_key, keys)):
        found = {}
        for some in chunks(values):
            statement = query(some)
            if kind == "lift_session":
                statement = statement.options(selectinload(LiftSession.sets))
            found.update((row.id, row) for row in s.scalars(statement.order_by(model.id)))
        for row in (found[k] for k in sorted(found)):
            if row.id in out.ids:
                continue
            live, key = row.deleted_at is None, row.dedupe_key if row.logged_by == IMPORTED else None
            notes = (getattr(row, "notes", ""),)  # the old weigh-in, measurement and food tables have none
            if kind == "bodyweight":
                out.add(row.date, None, round(row.kg, 2), row.id, live, key=key, notes=notes)
            elif kind == "measurement":
                out.add(row.date, row.kind, (row.kind, float(row.value)), row.id, live, key=key, notes=notes)
            elif kind == "lift_session":
                match = _set_match((x.exercise_id, x.set_number, x.weight_kg, x.reps, x.time_s, x.distance_m)
                                   for x in row.sets)
                out.add(row.date, None, match, row.id, live, key=key, notes=notes)
            elif kind == "food_entry":
                out.add(row.date, None, (row.meal, row.description.casefold(), int(row.kcal)), row.id, live, key=key,
                        notes=notes)
            else:
                km = None if row.distance_km is None else round(row.distance_km, 2)
                out.add(row.date, row.exercise_id, (row.exercise_id, round(row.minutes, 1), km), row.id, live, key=key,
                        notes=notes)
    return out


def _held_events(s, user_id: int, out: _Held, dates: set, keys: set) -> _Held:
    """_held for measurements on the new store. A live day is held as its value (measure_store.days), under the id
    of the event that decided it: a row matches when it gives that value. Each imported event of the call's dates
    and keys is held by its key, and a deleted one by its value too, so a row the person deleted never comes back.
    A day holds its events' notes, joined as an export read back brings them (Day.notes), and each by itself."""
    e = measure_store.Event
    for day in measure_store.days(s, user_id, start=min(dates), end=max(dates)):
        if day.date in dates:
            out.add(day.date, day.kind, (day.kind, float(day.value)), day.id, True,
                    notes=(day.notes, *(event.notes for event in day.events)))
    found = {}  # one query's rows, by date or by key, read in chunks (P6) and taken in id order
    for column, values in ((e.date, dates), (e.dedupe_key, keys)):
        for some in chunks(values):
            found.update((row.id, row) for row in s.scalars(select(e).where(
                e.user_id == user_id, e.logged_by == IMPORTED, column.in_(some))))
    for row in (found[k] for k in sorted(found)):
        match = (row.kind, float(row.value)) if row.deleted_at is not None else None
        out.hold({"date": row.date, "part": row.kind, "match": match, "id": row.id, "used": False,
                  "by_row": None, "key": row.dedupe_key, "notes": (row.notes,)})
    return out


def _row_key(r: dict) -> str:
    """The key this row is stored under when written whole: its own kind's (lifts.session_key, body.weigh_in_key,
    measurements.measurement_key, food.entry_key over the row's entries, cardio.cardio_key)."""
    kind, on = r["kind"], r["date"]
    if kind == "bodyweight":
        return body.weigh_in_key(on, r["kg"])
    if kind == "measurement":
        return measurements.measurement_key(on, r["measurement_kind"], r["value"])
    if kind == "lift_session":
        return lifts.session_key(on, r["notes"], r["keyed"])
    if kind == "food_entry":
        return food.entry_key(on, [food.entry_tuple(e) for e in r["entries"]])
    return cardio.cardio_key(on, r["exercise"].id, r["given"])


def _imported_since(s, user_id: int, since: datetime) -> list[datetime]:
    """When each imported row of this person created since then was made, oldest first, over the five
    entry tables, deleted ones included. With the new weight store active, over both weight tables: a row
    imported just before the switch still counts. So for sessions, food and cardio on the new stores (fitness_store):
    both generations count."""
    times = []
    for query in imported_queries(user_id, since):
        times += s.scalars(query)
    return sorted(times)


def imported_queries(user_id: int, since: datetime) -> list:
    """The selects _imported_since reads, created_at of this person's imported rows since then, one a table (P6: a
    part's write counts them and reads the one time it waits for, never the list, import_parts._wait_at)."""
    return [select(model.created_at.label("at")).where(model.user_id == user_id, model.logged_by == IMPORTED,
                                                       model.created_at >= since)
            for model in sorted({*MODELS.values(), *map(fitness_store.pick, MODELS.values()), weight_store.model(),
                                 measure_store.model()}, key=lambda m: m.__tablename__)]


# ---------------------------------------------------------------- the import

def import_entries(user_id: int, data: dict | None, by: str, *, hold_for: timedelta | None = None) -> dict:
    """Bring rows over from another app. Returns {kind: "import", dry_run, rows, from, to, units, counts,
    row_outcomes, ranges, day_taken, failed, unknown_names, more_failed, more_day_taken,
    imported_last_24h, import_limit, within_import_limit, summary, links[, note][, weight_review]} or
    {error, message, fix[, proposal, change, expires_at]}. With hold_for, the preview with its proposal and
    expires_at. See the module notes."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    if by == "claude" and hold_for is None and import_store.folded():
        return _bound(user_id, data, by)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if weight_store.active() and not weight._allowed(s, user, by):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        refused = _refused_whole(s, user, data)
        if refused:
            return refused
        dry, _ = _dry_run(data.get("dry_run"))
        units, _ = _units(data)
        if weight_store.active():
            return _reviewed(s, user, data["rows"], dry, units, by, hold_for)
        return _run(s, user, data["rows"], dry, units)


def confirm_weight(s, user, data: dict, evidence: str) -> dict:
    """weight.resolve's half for an import: the rows of its proposal, written if they still read as they did when
    they were shown. The lock, the account, its rights and the write limit are checked there. A bound preview's
    proposal never comes here: weight.resolve leaves it (bound_token)."""
    sent = json.loads(data["sent"])
    return _run(s, user, sent["rows"], False, sent["units"], approved=evidence)


# ---------------------------------------------------------------- the folded surface: a bound import (Stage 9)

def _words():
    from app import agent_text  # the folded surface's words; imported once that surface is in use
    return agent_text


def _digest(rows, units: dict, source) -> str:
    """SHA-256 of the rows, the units and the call's source as sent: the batch's source_digest."""
    text = json.dumps({"rows": rows, "units": units, "source": source}, sort_keys=True, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _proposal(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _namespace(value) -> str | None:
    """A source namespace as stored: stripped and casefolded, or None when it is not one."""
    if not isinstance(value, str):
        return None
    text = value.strip().casefold()
    return text if NAMESPACE.fullmatch(text) else None


def _call_source(value) -> tuple[str | None, dict | None]:
    """The call's source: the namespace of every row that names none. Left out: None."""
    if _blank(value):
        return None, None
    namespace = _namespace(value)
    if namespace is None:
        return None, rules.error("invalid_field", *_words().IMPORT_SOURCE_NAMESPACE)
    return namespace, None


def _row_source(raw, call_namespace: str | None) -> tuple[dict | None, dict | None]:
    """A row's source: {namespace, id}, its namespace the row's own or the call's. Left out: None."""
    if raw is None:
        return None, None
    words = _words()
    if not isinstance(raw, dict) or set(raw) - {"namespace", "id"}:
        return None, rules.error("invalid_field", *words.IMPORT_SOURCE_SHAPE)
    namespace = _namespace(raw["namespace"]) if "namespace" in raw else call_namespace
    if namespace is None:
        return None, rules.error("invalid_field", *words.IMPORT_SOURCE_NAMESPACE)
    found = raw.get("id")
    text = str(found).strip() if isinstance(found, (str, int)) and not isinstance(found, bool) else ""
    if not SOURCE_ID[0] <= len(text) <= SOURCE_ID[1]:
        return None, rules.error("invalid_field", *words.IMPORT_SOURCE_ID)
    return {"namespace": namespace, "id": text}, None


def _own_kinds(rows) -> dict[str, str]:
    """Each exercise name the rows hold, by its name_key: lift for a lift session's set, cardio for a cardio row."""
    found = {}
    for raw in rows if isinstance(rows, list) else []:
        if not isinstance(raw, dict):
            continue
        if raw.get("kind") == "lift_session" and isinstance(raw.get("sets"), list):
            for item in raw["sets"]:
                if isinstance(item, dict) and isinstance(item.get("exercise"), str):
                    found.setdefault(rules.name_key(item["exercise"]), "lift")
        elif raw.get("kind") == "cardio_entry" and isinstance(raw.get("exercise"), str):
            found.setdefault(rules.name_key(raw["exercise"]), "cardio")
    return found


def _own_records(rows) -> dict[str, str]:
    """What each lift name's sets in the rows show it records, by its name_key, as the import page reads a file's
    sets (import.js ownRecords): reps when any set has reps, else distance and time when any has a distance, else
    time when any has a time, else reps."""
    shown: dict[str, set] = {}
    for raw in rows if isinstance(rows, list) else []:
        if isinstance(raw, dict) and raw.get("kind") == "lift_session" and isinstance(raw.get("sets"), list):
            for item in raw["sets"]:
                if isinstance(item, dict) and isinstance(item.get("exercise"), str):
                    seen = shown.setdefault(rules.name_key(item["exercise"]), set())
                    seen.update(f for f in ("reps", "distance", "time_s") if not _blank(item.get(f)))
                    if not _blank(item.get("distance_m")):
                        seen.add("distance")
    return {key: "reps" if "reps" in seen else "distance and time" if "distance" in seen
            else "time" if "time_s" in seen else "reps" for key, seen in shown.items()}


def _keep_own(user_id: int, value, rows, by: str) -> dict:
    """own (Stage 9, package PX-B): each name the person said to keep as their own exercise, made before the rows are
    read, a lift as one that records what its sets show (_own_records, fix job F: as the page makes one), a cardio
    name as an activity."""
    from app.services import exercises_own
    names, err = exercises_own.sent_names(value, "own")
    if err:
        return err
    kinds, records = _own_kinds(rows), _own_records(rows)
    wanted = []
    for name in names:
        kind = kinds.get(rules.name_key(name))
        if kind is None:
            return exercises_own.unused("own", name, "rows")
        wanted.append((name, kind, records.get(rules.name_key(name), "reps") if kind == "lift" else None, None))
    return exercises_own.keep_named(user_id, wanted, by)


def _bound(user_id: int, data: dict, by: str) -> dict:
    """import_entries on the folded surface, by an assistant: a preview with its token, a write bound to one, or with
    none a fresh preview and missing_field. See the module notes. own: the names to keep as the person's own, made
    first (_keep_own); a name the rows miss is then offered to keep (rules.OFFER), only on the person's say."""
    if "own" not in data:
        with rules.offering(_words().OWN_IMPORT_FIELD):
            return _bound_work(user_id, data, by)
    from app.services import exercises_own
    data = dict(data)
    wanted = data.pop("own")

    def work():
        # One transaction under the account lock (exercises_own.all_or_none): a call refused whole, for its unit, its
        # source or anything else, leaves none of the names it asked to keep made.
        offered = _offered(user_id, data, wanted)
        if offered is not None:
            return offered
        over = _own_over(user_id, wanted, data.get("rows"))
        if over is not None:
            # More new own exercises than the person has room for (exercises_own.CAP): nothing is made, and the rows
            # are previewed as they stand, that preview kept with its token; the answer names each name and the ways
            # on, so one more call with the person's choices goes through (the owner's rule: never turned away).
            out = _bound_work(user_id, {k: v for k, v in data.items() if k != "token"} | {"dry_run": True}, by)
            if "error" in out:
                return out
            code, message, fix = _words().OWN_CAP
            count = formatting.show
            return {**rules.error(code, message.format(
                adds=count(over["adds"], "count"), room=count(over["room"], "count"),
                most=count(over["most"], "count"), held=count(over["held"], "count"),
                names=", ".join(f"'{rules.quote(n)}'" for n in over["names"])),
                fix.format(page=links.page("settings") + "/exercises")), **out}
        kept = _keep_own(user_id, wanted, data.get("rows"), by)
        if "error" in kept:
            return kept
        with rules.offering(_words().OWN_IMPORT_FIELD):
            out = _bound_work(user_id, data, by, own=wanted, made=_made_record(kept["made"]))
        if kept["said"] and isinstance(out.get("summary"), str):
            out = {**out, "summary": " ".join([*kept["said"], out["summary"]])}
        return out
    # A write sent with no token answers an error that carries the preview it made: that one is kept, names and all.
    return exercises_own.all_or_none(user_id, work, refused=lambda out: "error" in out and "token" not in out)


def _own_over(user_id: int, value, rows) -> dict | None:
    """{adds, room, held, most, names} when own's names would make more new own exercises than the person has room
    for, as the import page counts them (import_file._new_own, _room): a name of theirs already, or one Spotter's list
    takes, adds none. None otherwise, and when own is not a list of names the rows hold: _keep_own refuses that."""
    from app.services import exercises_own, import_file
    names, err = exercises_own.sent_names(value, "own")
    kinds = _own_kinds(rows)
    if err or any(rules.name_key(n) not in kinds for n in names):
        return None
    wanted = [{"name": n, "kind": kinds[rules.name_key(n)]} for n in names]
    with db.session_scope() as s:  # the caller's transaction, under the account lock (all_or_none)
        places = import_file._new_own(s, user_id, wanted)
        held, room = import_file._room(s, user_id)
    if len(places) <= room:
        return None
    return {"adds": len(places), "room": room, "held": held, "most": exercises_own.CAP,
            "names": [rules.keepable(wanted[at]["name"]) or wanted[at]["name"] for at in places]}


def _own_keys(value) -> list[str]:
    """own as sent, as the name keys a preview binds: sorted, each once; [] when it is not a list of names."""
    names = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return sorted({rules.name_key(n) for n in names if isinstance(n, str) and rules.name_key(n)})


def _offered(user_id: int, data: dict, wanted) -> dict | None:
    """A write that sends a token and own: refused, nothing made, when own names an exercise its preview did not keep
    (ruling 4: the yes is bound to the list of own exercises the preview showed). None: go on."""
    dry, _ = _dry_run(data.get("dry_run"))
    token = data.get("token")
    if dry or not is_key(token):
        return None
    with db.session_scope() as s:
        row = s.execute(select(weight_store.pending.c.payload).where(
            weight_store.pending.c.user_id == user_id, weight_store.pending.c.token == token)).first()
    if row is None:
        return None  # an ended token: the write's own path answers it
    try:
        shown = json.loads(row.payload).get("own") or []
    except (TypeError, ValueError, AttributeError) as unread:  # the call is refused below, as for other names
        log.warning("An import preview's stored names could not be read: %s", type(unread).__name__)
        shown = []
    if set(_own_keys(wanted)) <= set(shown):
        return None
    return rules.error(*_words().IMPORT_TOKEN_OTHER_OWN)


def _made_record(made: list[dict]) -> dict | None:
    """What an assistant's preview made of the person's exercises, as the import page records a preview's (import_file
    _keep_names): taken back when the preview is cancelled or ends unpublished."""
    record = {"exercises": [], "shown": [], "aliases": [], "hide": []}
    for item in made or []:
        record["shown" if item.get("brought_back") else "exercises"].append([item["id"], item["revision"]])
    return record if any(record.values()) else None


def _bound_work(user_id: int, data: dict, by: str, own=None, made: dict | None = None) -> dict:
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, by):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        refused = _refused_whole(s, user, data, BOUND_FIELDS)
        if refused:
            return refused
        namespace, err = _call_source(data.get("source"))
        if err:
            return err
        dry, _ = _dry_run(data.get("dry_run"))
        units, _ = _units(data)
        token = data.get("token")
        if not dry and token is not None:
            return _by_token(s, user, data, units, namespace, by, token)
        out = _preview(s, user, data["rows"], units, namespace, by, own=own, made=made)
        if dry or "error" in out:
            return out
        return {**rules.error(*_words().IMPORT_TOKEN_ASKED, field="token"), **out}


def _preview(s, user, rows: list, units: dict, namespace: str | None, by: str, *, own=None,
             made: dict | None = None) -> dict:
    """A bound preview: the rows decided as a write would decide them, nothing written, a staged batch and a token
    bound to the evidence they were decided on. own: the names the call kept as the person's own, bound to the token
    (_offered); made: what the call made of them, the batch's record, taken back if it is cancelled or ends."""
    bound = {"namespace": namespace}
    out = _run(s, user, rows, True, units, bound=bound)
    if "error" in out:
        return out
    now = db.utcnow()
    digest = _digest(rows, units, namespace)
    batch = import_store.Batch(user_id=user.id, namespace=_batch_namespace(namespace, bound["decided"]),
                               source_digest=digest, status="staged", created_at=now, expires_at=now + weight.HOLD,
                               made=json.dumps(made, separators=(",", ":")) if made else None,
                               **_six(bound["decided"], bound["failed"]))
    s.add(batch)
    s.flush()
    payload = {"operation": KIND, "sent": json.dumps({"rows": rows, "units": units, "source": namespace}, default=str),
               "batch": batch.id, "digest": digest, "own": _own_keys(own)}
    token, ends = weight.pend(s, user, by, payload, bound["evidence"])
    batch.proposal, batch.expires_at = _proposal(token), ends
    return {**out, "token": token, "expires_at": ends.isoformat(), "batch": _batch_out(batch)}


def _by_proposal(s, user, token: str):
    """This account's batch of this token, its row held (FOR UPDATE) until the transaction ends, so the sweep cannot
    delete it meanwhile: it waits, then finds the batch no longer staged. None when there is none: another
    account's, or one the sweep or an erasure took."""
    return s.scalar(select(import_store.Batch).where(import_store.Batch.user_id == user.id,
                                                     import_store.Batch.proposal == _proposal(token))
                    .with_for_update())


def _settle(s, batch, status: str) -> None:
    """A staged batch set to status by its row, not by the loaded object: a batch gone meanwhile changes nothing, and
    never fails the call."""
    table = import_store.batches
    s.execute(update(table).where(table.c.user_id == batch.user_id, table.c.id == batch.id,
                                  table.c.status == "staged").values(status=status)
              .execution_options(synchronize_session=False))


def _by_token(s, user, data: dict, units: dict, namespace: str | None, by: str, token) -> dict:
    """A write that sends a preview's token: exactly that preview's rows, or nothing."""
    words = _words()
    if not is_key(token):
        return rules.error(*words.IMPORT_TOKEN_EXPIRED)
    batch = _by_proposal(s, user, token)
    if batch is not None and batch.status == "published":
        progress = _being_written(s, user, batch)
        if progress is not None:  # P6: accepted and still being written in parts: how far it is
            return progress
    if batch is not None and batch.status in ("published", "undone"):
        return {**rules.error(*(words.IMPORT_DONE if batch.status == "published" else words.IMPORT_UNDONE)),
                "batch": _batch_out(batch)}
    if batch is None or batch.status != "staged":
        return rules.error(*words.IMPORT_TOKEN_EXPIRED)
    if batch.source_digest != _digest(data["rows"], units, namespace):  # not the rows it showed: the token stands
        return rules.error(*words.IMPORT_TOKEN_OTHER_ROWS)
    item = weight.take(s, user, token, by)
    if item is None:
        _end(s, user, batch)
        return rules.error(*words.IMPORT_TOKEN_EXPIRED)
    return _publish(s, user, json.loads(item.payload), item.evidence, batch)


def _end(s, user, batch) -> None:
    """A chat preview's batch ended unpublished (expired): what its preview made taken back first, as a page
    preview's is (import_file._undoes)."""
    from app.services import import_file
    import_file._undoes(s, user.id, batch)
    _settle(s, batch, "expired")


def _publish(s, user, payload: dict, evidence: str, batch) -> dict:
    """The rows of a bound preview, written as they were decided, with their batch and items, or nothing at all:
    proposal_expired when anything they were decided on has changed, too_many_imported past the import limit. The
    proposal is spent by then; the lock, the account, its rights and the write limit are checked by the caller, and
    the batch's row is held (_by_proposal)."""
    words = _words()
    sent = json.loads(payload["sent"])
    bound = {"namespace": sent.get("source"), "batch": batch}
    out = _run(s, user, sent["rows"], False, sent["units"], approved=evidence, bound=bound)
    if "defer" in out:  # P6: accepted whole and written in parts after this call
        return _accepted(s, user, sent, batch, out["defer"])
    if "error" in out:
        _end(s, user, batch)  # the proposal is spent: a new preview starts afresh
        return rules.error(*words.IMPORT_TOKEN_EXPIRED) if out["error"] == "proposal_expired" else out
    from app.services import import_file
    import_file.published(s, user.id, batch, sent["rows"])
    return {**out, "batch": _batch_out(batch)}


def _accepted(s, user, sent: dict, batch, decision) -> dict:
    """A chat yes past the window, over the limit, or behind an unfinished import (P6, section 6.3): the plan built
    from the decision just checked, bound with no token (the call took its own), and accepted, in this transaction;
    nothing is written here. The answer: the call's fields as decided, with dry_run false, no token, the batch
    published, the summary IMPORT_ACCEPTED and accepted true."""
    from app.services import import_parts
    meta = {"units": sent["units"], "source": sent.get("source"), "left_out": []}
    try:
        plan = import_parts.prepare(s, user, batch, sent["rows"], meta, [], decision=decision)
    except import_parts.Refused as large:
        _end(s, user, batch)
        return rules.error("invalid_field", large.words, "Leave that day out of the rows, and send the rest.")
    import_parts.bind(s, user, batch, plan, "claude", token=False)
    receipt = import_parts._accept(s, user, batch, plan.version, "claude", rows=sent["rows"])
    if receipt.error is not None:  # not expected in the request that bound it: nothing was accepted
        _end(s, user, batch)
        return rules.error(*_words().IMPORT_TOKEN_EXPIRED)
    return {**decision.out, "dry_run": False, "token": None, "batch": _batch_out(batch),
            "summary": _accepted_words(user, receipt, plan.window), "accepted": True}


def _accepted_words(user, receipt, window) -> str:
    """The summary of a chat yes accepted to be written in parts, as the runner will write it: behind an earlier
    import of the account (queued), all of it now, all of it once the 24-hour window lets it in, or part now and the
    rest then. window: the plan's (import_parts.Window), worked out in this transaction from the times accept reads."""
    from app.services import import_parts
    words = _words()

    def counted(n: int) -> str:
        return f"{_count(n)} {'entry' if n == 1 else 'entries'}"

    entries = counted(receipt.entries)
    if receipt.state == "queued":
        return words.IMPORT_ACCEPTED_QUEUED.format(entries=entries)
    if not window.later or window.next_at is None:
        return words.IMPORT_ACCEPTED_NOW.format(entries=entries)
    when = import_parts.when_words(window.next_at, user.time_zone)
    if not window.now:
        return words.IMPORT_ACCEPTED.format(entries=entries, next_at=when)
    return words.IMPORT_ACCEPTED_SPLIT.format(entries=entries, now=_count(window.now), later=_count(window.later),
                                              next_at=when)


def _being_written(s, user, batch) -> dict | None:
    """A token sent again after its yes was accepted, while its import is being written in parts (P6): how far it
    is, written of entries, with the batch. None for a batch with no run, or one whose run has ended."""
    from app.services import import_parts
    progress = import_parts.progress(s, user.id, batch.id)
    if progress is None or progress.state in ("done", "stopped"):
        return None
    words = _words()
    message = words.IMPORT_PROGRESS.format(written=_count(progress.entries_written),
                                           entries=_count(progress.entries_total))
    return {**rules.error(words.IMPORT_DONE[0], message, words.IMPORT_DONE[2]), "batch": _batch_out(batch)}


def cancel(user_id: int, token, by: str) -> dict:
    """A bound preview set aside, on the folded surface: its token spent and its batch cancelled, nothing written.
    {cancelled: true, batch, summary}, or proposal_expired when the token is not a staged batch of this account's,
    and then nothing changes. The only way besides a write that takes an import's token: log's confirm and cancel
    leave it (weight.resolve). No assistant function calls it yet: a later page does."""
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, by):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        if not import_store.folded() or not is_key(token):
            return rules.error(*_words().IMPORT_TOKEN_EXPIRED)
        batch = _by_proposal(s, user, token)
        if batch is None or batch.status != "staged" or weight.take(s, user, token, by) is None:
            return rules.error(*_words().IMPORT_TOKEN_EXPIRED)  # a staged batch left is the sweep's once it ends
        from app.services import import_file
        import_file._undoes(s, user.id, batch)  # what its preview made, taken back as a page preview's is
        batch.status = "cancelled"
        s.flush()
        return {"cancelled": True, "batch": _batch_out(batch), "summary": _words().IMPORT_CANCELLED}


def _batch_namespace(namespace: str | None, decided: list[dict]) -> str | None:
    """The batch's namespace: the call's, or the one namespace every sourced row names, or none."""
    if namespace is not None:
        return namespace
    named = {r["origin"]["namespace"] for r in decided if r.get("origin")}
    return named.pop() if len(named) == 1 else None


def _six(decided: list[dict], failed: list[dict]) -> dict:
    """The batch's six counts, in rows: ready to write, duplicate (already there), changed, ambiguous (a day already
    held), excluded (none yet: a later file step chooses rows) and invalid (refused)."""
    outcomes = {"written": 0, "already_there": 0, "changed": 0, "day_taken": 0}
    for r in decided:
        outcomes[r["outcome"]] += 1
    return {"ready": outcomes["written"], "duplicate": outcomes["already_there"], "changed": outcomes["changed"],
            "ambiguous": outcomes["day_taken"], "excluded": 0, "invalid": len(failed)}


def _batch_out(batch) -> dict:
    return {"id": batch.id, "status": batch.status, "counts": {name: getattr(batch, name) for name in import_store.COUNTS}}


def _ledger(s, user, decided: list[dict], failed: list[dict], batch, now: datetime, removed=()) -> None:
    """The published batch, and one item for each entry written: its kind, id and revision as committed, the row's
    source, occurrence and content key; and one updated item for each entry a held day's "file" choice deleted
    (removed), with its revision before. The batch's excluded count is the page's, kept. In the write's own
    transaction. Written CHUNK items to a statement, in this order (CHUNK 0: one at a time, through the ORM). P6: each
    written item keeps its row's place (position, the row's n as sent, and ordinal, a food entry's place in its row
    from 1, else 0) and its plan group (grp, groups); an updated item its group."""
    written = []
    numbered = groups(decided)
    for r in decided:
        if r["outcome"] != "written":
            continue
        source = r.get("origin") or {}
        food = r["kind"] == "food_entry"
        for part, row in enumerate(r["rows"] if food else [r["row"]]):
            written.append(dict(user_id=user.id, batch_id=batch.id, namespace=source.get("namespace"),
                                source_id=source.get("id"), part=part, occurrence=r["occurrence"],
                                content=r["content"], outcome="written", kind=r["kind"], entry_id=row.id,
                                revision=row.revision, position=r["n"],
                                ordinal=r["unmatched_ordinals"][part] if food else 0, grp=numbered.get(day_key(r))))
    for kind, entry_id, prior, revision, key in removed:
        written.append(updated_item(user.id, batch.id, kind, entry_id, prior, revision, numbered.get(key)))
    if CHUNK:
        _insert(s, import_store.items, written, serial=True)
    else:
        s.add_all(import_store.Item(**item) for item in written)
    for name, value in _six(decided, failed).items():
        if name != "excluded":  # rows a file's page left out before they were sent: none on any other path
            setattr(batch, name, value)
    batch.status, batch.published_at = "published", now
    s.flush()


def updated_item(user_id: int, batch_id: int, kind: str, entry_id: int, prior: int, revision: int, grp) -> dict:
    """The item of an entry a held day's "file" choice deleted in its day's place: its revision before and after."""
    content = hashlib.sha256(json.dumps(["replaced", kind, entry_id]).encode("utf-8")).hexdigest()
    return dict(user_id=user_id, batch_id=batch_id, namespace=None, source_id=None, part=0, occurrence=1,
                content=content, outcome="updated", kind=kind, entry_id=entry_id, revision=revision,
                prior_revision=prior, position=None, ordinal=None, grp=grp)


def _part_order(part) -> tuple:
    """A day key's part in sort order: a cardio entry's exercise id, a measurement's kind, else none."""
    return (0, part, "") if isinstance(part, int) else (1, 0, "" if part is None else str(part))


def day_key(r: dict) -> tuple:
    """A decided row's day key (P6): (kind, date, part), part as part_of gives it."""
    return r["kind"], r["date"], part_of(r)


def day_order(key: tuple) -> tuple:
    """A day key in the plan's order: ORDER, then date, then part."""
    kind, on, part = key
    return ORDER.index(kind), on, _part_order(part)


def groups(decided: list[dict]) -> dict:
    """The plan groups (P6): each day key on which a held day's "file" or "both" choice writes, numbered from 1 in the
    plan's order across the whole import, so a group's number is unique in its batch. A group is every written row of
    its day key. The inline write numbers them the same way."""
    keys = {day_key(r) for r in decided if r["outcome"] == "written" and r.get("chosen")}
    return {key: g for g, key in enumerate(sorted(keys, key=day_order), start=1)}


def _reviewed(s, user, rows: list, dry: bool, units: dict, by: str, hold_for: timedelta | None) -> dict:
    """A call with the new weight store active: a preview, a write that needs no review, or a proposal."""
    asking: list = []
    out = _run(s, user, rows, dry or hold_for is not None, units, asking=asking)
    if "error" in out or (hold_for is None and (dry or not asking)):
        return out
    # As text of its own: json escapes what a database column refuses, such as a lone surrogate in a failed row.
    payload = {"operation": KIND, "sent": json.dumps({"rows": rows, "units": units}, default=str)}
    held = weight.hold(s, user, by, payload, asking[0], duration=hold_for or weight.HOLD)
    if hold_for is not None:
        return {**out, "proposal": held["proposal"], "expires_at": held["expires_at"]}
    return {**held, "message": f"Nothing was saved. {_review_words(out['weight_review'], users.today_for(user))}",
            "fix": "Show the person these weigh-ins. When they say yes, confirm this proposal. If not, cancel it.",
            "change": {"operation": KIND, **{k: out[k] for k in PROPOSED if k in out}}}


def _refused_whole(s, user, data: dict, fields: tuple = CALL_FIELDS) -> dict | None:
    if user.time_zone is None:
        return rules.error("time_zone_not_set",
                           "The person's time zone is not set, so today has no date to check against.",
                           "Set it with update_settings first: use the person's time zone if you know it, otherwise "
                           "ask once which city they are in. Then send the import again.")
    unknown = [k for k in data if k not in fields]
    if unknown:
        return rules.error("invalid_field", f"'{rules.quote(unknown[0])}' is not a field of an import.",
                           f"Use: {', '.join(fields)}.")
    _, err = _dry_run(data.get("dry_run"))
    if err:
        return err
    units, err = _units(data)
    if err:
        return err
    rows = data.get("rows")
    lo, hi = ROWS
    if not isinstance(rows, list) or not lo <= len(rows) <= hi:
        count = len(rows) if isinstance(rows, list) else 0
        return rules.error("rows_out_of_range", f"rows holds {_count(count)}. It needs {lo} to {hi}.",
                           f"Send at most {hi} rows a call, oldest first, and the rest in the next call.")
    # from the rows as sent, before any row is checked; a bound call's sets may hold a distance (fix job F)
    err = _missing_units(rows, units, set_distance=fields is BOUND_FIELDS)
    if err:
        return err
    items = sum(_counted(item) if field == "sets" else 1 for r in rows if isinstance(r, dict)
                for field in ("sets", "entries") if isinstance(r.get(field), list) for item in r[field])
    if items > ITEMS_MAX:
        return rules.error("items_out_of_range",
                           f"These rows hold {_count(items)} sets and food entries. The most in one call is "
                           f"{_count(ITEMS_MAX)}.", "Send fewer rows in this call, and the rest in the next.")
    return None


def _counted(item) -> int:
    """D34: the sets one set item writes, as the row's own check reads its times: a whole number in TIMES, as a number
    or as text, else 1 (a times the row's check refuses writes nothing, and the row says why)."""
    times = item.get("times") if isinstance(item, dict) else None
    if _blank(times):
        return 1
    count, err = rules.number(times, int, "times")
    return count if err is None and TIMES[0] <= count <= TIMES[1] else 1


def _check_rows(s, user, rows: list, units: dict, today: date,
                bound: dict | None = None) -> tuple[list[dict], list[dict], dict]:
    """(checked rows, failed rows, unknown names) for every row as sent. bound (the folded surface): every kind's
    date may go back to EARLIEST, and a row may carry its source; the second row of a call with one source id fails."""
    ids_seen: dict[tuple, int] = {}
    lift_names = {e.name: e for e in exercises(s, "lift", user.id)}
    activities: dict[str, tuple] = {}
    # A unit the call left out is needed by no row it holds (_missing_units), so its factor is never applied
    # to a number: 1, the stored unit, for a malformed row that its own checks refuse.
    factors = {f: _table(f)[units[f]] if f in units else 1.0 for f in UNITS}
    checked, failed, missed_names = [], [], {}
    noted = () if bound is None else tuple(kind for kind in ORDER if common.takes_notes(kind))
    for n, raw in enumerate(rows, start=1):
        if not isinstance(raw, dict):
            failed.append(_failure(n, None, None, None, [rules.error(
                "invalid_field", "a row must be an object of named fields.",
                "Send each row with kind and date, and the fields of its kind.")]))
            continue
        kind = raw.get("kind")
        if _blank(kind):
            failed.append(_failure(n, None, None, raw.get("date"), [rules.error(
                "missing_field", "kind is missing.", f"Use one of: {', '.join(ORDER)}.")]))
            continue
        if kind not in ORDER:
            failed.append(_failure(n, kind, None, raw.get("date"), [rules.error(
                "unknown_kind", f"'{rules.quote(kind)}' is not a kind of row.", f"Use one of: {', '.join(ORDER)}.")]))
            continue
        fields = _row_fields(kind, noted) if bound is None else (*_row_fields(kind, noted), "source")
        page = bound is not None and bound.get("page")
        if page:
            fields = (*fields, "units")  # the import page: the row's own units, converted here (row_units)
        source, source_err = None, None
        if bound is not None:
            source, source_err = _row_source(raw.get("source"), bound["namespace"])
            if source is not None:
                first = ids_seen.setdefault((source["namespace"], source["id"]), n)
                if first != n:
                    source_err = rules.error("invalid_field", _words().IMPORT_SOURCE_TWICE[0].format(row=first),
                                             _words().IMPORT_SOURCE_TWICE[1])
        # What only a Spotter export may carry (a cardio entry's own estimate, a food entry's provenance) is read only
        # from a row whose own source is Spotter's: its namespace, or the call's when it names none
        spotter = bound is not None and (
            source["namespace"] if source is not None else bound.get("namespace")) == SPOTTER_SOURCE
        # A Spotter export's cardio may carry its own estimate (_kept_estimate), on the page and in a chat alike
        estimate = spotter and kind == "cardio_entry"
        if estimate:
            fields = (*fields, *KEPT_ESTIMATE)
        errors = _unknown_fields(raw, ("kind", "date", *fields), f"a {kind} row", f"A {kind} row takes: date, "
                                 + ", ".join(fields))
        reviewed = kind == "bodyweight" and weight_store.active()
        on, err = _date(raw.get("date"), user, today, DATE_NOUNS[kind], lifetime=reviewed or bound is not None)
        errors += [err] if err else []
        errors += [source_err] if source_err else []
        missed, mine, own = [], factors, {}
        if page and raw.get("units") is not None:
            own, err = row_units(raw.get("units"), kind)
            errors += [err] if err else []
            mine = {**factors, **{f: _table(f)[u] for f, u in own.items() if f != SPEED_UNIT}}
        raw, stones_errors = _from_stones(raw, own.get("weight_unit") or units.get("weight_unit"), bool(page))
        errors += stones_errors  # a session with a stones weight that does not read stays refused whole
        if kind == "lift_session":
            # The folded surface, page and chat alike: a set of reps, a time or a distance, as log takes it (fix job F)
            timed = mine["distance_unit"] if bound is not None else None
            row, errs, missed = _check_lift(raw, on, today, lift_names, mine["weight_unit"], bound is not None,
                                            timed, own_units=bool(page))
            missed = [(name, "lift") for name in missed]
        elif kind == "bodyweight" and stones_errors:
            row, errs = None, []  # its weight is refused already (read_stones)
        elif kind == "bodyweight":
            row, errs = _check_bodyweight(raw, mine["weight_unit"])
        elif kind == "measurement":
            row, errs = _check_measurement(raw, mine["length_unit"])
        elif kind == "food_entry":
            row, errs = _check_food(s, user.id, raw, bound is not None, spotter)
        else:
            speed = _table("distance_unit")[own[SPEED_UNIT]] if SPEED_UNIT in own else mine["distance_unit"]
            row, errs, missed = _check_cardio(s, raw, mine["distance_unit"], activities, user.id, estimate, speed)
            missed = [(name, "cardio") for name in missed]
        errors += errs
        if kind in noted and kind in ("bodyweight", "measurement"):  # the others' own checks read theirs
            text, err = common.entry_notes(raw)
            errors += [err] if err else []
            if row is not None:
                row.update(_noted({"notes": text}))
        once = {(_name_key(name), where): name for name, where in missed}
        for (key, where), name in once.items():
            group = missed_names.setdefault((key, where), {"name": rules.quote(name), "kind": where,
                                                                        "rows": 0, "closest": None, SENT_KEY: []})
            group["rows"] += 1
            group[SENT_KEY].append(n)
            if group["closest"] is None:
                pool = list(lift_names) if where == "lift" else [e.name for e in exercises(s, "cardio", user.id)]
                group["closest"] = rules.match_exercise(name, pool)[1]
        if errors:
            failed.append({**_failure(n, kind, on, raw.get("date"), errors), "on": on,
                           "entries": len(raw["entries"]) if kind == "food_entry" and isinstance(raw.get("entries"), list)
                           and raw["entries"] else 1})
            continue
        left = row.pop("left_out", None)
        if left is not None:  # bound food and sessions: the entries or sets refused are listed as the row's failure,
            # the rest go on
            part = {"part": left["part"]} if "part" in left else {}
            failed.append({**_failure(n, kind, on, raw.get("date"), left["errors"],
                                      _sets_out_said(left["part"][0]) if part else ""),
                           "on": on, "entries": left["entries"], **part})
            row.update(part)
        if reviewed:
            row["at"] = _instant(raw["date"])
        if bound is not None:
            row["moment"] = _utc_moment(raw["date"])
        if source is not None:
            row["origin"] = source
        checked.append({**row, "n": n, "kind": kind, "date": on})
    past = []
    if bound is not None:
        for r in checked:
            r["key"] = _row_key(r)
        _as_stored(s, user, checked)  # before a day is added up: rows held on two days are never one day's
        past = _past_a_day(checked)
    if past:
        failed += [{**_failure(r["n"], r["kind"], r["date"], None, [err]), "on": r["date"], "entries": 1}
                   for r, err in past]
        failed.sort(key=lambda f: f["row"])
        out = {r["n"] for r, _ in past}
        checked = [r for r in checked if r["n"] not in out]
    return checked, failed, missed_names


def _by_source(s, user, checked: list[dict]) -> None:
    """The folded surface: each row with a source id this account imported before is decided by it. The same content
    is already_there; other content is changed, never written, and "was" names the entry it wrote. Rows matched here
    leave the rest of the rules alone."""
    sourced = [r for r in checked if r.get("origin")]
    if not sourced:
        return
    found, taken_back = _sourced(s, user.id, {(r["origin"]["namespace"], r["origin"]["id"]) for r in sourced})
    for r in sourced:
        earlier = found.get((r["origin"]["namespace"], r["origin"]["id"]))
        if not earlier:
            continue
        # An undo's own entries are no duplicate: an import after an undo writes (the owner's ruling, T-C)
        standing = [item for item in earlier if item.id not in taken_back]
        same = [item for item in standing if item.content == r["content"]]
        if same:
            # The entries this id wrote: the row holds them, and no other row of the call can take them.
            r["outcome"], r["holds"] = "already_there", {item.entry_id for item in same}
        elif standing:  # "was" names the first entry it wrote; "wrote" each one, a row of food's every entry
            # wrote and undone_ids are ids among the row's own kind's held entries (_choose, _decide): an id alone is
            # one kind's, so an entry the source wrote in another kind is never one of them. "was" is the row's own
            # kind's first entry when the source wrote one (as before P6), else the first it wrote in another kind
            own = [item for item in standing if item.kind == r["kind"]]
            r["outcome"], r["was"] = "changed", (own or standing)[0].entry_id
            r["was_kind"] = (own or standing)[0].kind  # an entry id is one kind's: "was" is read with its kind
            r["wrote"] = {item.entry_id for item in own}
        else:  # corrected after its undo: decided afresh, and the entries the undo deleted never match it
            r["undone_ids"] = {item.entry_id for item in earlier if item.kind == r["kind"]}


def _sourced(s, user_id: int, sources: set) -> tuple[dict, set]:
    """The one reading of source identity on the folded surface (P6): ({(namespace, source id): [item, ...]} of every
    item of the account with one of these sources, of any kind, in item id order; the ids of those an undo took back).
    A preview decides a row by it (_by_source) and a part's write checks its days by it (source_entries), so the two
    never disagree on which entries a source id names, whatever their kind. By account, namespace and id: the first
    three columns of ix_import_item_source. An item of an undone batch whose entry the undo took back is no longer
    brought in (the owner's ruling, 2026-12-20): a corrected file after an undo is decided afresh, and the entry the
    undo deleted is no duplicate of it. One whose entry an undo kept (the person changed it since) still holds its
    source id, as a published batch's does."""
    found: dict[tuple, list] = {}
    undone = []
    for item, status in _items_by_source(s, user_id, sources):
        found.setdefault((item.namespace, item.source_id), []).append(item)
        if status == "undone":
            undone.append(item)
    return found, _taken_back(s, user_id, undone)


def source_entries(s, user_id: int, sources: set) -> dict:
    """(P6, section 6.4 step 8b) {(namespace, source id): {(kind, entry id), ...}}: the entries each source names now,
    of any kind, as _by_source reads them (_sourced: an item an undo took back no longer counted). An entry id alone
    is one kind's (each kind its own sequence), so an entry is always named with its kind."""
    found, taken_back = _sourced(s, user_id, sources)
    return {source: {(item.kind, item.entry_id) for item in items if item.id not in taken_back}
            for source, items in found.items()}


def _source_chunks(sources: set) -> list[list[tuple]]:
    """The (namespace, source id) pairs in groups of at most IN_LIST ids, each group [(namespace, [ids]), ...]: one
    query a group, its IN lists IN_LIST values in all, however many namespaces the pairs name (P6)."""
    by_namespace: dict = {}
    for namespace, source_id in sources:
        by_namespace.setdefault(namespace, set()).add(source_id)
    out, current, size = [], [], 0
    for namespace in sorted(by_namespace, key=lambda n: (n is None, n or "")):
        ids = sorted(by_namespace[namespace], key=str)
        while ids:
            taken, ids = ids[:IN_LIST - size], ids[IN_LIST - size:]
            current.append((namespace, taken))
            size += len(taken)
            if size == IN_LIST:
                out.append(current)
                current, size = [], 0
    if current:
        out.append(current)
    return out


def _items_by_source(s, user_id: int, sources: set) -> list[tuple]:
    """(item, its batch's status) of every item of the account with one of these sources, matched as a (namespace, id)
    pair, in item id order: by account, namespace and id, the first three columns of ix_import_item_source. The pairs
    go IN_LIST ids a query (_source_chunks); every chunk is read, then the items sorted by id, as one query gave
    them."""
    Item, Batch = import_store.Item, import_store.Batch
    out = {}
    for group in _source_chunks(sources):
        named = or_(*(and_(Item.namespace.is_(None) if namespace is None else Item.namespace == namespace,
                           Item.source_id.in_(ids)) for namespace, ids in group))
        for item, status in s.execute(
                select(Item, Batch.status).join(Batch, (Batch.user_id == Item.user_id) & (Batch.id == Item.batch_id))
                .where(Item.user_id == user_id, named, Item.source_id.is_not(None))):
            out[item.id] = (item, status)
    return [out[k] for k in sorted(out)]


def _undone(s, user_id: int, held: dict) -> None:
    """The folded surface: each held entry that is deleted and that an undone batch wrote (an undo took it back) is
    held no more, so an import after an undo writes its rows again and calls none of them already there (the owner's
    ruling, T-C). A deleted entry no undo took back still holds its row: a row the person deleted never comes back."""
    Item, Batch = import_store.Item, import_store.Batch
    for kind, h in held.items():
        gone = sorted({e["id"] for e in h.entries if e["id"] is not None and not e.get("live")})
        taken = set()
        for some in chunks(gone):
            taken |= set(s.scalars(select(Item.entry_id).join(
                Batch, (Batch.user_id == Item.user_id) & (Batch.id == Item.batch_id)).where(
                Item.user_id == user_id, Item.kind == kind, Item.outcome == "written", Batch.status == "undone",
                Item.entry_id.in_(some))))
        h.drop_many(taken)


def _taken_back(s, user_id: int, undone: list) -> set:
    """The ids of the items among these (each of an undone batch) whose entry is deleted now: taken back by the undo
    (or deleted since). An item whose entry the undo kept, live, is not among them."""
    out = set()
    models = import_store.destinations()
    by_kind: dict[str, list] = {}
    for item in undone:
        by_kind.setdefault(item.kind, []).append(item)
    for kind, found in by_kind.items():
        model = models[kind]
        live = set()
        for some in chunks({i.entry_id for i in found}):
            live |= set(s.scalars(select(model.id).where(model.user_id == user_id, model.id.in_(some),
                                                         model.deleted_at.is_(None))))
        out |= {i.id for i in found if i.entry_id not in live}
    return out


def key_entries(s, user_id: int, kind: str, keys: set) -> dict:
    """(P6, section 6.4 step 8b) {dedupe key: {(kind, entry id), ...}}: the entries of one kind each duplicate key
    finds now, as _held's by_key reads them (imported rows, live or deleted, less those an undo took back, as _undone
    counts them). IN_LIST keys a query."""
    Item, Batch = import_store.Item, import_store.Batch
    by_key: dict[str, set] = {}
    if not keys:
        return by_key
    model = import_store.destinations()[kind]
    rows = []
    for some in chunks(keys):
        rows += s.execute(select(model.id, model.dedupe_key, model.deleted_at).where(
            model.user_id == user_id, model.logged_by == IMPORTED, model.dedupe_key.in_(some))).all()
    gone = {row.id for row in rows if row.deleted_at is not None}
    taken = set()
    for some in chunks(gone):
        taken |= set(s.scalars(select(Item.entry_id).join(
            Batch, (Batch.user_id == Item.user_id) & (Batch.id == Item.batch_id)).where(
            Item.user_id == user_id, Item.kind == kind, Item.outcome == "written", Batch.status == "undone",
            Item.entry_id.in_(some))))
    for row in rows:
        if row.id not in taken:
            by_key.setdefault(row.dedupe_key, set()).add((kind, row.id))
    return by_key


def _content(r: dict) -> str:
    """SHA-256 of all a row stores, as checked: what a source id is compared by (an item's content). Unlike the
    duplicate key it rounds nothing and leaves nothing out: a weigh-in's time and unrounded weight, a measurement's
    number as sent, a session's notes and sets, each food entry whole, a cardio entry's every number and its notes. A
    weigh-in's, a measurement's or a food's note is in it only with text: with none, the content is what it was before
    these kinds had one (migration 0035)."""
    kind = r["kind"]
    if kind == "bodyweight":
        held = [r["kg"], r.get("at"), *_noted(r).values()]
    elif kind == "measurement":
        sent = r.get("source")
        held = [r["measurement_kind"], r["value"], r["unit"], rules.to_float(sent[0]) if sent else None,
                *_noted(r).values()]
    elif kind == "lift_session":
        held = [r["notes"], r["keyed"]]
    elif kind == "food_entry":
        held = r["entries"]
    else:
        held = [r["exercise"].id, r["values"], r["given"], r["notes"]] + ([r["kept"]] if r.get("kept") else [])
    text = json.dumps([kind, r["date"], held], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _occurrences(checked: list[dict]) -> None:
    """Each row's place among the rows of its call with the same kind, date and content, from 1, in the order sent."""
    seen: dict[tuple, int] = {}
    for r in sorted(checked, key=lambda r: r["n"]):
        same = (r["kind"], r["date"], repr(r["match"]))
        seen[same] = seen.get(same, 0) + 1
        r["occurrence"] = seen[same]


def _as_stored(s, user, checked: list[dict]) -> None:
    """The folded surface: a row given as an exact moment (moment) takes the date its own entry was stored under, so
    the same moment is the same entry after the person changed their time zone. The key, the content a source id is
    compared by and the day a row falls on all hold the date, and the date of a moment is the time zone's: so the date
    is settled here, once, before any of them is read, for every kind. A row's own entry is an imported one stored
    under the row's key with the date the moment has in that entry's own zone (each entry keeps its zone), or, of a
    weigh-in, which keeps its moment, with that moment. Each entry is one row's (a food row's foods, one each), and an
    entry an undo took back is nobody's. Every other row stays on its date in the person's zone now."""
    for kind in ORDER:
        rows = [r for r in checked if r["kind"] == kind and r.get("moment") is not None]
        model = import_store.destinations()[kind] if rows else None
        if model is None or s.scalar(select(model.id).where(
                model.user_id == user.id, model.logged_by == IMPORTED, model.zone.is_not(None),
                model.zone != user.time_zone).limit(1)) is None:
            continue  # nothing imported in another zone: every date stands as it was read
        keys = {}  # a row's n to {date: the key it is stored under with that date}
        for r in rows:
            day = r["moment"].date()
            near = [day + timedelta(days=k) for k in (-1, 0, 1) if date.min < day < date.max]
            keys[r["n"]] = {on: _row_key({**r, "date": on}) for on in near}
        found: dict[str, list] = {}
        at = getattr(model, "occurred_at", None)
        for some in chunks({key for mine in keys.values() for key in mine.values()}):
            for entry_id, key, zone, moment in s.execute(select(
                    model.id, model.dedupe_key, model.zone, at if at is not None else null()).where(
                    model.user_id == user.id, model.logged_by == IMPORTED, model.dedupe_key.in_(some)
                    ).order_by(model.id)):
                found.setdefault(key, []).append((entry_id, zone, moment))
        standing = key_entries(s, user.id, kind, set(found))
        for key, entries in found.items():
            found[key] = [e for e in entries if (kind, e[0]) in standing.get(key, ())]
        # each row's date now first, for all of them, so no row takes the entry of another that stands where it reads
        for stay in (True, False):
            for r in rows:
                most = len(r["entries"]) if kind == "food_entry" else 1
                for on, key in keys[r["n"]].items():
                    if r.get("settled") or (on == r["date"]) != stay:
                        continue
                    mine = [e for e in found.get(key, ()) if _its_moment(r["moment"], on, e[1], e[2])][:most]
                    if mine:
                        found[key] = [e for e in found[key] if e not in mine]
                        r["date"], r["key"], r["settled"] = on, key, True


def _its_moment(moment: datetime, on: date, zone: str | None, held: datetime | None) -> bool:
    """Whether an entry stored under the date on is this moment's: by the moment it keeps, to the second, else by the
    zone it was stored in. One with neither says nothing, and is not."""
    if held is not None:
        return abs(held - moment) < timedelta(seconds=1)
    return zone is not None and moment.astimezone(users.zone_for(zone)).date() == on


def _decide(s, user, checked: list[dict], bound: dict | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """(rows to write, day_taken rows, every checked row). Each checked row gets "outcome",
    and a food row its "matched" and "unmatched" entries. bound (the folded surface): a row's source id decides it
    first (_by_source), and a weigh-in matches as a session does, each held reading once, so two identical readings
    of one call are two rows."""
    for r in checked:
        r["key"] = _row_key(r)
    if bound is not None:  # each row's date is settled already (_as_stored, in _check_rows)
        for r in checked:
            r["content"] = _content(r)
        _occurrences(checked)
        _by_source(s, user, checked)
    dates = {kind: {r["date"] for r in checked if r["kind"] == kind} for kind in ORDER}
    keys = {kind: {r["key"] for r in checked if r["kind"] == kind} for kind in ORDER}
    held = {kind: _held(s, user.id, kind, dates[kind], keys[kind]) for kind in ORDER}
    pre_live = {kind: dict(h.live_days) for kind, h in held.items()}  # before the call: sessions, food, cardio
    in_order = sorted(checked, key=lambda r: (ORDER.index(r["kind"]), r["date"], r.get("at") is None,
                                              r.get("at") or NO_TIME, bound is not None and adds(r), r["n"]))
    if bound is not None:
        _sources(s, user.id, held)
        _undone(s, user.id, held)
        dropped: dict[str, set] = {}
        for r in in_order:  # a row decided by its source takes the entries its id wrote, and only those
            if r.get("outcome") == "already_there":
                for entry_id in sorted(r["holds"]):
                    held[r["kind"]].take_id(entry_id)
            # deleted by an undo: no duplicate of a corrected row. Dropped at once below: a drop and a take touch
            # entries by id and never read each other, so the order between them changes nothing
            dropped.setdefault(r["kind"], set()).update(r.get("undone_ids", ()))
        for kind, ids in dropped.items():
            held[kind].drop_many(ids)
        to_write, day_taken, checked = _decide_bound(in_order, held, pre_live, checked)
        if bound.get("choices"):
            _choose(s, user, bound, to_write, day_taken, held, in_order)
        _together(to_write)
        return to_write, day_taken, checked
    # Sessions, food and cardio: every row of the call takes the imported rows that hold its own key first,
    # each holder once, and only then does the value match run for what is left. A holder is the import of a
    # row of the same kind, date and content (the key covers them all), so a key match takes no other row's
    # entry. A value match first could take, on its own date, a row the person moved there from another
    # day, and leave that day's row with nothing to match: it was written again.
    for r in in_order:
        if r["kind"] in ("bodyweight", "measurement"):
            continue
        h = held[r["kind"]]
        if r["kind"] == "food_entry":
            taken = 0
            while taken < len(r["entries"]) and h.find_key(r["key"], consume=True):  # moved or changed too
                taken += 1
            r["by_key"] = taken
        else:
            r["by_key"] = h.find_key(r["key"], consume=True) is not None
    to_write, day_taken = [], []
    for r in in_order:
        kind, on, h = r["kind"], r["date"], held[r["kind"]]
        if kind in ("bodyweight", "measurement"):
            part = r.get("measurement_kind")
            if h.find(on, part, r["match"], consume=False) or h.find_key(r["key"], consume=False):
                r["outcome"] = "already_there"
                continue
            # The new weight store takes several readings a day, so there only a day held before the call is taken.
            days = pre_live[kind] if kind == "bodyweight" and weight_store.active() else h.live_days
            taker = days.get((on, part))
            if taker is not None:
                r["outcome"], r["taker"] = "day_taken", taker
                day_taken.append(r)
                continue
            r["outcome"] = "written"
            r["held"] = h.add(on, part, r["match"], None, True, by_row=r["n"])
            to_write.append(r)
            continue
        part = r["exercise"].id if kind == "cardio_entry" else None
        if kind == "food_entry":
            _match_food(r, h, on)
            if not r["unmatched"]:
                r["outcome"] = "already_there"
                continue
        elif r["by_key"] or h.find(on, part, r["match"], consume=True):
            r["outcome"] = "already_there"
            continue
        taker = pre_live[kind].get((on, part))
        if taker is not None:
            r["outcome"], r["taker"] = "day_taken", taker
            day_taken.append(r)
            continue
        r["outcome"] = "written"
        to_write.append(r)
    return to_write, day_taken, checked


def adding(r: dict) -> bool:
    """Whether a row is of a kind that adds up over its day (measure_store.ADDING: steps, water): several rows of one
    day are then each kept, and the day is their sum."""
    return r["kind"] == "measurement" and r["measurement_kind"] in measure_store.ADDING


def adds(r: dict) -> bool:
    """An adding row above 0. A day's zeros are written before these: the store holds a 0 as a total only (its mode
    check), and a total written after another row would take that row's place."""
    return adding(r) and r["value"] > 0


def by_row(r: dict) -> bool:
    """Whether a row was left out for another row of its own call, never for an entry Spotter held."""
    return r["outcome"] == "day_taken" and r["taker"]["by_row"] is not None


def _day_sums(rows) -> dict:
    """{(date, kind): [the adding rows of that day, in the order given]}."""
    days: dict[tuple, list] = {}
    for r in rows:
        if adding(r):
            days.setdefault((r["date"], r["measurement_kind"]), []).append(r)
    return days


def day_sum(rows: list[dict]) -> float:
    """What a day's adding rows come to, as measure_store.fold adds them: in decimals."""
    return float(sum(Decimal(str(r["value"])) for r in rows))


def _past_a_day(checked: list[dict]) -> list[tuple[dict, dict]]:
    """(row, refusal) of each adding row whose day adds up past what a day of its kind holds (rules.MEASUREMENTS):
    each may be a fair number alone, and the store would hold a day no page takes."""
    out = []
    for (on, kind), rows in _day_sums(checked).items():
        most, total = rules.MEASUREMENTS[kind][2], day_sum(rows)
        if len(rows) > 1 and total > most:
            out += [(r, rules.error(
                "invalid_field", f"the {_count(len(rows))} rows of {rules.KIND_WORDS[kind].lower()} on "
                f"{on.isoformat()} add up to {measurements.shown(kind, total)}, past the "
                f"{measurements.shown(kind, most)} one day may hold.",
                "Check the unit, and whether each row is the day so far: Spotter adds a day's rows together."))
                    for r in rows]
    return out


def _decide_sums(in_order: list[dict], h: _Held, held_days: dict) -> None:
    """The outcome of each adding row (adding) its source did not decide. A row takes the imported entry stored under
    its key, each entry once, so a file sent again finds every row it wrote and two same rows find two entries; else a
    deleted imported entry of its value, which never comes back. What is left is judged as a day: already there when
    the day's rows come to what Spotter holds for it, day taken when Spotter held it at any other value (never added
    to: the person chooses), and written, every row of it, on a day Spotter did not hold."""
    for (on, kind), rows in _day_sums(in_order).items():
        left = []
        for r in rows:
            if r.get("outcome"):
                continue
            there = h.find_key(r["key"], consume=True) or h.find(on, kind, r["match"], consume=True, gone=True)
            if there:
                r["outcome"], r["met"] = "already_there", [there]
            else:
                left.append(r)
        day = held_days.get((on, kind))
        same = day is not None and day_sum(rows) == day["match"][1]
        for r in left:
            if day is None:
                r["outcome"] = "written"
            elif same:
                r["outcome"], r["met"] = "already_there", [day]
            else:
                r["outcome"], r["taker"] = "day_taken", day


def _together(to_write: list[dict]) -> None:
    """The mode each adding row is written with, on r["mode"], left out for a total: a row alone on its day is the
    day's total, as one always was; several, or one beside an entry a "file" choice left standing (beside), are each an
    amount added to the day."""
    for rows in _day_sums(to_write).values():
        if len(rows) > 1 or rows[0].get("beside"):
            for r in filter(adds, rows):
                r["mode"] = "increment"


def _match_food(r: dict, h: _Held, on: date) -> None:
    """A food row's entries matched: the first by_key ones by their key, then each of the rest by its value, each held
    entry once (each added to met). matched and unmatched, and beside unmatched the place of each in the row as sent
    (unmatched_ordinals, from _check_food's ordinals), never inside an entry (P6)."""
    k = r["by_key"]
    ordinals = r.get("ordinals") or list(range(1, len(r["entries"]) + 1))
    r["matched"], r["unmatched"], r["unmatched_ordinals"] = list(r["entries"][:k]), [], []
    for entry, match, ordinal in zip(r["entries"][k:], r["match"][k:], ordinals[k:]):
        there = h.find(on, None, match, consume=True)
        if there:
            r["matched"].append(entry)
            r.setdefault("met", []).append(there)
        else:
            r["unmatched"].append(entry)
            r["unmatched_ordinals"].append(ordinal)


def _decide_bound(in_order: list[dict], held: dict, pre_live: dict,
                  checked: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """_decide's rules on the folded surface, for the rows their source did not decide: as above, but a weigh-in is
    matched as a session is (its own imported row first, then a held reading of the same day and weight, each held
    reading once), so two identical readings of one call are two rows. A measurement keeps the day's one value, but
    steps and water add up over a day: their rows are judged together (_decide_sums). met: the
    held entries a row matched, whose notes are compared with its own (_notes_left)."""
    for r in in_order:
        if r.get("outcome"):
            continue
        r["met"], h = [], held[r["kind"]]
        if r["kind"] == "measurement":
            continue
        most = len(r["entries"]) if r["kind"] == "food_entry" else 1
        while len(r["met"]) < most and (there := h.find_key(r["key"], consume=True, origin=_origin(r))):
            r["met"].append(there)
        r["by_key"] = len(r["met"])  # of a food row, how many of its entries; of any other, 1 or 0
    decided = {id(r) for r in in_order if r.get("outcome")}  # by its source
    _decide_sums(in_order, held["measurement"], pre_live["measurement"])
    to_write, day_taken = [], []
    for r in in_order:
        kind, on, h = r["kind"], r["date"], held[r["kind"]]
        if id(r) not in decided and adding(r):
            if r["outcome"] != "already_there":
                (to_write if r["outcome"] == "written" else day_taken).append(r)
            continue
        if r.get("outcome"):  # decided by its source
            if kind == "food_entry":
                r["matched"], r["unmatched"] = (list(r["entries"]) if r["outcome"] == "already_there" else []), []
                r["unmatched_ordinals"] = []
            continue
        if kind == "measurement":
            part = r["measurement_kind"]
            there = h.find(on, part, r["match"], consume=False) or h.find_key(r["key"], consume=False)
            if there:
                r["outcome"], r["met"] = "already_there", [there]
                continue
            taker = h.live_days.get((on, part))
            if taker is not None:
                r["outcome"], r["taker"] = "day_taken", taker
                day_taken.append(r)
                continue
            r["outcome"] = "written"
            r["held"] = h.add(on, part, r["match"], None, True, by_row=r["n"], notes=(r.get("notes", ""),))
            to_write.append(r)
            continue
        part = r["exercise"].id if kind == "cardio_entry" else None
        if kind == "food_entry":
            _match_food(r, h, on)
            if not r["unmatched"]:
                r["outcome"] = "already_there"
                continue
        elif r["by_key"] or (there := h.find(on, part, r["match"], consume=True, origin=_origin(r))):
            r["outcome"], r["met"] = "already_there", r["met"] or [there]
            continue
        taker = pre_live[kind].get((on, part))
        if taker is not None and _other(taker, _origin(r)):  # another source id's activity never holds the day
            taker = next((x for x in h.on_day(on, part) if x.get("live") and not _other(x, _origin(r))), None)
        if taker is not None:
            r["outcome"], r["taker"] = "day_taken", taker
            day_taken.append(r)
            continue
        r["outcome"] = "written"
        to_write.append(r)
    _notes_left(in_order)
    return to_write, day_taken, checked


def _notes_left(decided: list[dict]) -> None:
    """The one count, for every kind, of the notes sent for entries already there that those entries do not have, as
    nothing is written over a held entry: each row's notes_left. None for a row its source decided: its note is part
    of the content compared. A day's rows of a kind are taken together, so the order of two alike never matters. Each
    note is looked for on an entry the day's rows matched (met) of the same values, one note an entry; then on one the
    person changed since, which only its key still ties to the row that wrote it."""
    days: dict[tuple, list] = {}
    for r in decided:
        if r.get("met"):
            days.setdefault((r["kind"], r["date"]), []).append(r)
    for (kind, _), rows in days.items():
        sent = [(r, *x) for r in rows for x in ([(_food_match(e), e.get("notes")) for e in r["matched"]]
                                                if kind == "food_entry" else [(r["match"], r.get("notes"))])]
        met, values = [h for r in rows for h in r["met"]], {value for _, value, _ in sent}
        same, changed, taken = {}, {}, set()
        for k, h in enumerate(met):
            for note in filter(None, h["notes"]):
                if h["match"] in values:
                    same.setdefault((h["match"], note), []).append(k)
                else:
                    changed.setdefault(note, []).append(k)

        def there(places: list) -> bool:
            while places:
                k = places.pop()
                if k not in taken:
                    taken.add(k)
                    return True
            return False

        lacking = [(r, note) for r, value, note in sent if note and not there(same.get((value, note), []))]
        for r, note in lacking:
            if not there(changed.get(note, [])):
                r["notes_left"] = r.get("notes_left", 0) + 1


def chosen(choices: list[dict], kind: str, on: date, part=None) -> str:
    """The person's choice for a held day of this kind (and, for cardio, of this activity, part): the last of the
    batch's choices that covers it (kind None covers every kind, part None every activity), else "spotter", keep
    Spotter's entry. "both" for a total is "spotter": never added."""
    pick = "spotter"
    for c in choices:
        if c["kind"] in (None, kind) and c.get("part") in (None, part) and c["from"] <= on <= c["to"]:
            pick = c["choice"]
    return "spotter" if pick == "both" and kind not in BOTH_KINDS else pick


def part_of(r: dict):
    """A held day's part, as a choice names it: a cardio row's activity (its exercise id), a measurement row's kind
    (waist, hips: two kinds of one day are two held days, each with its own choice), else None."""
    if r["kind"] == "cardio_entry":
        return r["exercise"].id
    if r["kind"] == "measurement":
        return r["measurement_kind"]
    return None


def live_on(s, user_id: int, kind: str, on: date, part=None) -> list:
    """The person's live entries of this kind on this day, a cardio entry's of one exercise (part), a measurement's
    of one kind (part), oldest first."""
    model = import_store.destinations()[kind]
    query = select(model).where(model.user_id == user_id, model.date == on, model.deleted_at.is_(None))
    if kind == "cardio_entry" and part is not None:
        query = query.where(model.exercise_id == part)
    if kind == "measurement" and part is not None:
        query = query.where(model.kind == part)
    return list(s.scalars(query.order_by(model.id)))


def _choose(s, user, bound: dict, to_write: list[dict], day_taken: list[dict], held: dict, in_order: list[dict]) -> None:
    """The bound choices applied to the held days (see the module notes): a chosen row is written, and with "file" the
    person's entries of its day and kind (a cardio day's activity, a measurement day's kind) that no row of the call
    matched are named in bound["replaced"], each with its revision, as [kind, date, part, [[id, revision], ...]]. An
    entry a row of the call names is never one of them: one the call already holds, and each one a changed row's
    source id wrote (shown, never written), which "file" would otherwise delete with nothing in its place. A
    measurement's file value is then the day's one live event of its kind: of several rows of one day, the first is
    written and each later one is left out for it (by_row), as on a day Spotter did not hold. The file's steps and
    water of a day are written together, beside any entry a row of the call matched, so the day comes to the file's
    sum; a 0 beside such an entry adds nothing and stays left out. A row left out for another row of the call has no
    choice to make."""
    used = {kind: {h["id"] for h in held[kind].entries if h["used"] and h["id"] is not None} for kind in held}
    for r in in_order:
        if r.get("outcome") == "changed":
            # wrote: the row's own kind's entries (_by_source); a "was" in another kind is no entry of this one
            used[r["kind"]].update(r["wrote"] if "wrote" in r else ({r["was"]} if r.get("was") is not None else set()))
    replaced: dict[tuple, list] = {}
    beside, first, left = {}, {}, []
    for r in day_taken:
        part = part_of(r)
        pick = "spotter" if by_row(r) else chosen(bound["choices"], r["kind"], r["date"], part)
        if pick == "spotter":
            left.append(r)
            continue
        key = (r["kind"], r["date"], part)
        if pick == "file" and key not in replaced:
            live = live_on(s, user.id, r["kind"], r["date"], part)
            replaced[key] = [[row.id, row.revision] for row in live if row.id not in used[r["kind"]]]
            beside[key] = len(live) > len(replaced[key])
        if r["kind"] == "measurement":
            one = first.setdefault(key, r)
            if adding(r):
                if beside[key] and not adds(r):
                    left.append(r)
                    continue
                r["beside"] = beside[key]
            elif one is not r:  # a day keeps one value of this kind: the first of the file's
                r["taker"] = one.setdefault("held", {"id": None, "by_row": one["n"]})
                left.append(r)
                continue
        r["outcome"], r["chosen"] = "written", pick
        to_write.append(r)
    day_taken[:] = left
    order = {id(r): k for k, r in enumerate(in_order)}
    to_write.sort(key=lambda r: order[id(r)])
    bound["replaced"] = [[kind, on.isoformat(), part, ids] for (kind, on, part), ids
                         in sorted(replaced.items(), key=lambda item: (item[0][0], item[0][1], str(item[0][2] or "")))
                         if ids]


def _remove_replaced(s, user, bound: dict) -> list[tuple]:
    """The person's entries a "file" choice replaces, deleted through the delete's own path (entries.remove), so each
    keeps its version and can be restored: [(kind, id, revision before, revision after, its day key)]. Each was
    checked live at that revision by the evidence a moment before."""
    out = []
    for kind, on, part, ids in bound.get("replaced", ()):
        key = (kind, date.fromisoformat(on), part)
        out += [(*done, key) for done in remove_replaced(s, user.id, kind, ids, bound.get("by", "web"))]
    return out


def remove_replaced(s, user_id: int, kind: str, ids, by: str) -> list[tuple]:
    """Entries of one kind a "file" choice replaces ([id, revision] each), deleted through the delete's own path
    (entries.remove): [(kind, id, revision before, revision after)]. The inline write's and a part's (P6)."""
    from app.services import entries as entry_service
    model, out = import_store.destinations()[kind], []
    for entry_id, revision in ids:
        row = s.scalar(select(model).where(model.user_id == user_id, model.id == entry_id))
        entry_service.remove(s, row, by)
        out.append((kind, entry_id, revision, row.revision))
    return out


def _written_count(r: dict) -> int:
    return len(r["unmatched"]) if r["kind"] == "food_entry" else 1


def _write(s, user, to_write: list[dict], today: date) -> dict:
    """The rows, written in the order of work: weigh-ins first, so cardio's estimate sees them. Returns
    {"cardio_estimated": bool | None} (None when no cardio was written)."""
    _, FoodEntry = fitness_store.foods()
    CardioEntry = fitness_store.cardio_model()
    LiftSession, _ = fitness_store.lifts()
    by_kind = {kind: [r for r in to_write if r["kind"] == kind] for kind in ORDER}
    if CHUNK and import_store.folded():
        return _write_many(s, user, by_kind, to_write, today)
    for r in by_kind["bodyweight"]:
        key = body.weigh_in_key(r["date"], r["kg"])
        if weight_store.active():
            r["row"] = weight.new(s, user, r["date"], r["kg"], IMPORTED, key, source=r["source"], instant=r["at"],
                                  **_noted(r))
        else:
            r["row"] = Bodyweight(user_id=user.id, date=r["date"], kg=r["kg"], logged_by=IMPORTED, dedupe_key=key)
    for r in by_kind["measurement"]:
        key = measurements.measurement_key(r["date"], r["measurement_kind"], r["value"])
        if measure_store.active():  # its mode as decided (adding), with what was sent kept beside it
            now = db.utcnow()
            sent, sent_in = r["source"]
            r["row"] = measure_store.Event(
                id=measure_store.allocate(s), user_id=user.id, date=r["date"], kind=r["measurement_kind"],
                mode=r.get("mode") or "total", value=r["value"], unit=r["unit"], original_value=sent,
                original_unit=sent_in, occurred_at=None, original_time=None, zone=user.time_zone, logged_by=IMPORTED, dedupe_key=key,
                revision=1, created_at=now, updated_at=now, **_noted(r))
        else:
            r["row"] = Measurement(user_id=user.id, date=r["date"], kind=r["measurement_kind"], value=r["value"],
                                   unit=r["unit"], logged_by=IMPORTED, dedupe_key=key)
    for r in by_kind["lift_session"]:
        session = LiftSession(user_id=user.id, date=r["date"], notes=r["notes"], logged_by=IMPORTED,
                              dedupe_key=lifts.session_key(r["date"], r["notes"], r["keyed"]))
        session.sets = [lifts.new_set(k) for k in r["keyed"]]
        r["row"] = session
    for r in by_kind["food_entry"]:
        key = food.entry_key(r["date"], [food.entry_tuple(e) for e in r["unmatched"]])
        # What a bound import keeps beside the number (_food_beside): each only when it holds a value, so an unbound
        # import's entry is built as before
        r["rows"] = [FoodEntry(user_id=user.id, date=r["date"], meal=e["meal"], description=e["description"],
                               kcal=e["kcal"], source=e["source"], estimated=e["estimated"], saved_food_id=None,
                               logged_by=IMPORTED, dedupe_key=key,
                               **{"servings": None, "usda_fdc_id": None, "grams": None, **_food_beside(e)})
                     for e in r["unmatched"]]
    s.add_all(r["row"] for kind in ("bodyweight", "measurement") for r in by_kind[kind])
    s.flush()  # weigh-ins in place before the estimate reads body weight now
    s.add_all([r["row"] for r in by_kind["lift_session"]] + [x for r in by_kind["food_entry"] for x in r["rows"]])
    estimated = None
    if by_kind["cardio_entry"]:
        fresh = any(not r.get("kept") for r in by_kind["cardio_entry"])
        kg = body.current([(b.date, b.kg) for b in body.weigh_ins(s, user.id, today)], today) if fresh else None
        estimated = kg is not None if fresh else None
        for r in by_kind["cardio_entry"]:
            ex, values = r["exercise"], r["values"]
            # cardio.estimate's own sum, with body weight now read once for the call, not once a row; a Spotter
            # export's own estimate, where its row kept one (_kept_estimate), as the file has it
            if r.get("kept"):
                est = {"kcal": r["kept"]["estimated_kcal"], "weight_kg": r["kept"]["estimate_weight_kg"]}
            else:
                est = None if kg is None or ex.met is None else {
                    "kcal": metrics.cardio_kcal(ex.met, kg, values["minutes"]), "weight_kg": kg}
            r["row"] = CardioEntry(user_id=user.id, date=r["date"], exercise_id=ex.id, notes=r["notes"] or "",
                                   logged_by=IMPORTED, dedupe_key=cardio.cardio_key(r["date"], ex.id, r["given"]),
                                   estimated_kcal=est["kcal"] if est else None,
                                   estimate_weight_kg=est["weight_kg"] if est else None,
                                   **{f: values[f] for f in cardio.NUMBER_FIELDS})
            s.add(r["row"])
    s.flush()
    for r in to_write:
        if "held" in r:  # a weigh-in or measurement of this call that holds its day for the rows after it
            r["held"]["id"] = r["row"].id
    return {"cardio_estimated": estimated}


def _insert(s, table, rows: list[dict], serial: bool = False) -> None:
    """Rows into one table, CHUNK a statement, in the order given. Each row names every column but a serial id
    (serial: the database gives it, in this order); a column a row leaves out is NULL, as the ORM's insert leaves a
    column it was not given, and none of these tables has a default of its own. Each chunk goes as one executemany of
    the table's one compiled INSERT (the driver batches it: insertmanyvalues on PostgreSQL), never as a statement
    compiled afresh with a bound value for every cell of every row, whose compiling alone cost a part more memory
    than its rows (P6 fix round)."""
    columns = [c.name for c in table.c if not (serial and c.name == "id")]
    for row in rows:
        unknown = set(row) - set(columns)
        if unknown:
            raise ValueError(f"{table.name} has no column {sorted(unknown)[0]}")
    statement = table.insert()
    for start in range(0, len(rows), CHUNK):
        s.execute(statement, [{c: row.get(c) for c in columns} for row in rows[start:start + CHUNK]])


def unit_values(r: dict, estimate: dict | None = None) -> dict:
    """A decided row's frozen values (P6, section 4), in Spotter's units, already converted: what it is written with,
    inline or a part at a time. bodyweight {kg, dedupe_key, source, at}; measurement {kind, value, unit,
    original_value, original_unit, dedupe_key, and mode when it is not a total}; lift_session {notes, dedupe_key, sets}; food_entry {dedupe_key,
    entries, each with o, its place in the row}; cardio_entry {exercise_id, notes, dedupe_key, estimated_kcal,
    estimate_weight_kg, and cardio.NUMBER_FIELDS}. A weigh-in, a measurement and a food have notes too, only with text
    (_noted). estimate: a cardio row's {kcal, weight_kg}, or None."""
    kind, on = r["kind"], r["date"]
    if kind == "bodyweight":
        return {"kg": r["kg"], "dedupe_key": body.weigh_in_key(on, r["kg"]), "source": r["source"], "at": r["at"],
                **_noted(r)}
    if kind == "measurement":
        sent, sent_in = r["source"]
        return {"kind": r["measurement_kind"], "value": r["value"], "unit": r["unit"], "original_value": sent,
                "original_unit": sent_in, **({"mode": r["mode"]} if r.get("mode") else {}),
                "dedupe_key": measurements.measurement_key(on, r["measurement_kind"], r["value"]), **_noted(r)}
    if kind == "lift_session":
        return {"notes": "" if r["notes"] is None else r["notes"],
                "dedupe_key": lifts.session_key(on, r["notes"], r["keyed"]), "sets": [list(x) for x in r["keyed"]]}
    if kind == "food_entry":
        return {"dedupe_key": food.entry_key(on, [food.entry_tuple(e) for e in r["unmatched"]]),
                "entries": [{"o": o, "meal": e["meal"], "description": e["description"], "kcal": e["kcal"],
                             "source": e["source"], "estimated": e["estimated"], **_food_beside(e)}
                            for e, o in zip(r["unmatched"], r["unmatched_ordinals"])]}
    ex, values = r["exercise"], r["values"]
    return {"exercise_id": ex.id, "notes": r["notes"] or "", "dedupe_key": cardio.cardio_key(on, ex.id, r["given"]),
            "estimated_kcal": estimate["kcal"] if estimate else None,
            "estimate_weight_kg": estimate["weight_kg"] if estimate else None,
            **{f: values[f] for f in cardio.NUMBER_FIELDS}}


def cardio_estimate(r: dict, kg) -> dict | None:
    """A cardio row's calorie estimate: a Spotter export's own, where its row kept one (_kept_estimate), as the file
    has it; else cardio.estimate's own sum on kg, body weight now read once for the call, or None with no weight or
    no MET."""
    if r.get("kept"):
        return {"kcal": r["kept"]["estimated_kcal"], "weight_kg": r["kept"]["estimate_weight_kg"]}
    ex = r["exercise"]
    return None if kg is None or ex.met is None else {
        "kcal": metrics.cardio_kcal(ex.met, kg, r["values"]["minutes"]), "weight_kg": kg}


# The row builders the inline write (_write_many) and a part (write_units) share (P6): each a table's columns from a
# row's frozen values (unit_values), its id and its zone.

def _weigh_in_row(user_id: int, zone, on: date, v: dict, entry_id: int) -> dict:
    at = v.get("at")
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    return weight.values(SimpleNamespace(id=user_id, time_zone=zone), on, v["kg"], IMPORTED, v["dedupe_key"],
                         entry_id, source=v["source"], instant=at, notes=v.get("notes", ""))


def _event_row(user_id: int, zone, on: date, v: dict, entry_id: int) -> dict:
    now = db.utcnow()
    return dict(id=entry_id, user_id=user_id, date=on, kind=v["kind"], mode=v.get("mode", "total"), value=v["value"],
                unit=v["unit"], original_value=v["original_value"], original_unit=v["original_unit"], occurred_at=None,
                original_time=None, zone=zone, logged_by=IMPORTED, dedupe_key=v["dedupe_key"], notes=v.get("notes", ""),
                revision=1, created_at=now, updated_at=now, deleted_at=None)


def _timed_row(user_id: int, zone, **values) -> dict:
    """fitness_store._complete's columns for a timed entry: revision 1, its times, the zone."""
    now = db.utcnow()
    return {**values, "user_id": user_id, "logged_by": IMPORTED, "revision": 1, "zone": zone, "occurred_at": None,
            "original_time": None, "created_at": now, "updated_at": now, "deleted_at": None}


def _session_rows(user_id: int, zone, on: date, v: dict, entry_id: int) -> tuple[dict, list[dict]]:
    session = _timed_row(user_id, zone, id=entry_id, date=on, notes=v["notes"], dedupe_key=v["dedupe_key"])
    sets = [dict(user_id=user_id, session_id=entry_id, exercise_id=e, set_number=n, weight_kg=w, reps=reps, time_s=t,
                 distance_m=d) for e, n, w, reps, t, d in v["sets"]]
    return session, sets


def _food_row(user_id: int, zone, on: date, key: str, e: dict, entry_id: int) -> dict:
    return _timed_row(user_id, zone, id=entry_id, date=on, meal=e["meal"], description=e["description"],
                      kcal=e["kcal"], source=e["source"], estimated=e["estimated"], saved_food_id=None, dedupe_key=key,
                      notes=e.get("notes", ""), **{k: e[k] for k in FOOD_KEPT if e.get(k) is not None})


def _cardio_row(user_id: int, zone, on: date, v: dict, entry_id: int) -> dict:
    return _timed_row(user_id, zone, id=entry_id, date=on, exercise_id=v["exercise_id"], notes=v["notes"],
                      dedupe_key=v["dedupe_key"], estimated_kcal=v["estimated_kcal"],
                      estimate_weight_kg=v["estimate_weight_kg"], **{f: v[f] for f in cardio.NUMBER_FIELDS})


def _write_many(s, user, by_kind: dict, to_write: list[dict], today: date) -> dict:
    """_write on the folded surface: the same rows with the same values, given their ids by kind at once
    (weight_store.allocate_many, ascending in the order of work) and written CHUNK to a statement, with the person's
    zone read once. Each row as the per-row path builds it: a weigh-in by weight.values, a measurement as its event,
    a session, food entry or cardio entry as fitness_store._complete completes it (revision 1, its times, the zone),
    and a session's sets after it, numbered by the database in the order sent. Each written row is given as its id
    and revision, all _ledger and the held days read of it. The rows are built from their frozen values by the
    builders a part's write_units uses (P6)."""
    ids = {kind: iter(weight_store.allocate_many(s, kind, n)) for kind, n in (
        ("bodyweight", len(by_kind["bodyweight"])), ("measurement", len(by_kind["measurement"])),
        ("lift_session", len(by_kind["lift_session"])),
        ("food_entry", sum(len(r["unmatched"]) for r in by_kind["food_entry"])),
        ("cardio_entry", len(by_kind["cardio_entry"]))) if n}
    timed = by_kind["lift_session"] or by_kind["food_entry"] or by_kind["cardio_entry"]
    zone = s.scalar(select(User.time_zone).where(User.id == user.id)) if timed else None
    weigh_ins, events = [], []
    for r in by_kind["bodyweight"]:
        weigh_ins.append(_weigh_in_row(user.id, user.time_zone, r["date"], unit_values(r), next(ids["bodyweight"])))
        r["row"] = SimpleNamespace(id=weigh_ins[-1]["id"], revision=1)
    for r in by_kind["measurement"]:
        events.append(_event_row(user.id, user.time_zone, r["date"], unit_values(r), next(ids["measurement"])))
        r["row"] = SimpleNamespace(id=events[-1]["id"], revision=1)
    _insert(s, weight_store.readings, weigh_ins)
    _insert(s, measure_store.events, events)
    sessions, sets, foods = [], [], []
    for r in by_kind["lift_session"]:
        session, its_sets = _session_rows(user.id, zone, r["date"], unit_values(r), next(ids["lift_session"]))
        sessions.append(session)
        sets += its_sets
        r["row"] = SimpleNamespace(id=session["id"], revision=1)
    for r in by_kind["food_entry"]:
        v = unit_values(r)
        r["rows"] = []
        for e in v["entries"]:
            foods.append(_food_row(user.id, zone, r["date"], v["dedupe_key"], e, next(ids["food_entry"])))
            r["rows"].append(SimpleNamespace(id=foods[-1]["id"], revision=1))
    _insert(s, fitness_store.sessions, sessions)
    _insert(s, fitness_store.parts, sets, serial=True)
    _insert(s, fitness_store.eaten, foods)
    estimated = None
    if by_kind["cardio_entry"]:
        fresh = any(not r.get("kept") for r in by_kind["cardio_entry"])
        kg = body.current([(b.date, b.kg) for b in body.weigh_ins(s, user.id, today)], today) if fresh else None
        estimated = kg is not None if fresh else None
        runs = []
        for r in by_kind["cardio_entry"]:
            runs.append(_cardio_row(user.id, zone, r["date"], unit_values(r, cardio_estimate(r, kg)),
                                    next(ids["cardio_entry"])))
            r["row"] = SimpleNamespace(id=runs[-1]["id"], revision=1)
        _insert(s, fitness_store.cardio, runs)
    for r in to_write:
        if "held" in r:
            r["held"]["id"] = r["row"].id
    return {"cardio_estimated": estimated}


def write_units(s, user, part_units: list, zone: str) -> list[dict]:
    """One part's frozen units written (P6, section 6.4 step 9) with the row builders _write_many uses: ids from
    weight_store.allocate_many by kind, in the units' order, the units' frozen values and the run's zone, created_at
    now. Each unit carries its day's date (date, a date or its ISO text) beside its payload fields. Returns the item
    rows for _ledger's table, by position then ordinal, each with position, ordinal, part and grp; the caller adds
    batch_id."""
    def on(u):
        return u["date"] if isinstance(u["date"], date) else date.fromisoformat(u["date"])

    by_kind = {kind: [u for u in part_units if u["kind"] == kind] for kind in ORDER}
    sizes = {kind: (sum(len(u["values"]["entries"]) for u in units) if kind == "food_entry" else len(units))
             for kind, units in by_kind.items()}
    ids = {kind: iter(weight_store.allocate_many(s, kind, n)) for kind, n in sizes.items() if n}
    items = []

    def item(u, entry_id, part, ordinal):
        source = u.get("origin") or {}
        items.append(dict(user_id=user.id, namespace=source.get("namespace"), source_id=source.get("id"), part=part,
                          occurrence=u["occurrence"], content=u["content"], outcome="written", kind=u["kind"],
                          entry_id=entry_id, revision=1, position=u["k"], ordinal=ordinal, grp=u.get("g")))

    weigh_ins, events, sessions, sets, foods, runs = [], [], [], [], [], []
    for u in by_kind["bodyweight"]:
        weigh_ins.append(_weigh_in_row(user.id, zone, on(u), u["values"], next(ids["bodyweight"])))
        item(u, weigh_ins[-1]["id"], 0, 0)
    for u in by_kind["measurement"]:
        events.append(_event_row(user.id, zone, on(u), u["values"], next(ids["measurement"])))
        item(u, events[-1]["id"], 0, 0)
    for u in by_kind["lift_session"]:
        session, its_sets = _session_rows(user.id, zone, on(u), u["values"], next(ids["lift_session"]))
        sessions.append(session)
        sets += its_sets
        item(u, session["id"], 0, 0)
    for u in by_kind["food_entry"]:
        for part, e in enumerate(u["values"]["entries"]):
            foods.append(_food_row(user.id, zone, on(u), u["values"]["dedupe_key"], e, next(ids["food_entry"])))
            item(u, foods[-1]["id"], part, e["o"])
    for u in by_kind["cardio_entry"]:
        runs.append(_cardio_row(user.id, zone, on(u), u["values"], next(ids["cardio_entry"])))
        item(u, runs[-1]["id"], 0, 0)
    _insert(s, weight_store.readings, weigh_ins)
    _insert(s, measure_store.events, events)
    _insert(s, fitness_store.sessions, sessions)
    _insert(s, fitness_store.parts, sets, serial=True)
    _insert(s, fitness_store.eaten, foods)
    _insert(s, fitness_store.cardio, runs)
    return sorted(items, key=lambda x: (x["position"], x["ordinal"]))


def _limit() -> int:
    """The imported rows allowed in any IMPORT_HOURS: FOLDED_IMPORT_LIMIT on the folded surface, else IMPORT_LIMIT."""
    return FOLDED_IMPORT_LIMIT if import_store.folded() else IMPORT_LIMIT


def _wait_hours(times: list[datetime], over: int, now: datetime) -> int:
    """Hours until enough of the counted rows leave the window for this call to fit, at least 1."""
    leaves = times[min(over, len(times)) - 1] + timedelta(hours=IMPORT_HOURS) - now
    return max(1, math.ceil(leaves.total_seconds() / 3600))


def _review(s, user, to_write: list[dict], today: date) -> tuple[dict | None, list]:
    """(what a person must look at before these weigh-ins are saved, or None; the readings each was judged
    against). to_write is in the order the readings happened: each is judged against what the person held in its 7
    days and the rows of this call before it, never against a later one."""
    floor = today - timedelta(days=rules.OLDEST_DAYS)
    unusual, old, evidence, held = [], [], [], {}
    days = sorted({r["date"] for r in to_write if r["kind"] == "bodyweight"})
    # One read of every live reading the weigh-ins' 7 days cover; each day's baseline sliced from it, as
    # weight.baseline reads it (by date, then id)
    span = weight.counted(weight.readings(
        s, user.id, days[0] - timedelta(days=6), weight.through(days[-1], today)), today) if days else []
    dates = [row[0] for row in span]
    # Each row is judged against the readings of its 7 days held before the call and every earlier row of the call
    # dated on or after its 7 days' first day, as weight.unusual and weight.daily group them by date. The groups are
    # kept as running sums a date (P6 fix round, F3): a row costs the dates in its window, never the rows (a day may
    # hold 5,000 weigh-ins). Each sum adds the same Decimals in the same order the list's sum did, the held readings
    # of a date (by id) before the call's (in call order), so every answer is the same to the last digit.
    held_sum: dict[date, list] = {}  # a date's readings held before the call: [sum, count]
    for d, value, *_ in span:
        total = held_sum.setdefault(d, [0, 0])
        total[0] += Decimal(str(value))
        total[1] += 1
    both: dict[date, list] = {}  # a date's held readings, then the call's earlier rows: [sum, count]
    call: dict[date, list] = {}  # the call's earlier rows alone: [sum, count]
    first_at: dict[date, int] = {}  # where each date first came in the call, for the order its group takes
    call_dates: list[date] = []  # the call's dates so far, sorted
    held_dates: dict[date, list] = {}  # a row's date: the dates its 7 days hold readings on, sorted
    for k, r in enumerate(r for r in to_write if r["kind"] == "bodyweight"):
        on, kg = r["date"], r["kg"]
        start = on - timedelta(days=6)
        if on not in held:
            held[on] = span[bisect.bisect_left(dates, start):bisect.bisect_right(dates, on)]
            evidence.append([on, held[on]])
            held_dates[on] = sorted({d for d, *_ in held[on]})
        ahead = sorted(call_dates[bisect.bisect_left(call_dates, start):], key=first_at.get)
        groups = [both[d] if d in both else held_sum[d] for d in held_dates[on]]
        groups += [call[d] for d in ahead if d not in held_sum or d > on]
        if _unusual(groups, kg):
            means = [float(total / n) for total, n in groups]
            unusual.append({"row": r["n"], "date": on.isoformat(), "kg": rules.keep(kg, 2),
                            "average_kg": rules.keep(sum(means) / len(means), 2)})
        if on < floor:
            old.append(on)
        value = Decimal(str(kg))
        if on not in call:
            first_at[on] = k
            bisect.insort(call_dates, on)
            call[on] = [0, 0]
            both[on] = list(held_sum.get(on, (0, 0)))
        for total in (call[on], both[on]):
            total[0] += value
            total[1] += 1
    if not unusual and not old:
        return None, evidence
    return {"unusual": unusual, "older": {"rows": len(old), "from": min(old).isoformat(), "to": max(old).isoformat()}
            if old else None}, evidence


def _unusual(groups: list, kg) -> bool:
    """weight.unusual over readings already summed a date ([sum, count] each, in the order its groups take): more than
    3% from the mean of the daily means. False with no reading."""
    if not groups:
        return False
    avg = sum(total / n for total, n in groups) / len(groups)
    return abs(Decimal(str(kg)) - avg) > avg * Decimal("0.03")


def _review_words(review: dict, today: date) -> str:
    """The weigh-ins that need a yes, in a sentence or two. Every one is listed in weight_review."""
    parts, unusual, older = [], review["unusual"], review["older"]
    if unusual:
        shown = [f"{formatting.show(u['kg'], 'weigh_in')} on {formatting.day(u['date'], today)} against "
                 f"{formatting.show(u['average_kg'], 'weigh_in')}" for u in unusual[:PROBLEMS_SHOWN]]
        more = len(unusual) - len(shown)
        parts.append(f"{_n(len(unusual), 'weigh-in is', 'weigh-ins are')} more than 3% from the 7-day average before "
                     f"{'it' if len(unusual) == 1 else 'them'}: {lifts._joined(shown)}"
                     + (f", and {_count(more)} more." if more else "."))
    if older:
        span = _span(date.fromisoformat(older["from"]), date.fromisoformat(older["to"]), today)
        parts.append(f"{_n(older['rows'], 'weigh-in is', 'weigh-ins are')} more than 2 years old{',' if span else ''}"
                     f"{span}.")
    return " ".join(parts)


def _evidence(decided: list[dict], failed: list[dict], judged: list, bound: dict | None = None) -> list:
    """All that decides what this call writes: each row's content and outcome, the rows refused, and the readings
    its weigh-ins were judged against. Taken before the write, which gives the new rows their ids. bound: each row's
    source, occurrence and the entry a changed row names too."""
    return [[[r["n"], r["key"], r["outcome"], _taker_id(r["taker"]) if "taker" in r else None,
              [food.entry_tuple(e) for e in r.get("unmatched", ())],
              *([r.get("origin"), r["occurrence"], r.get("was")] if bound is not None else [])] for r in decided],
            [[f["row"], f["error"]] for f in failed], judged]


def _cardio_basis(s, user, to_write: list[dict]) -> list | None:
    """What a bound write's cardio estimate rests on beside its own weigh-ins: every live weigh-in of the person, by
    id and revision, as body.current reads them in _write. None when the call writes no cardio."""
    if not any(r["kind"] == "cardio_entry" for r in to_write):
        return None
    model = weight_store.model()
    return [list(row) for row in s.execute(select(model.id, model.revision).where(
        model.user_id == user.id, model.deleted_at.is_(None)).order_by(model.id))]


def decide(s, user, rows: list, units: dict, bound: dict) -> "import_parts.Decision":
    """The decide half of _run (P6, section 7): the rows checked and decided as a bound preview decides them, nothing
    written and no window or limit checked. Returns import_parts.Decision(out, bound): out exactly what
    _run(s, user, rows, True, units, bound=bound) answers, and bound the same dict _run fills (namespace, choices, by,
    page, decided, failed, evidence, replaced). out may be a refusal (an error), as _run's."""
    from app.services import import_parts
    return import_parts.Decision(_run(s, user, rows, True, units, bound=bound), bound)


def _unfinished(s, user_id: int) -> bool:
    from app.services import import_parts
    return import_parts.unfinished(s, user_id)


def _estimated(s, user, to_write: list[dict], today: date) -> bool | None:
    """A preview's cardio note: whether its cardio gets an estimate, a weigh-in held or to be written (a row that keeps
    its file's estimate needs none); None when it writes no cardio to estimate."""
    if not any(r["kind"] == "cardio_entry" and not r.get("kept") for r in to_write):
        return None
    return any(r["kind"] == "bodyweight" for r in to_write) or body.current(
        [(b.date, b.kg) for b in body.weigh_ins(s, user.id, today)], today) is not None


def _run(s, user, rows: list, dry: bool, units: dict, *, asking: list | None = None,
         approved: str | None = None, bound: dict | None = None) -> dict:
    """Check, decide, and write unless dry. With the new weight store active: asking is given the evidence when the
    weigh-ins need a review (or on any preview), and then nothing is written; approved is the evidence of the
    proposal being confirmed, and a call that no longer matches it writes nothing. bound (the folded surface,
    {namespace[, batch]}): the rules of a bound import; it is given the evidence, the decided rows and the refused
    ones, and a write records its batch."""
    today = users.today_for(user)
    now = db.utcnow()
    checked, failed, missed = _check_rows(s, user, rows, units, today, bound)
    to_write, day_taken, decided = _decide(s, user, checked, bound)
    review = None
    if weight_store.active():
        review, judged = _review(s, user, to_write, today)
        evidence = _evidence(decided, failed, judged, bound)
        if bound is not None:
            # A bound write rests on more than its rows: which weigh-ins need a review, the day it is today (a date's
            # two years, a future date), and the weigh-ins a cardio estimate reads. A change in any is a new preview.
            extra = {"today": today.isoformat(), "review": review, "cardio": _cardio_basis(s, user, to_write)}
            if bound.get("choices"):  # the page's held days: what was chosen, and what "file" would delete
                extra.update(choices=[[c["kind"], c["from"].isoformat(), c["to"].isoformat(), c["choice"],
                                       c.get("part")]
                                      for c in bound["choices"]], replaced=bound.get("replaced", []))
            evidence.append(extra)
            bound.update(evidence=evidence, decided=decided, failed=failed, missed=missed)
        if approved is not None:
            if common.fingerprint("baseline", {"rows": evidence}) != approved:
                return weight._expired()
            review = None
    writing = sum(_written_count(r) for r in to_write)
    since = now - timedelta(hours=IMPORT_HOURS)
    admission = common.ADMISSION.get()  # D5: the imported rows an erase removed still count
    times = sorted(_imported_since(s, user.id, since)
                   + (admission.carried("import", user.id, since) if admission is not None else []))
    limit = _limit()
    within = len(times) + writing <= limit
    if bound is not None and not dry and import_store.folded() and (
            writing > limit or not within or _unfinished(s, user.id)):
        # P6: past the window, over the limit, or behind an unfinished import of the account: nothing is written in
        # this request. The caller builds the plan from this decision, accepts it, and the runner writes it in parts.
        from app.services import import_parts
        out = _result(user, rows, True, units, decided, failed, day_taken, missed, to_write, len(times), within,
                      _estimated(s, user, to_write, today), today, review, bound)
        return {"defer": import_parts.Decision(out, bound)}
    if bound is not None and not dry and writing > limit:  # never fits, however long the person leaves it
        return rules.error("too_many_imported",
                           f"This import holds {_count(writing)} entries. Spotter imports at most "
                           f"{_count(limit)} in any {IMPORT_HOURS} hours. Nothing was saved.",
                           f"Split the rows into parts of at most {_count(limit)} entries by date range, and "
                           f"import one part a day.")
    if not dry and not within:
        over = len(times) + writing - limit
        wait = _wait_hours(times, over, now)
        return rules.error("too_many_imported",
                           f"{_count(len(times))} rows were imported in the last {IMPORT_HOURS} hours. This call "
                           f"would take it past {_count(limit)}. Nothing was saved.",
                           f"Wait {_count(wait)} hour{'s' if wait != 1 else ''}, then send it again.", wait_hours=wait)
    if review and not dry and asking is None:
        return weight._expired()
    if asking is not None and (dry or review):
        asking.append(evidence)
        dry = True
    cardio_estimated = None
    removed = _remove_replaced(s, user, bound) if bound is not None and not dry else []
    if not dry and to_write:
        cardio_estimated = _write(s, user, to_write, today)["cardio_estimated"]
    else:
        cardio_estimated = _estimated(s, user, to_write, today)
    if bound is not None and not dry:
        _ledger(s, user, decided, failed, bound["batch"], now, removed)
    return _result(user, rows, dry, units, decided, failed, day_taken, missed, to_write, len(times), within,
                   cardio_estimated, today, review, bound)


def _ranges(decided: list[dict], bound: dict | None = None) -> dict:
    def span(values):
        return {"lowest": min(values), "highest": max(values)} if values else None
    weights = [rules.keep(r["kg"], 2) for r in decided if r["kind"] == "bodyweight"]
    sizes = [r["value"] for r in decided if r["kind"] == "measurement" and r["measurement_kind"] in BODY_SIZES]
    if bound is None:  # every other surface, as before Stage 9: every set's weight, a bodyweight set's 0 too
        sets = [x["weight_kg"] for r in decided if r["kind"] == "lift_session" for x in r["sets"]]
    else:  # a weight lifted is above 0: a bodyweight set's 0, a band's 0 and an assisted lift's help are none
        sets = [x["weight_kg"] for r in decided if r["kind"] == "lift_session" for x in r["sets"]
                if x["weight_kg"] is not None and x["weight_kg"] > 0]
    km = [r["values"]["distance_km"] for r in decided if r["kind"] == "cardio_entry"
          if r["values"]["distance_km"] is not None]
    return {"bodyweight_kg": span(weights), "body_size_cm": span(sizes),
            "heaviest_set_kg": max(sets) if sets else None, "longest_km": max(km) if km else None}


def _counts(decided: list[dict], failed: list[dict]) -> dict:
    counts = {kind: {"written": 0, "already_there": 0, "day_taken": 0, "failed": 0} for kind in ORDER}
    for r in decided:
        if r["outcome"] == "changed":  # the folded surface: listed under changed, never counted by kind
            continue
        c = counts[r["kind"]]
        if r["kind"] == "food_entry":
            gone = r["unmatched"] if r["outcome"] in ("written", "day_taken") else []
            c["already_there"] += len(r["matched"])
            c[r["outcome"]] += len(gone)
        else:
            c[r["outcome"]] += 1
    for f in failed:
        if f["kind"] in counts:
            counts[f["kind"]]["failed"] += f["entries"] if f["kind"] == "food_entry" else 1
    return counts


def _result(user, rows, dry, units, decided, failed, day_taken, missed, to_write, imported, within,
            cardio_estimated, today, review=None, bound=None) -> dict:
    outcomes = {"written": 0, "already_there": 0, "day_taken": 0, "failed": len(failed)}
    if bound is not None:
        outcomes["changed"] = 0
    for r in decided:
        outcomes[r["outcome"]] += 1
    counts = _counts(decided, failed)
    ranges = _ranges(decided, bound)
    repeated = len(_repeated(decided))
    start, end = _dated(decided, failed)
    taken = [{"row": r["n"], "kind": r["kind"], "date": r["date"].isoformat(),
              "entry_id": _taker_id(r["taker"]), **({"by_row": r["taker"]["by_row"]} if r["taker"]["by_row"] else {})}
             for r in sorted(day_taken, key=lambda r: r["n"])]
    out = {
        "kind": KIND, "dry_run": dry, "rows": len(rows),
        "from": start.isoformat() if start else None, "to": end.isoformat() if end else None,
        "units": {name: units[field] for name, field in (("weight", "weight_unit"), ("distance", "distance_unit"),
                                                          ("length", "length_unit")) if field in units},
        "counts": counts, "row_outcomes": outcomes, "repeated_rows": repeated, "ranges": ranges,
        "day_taken": taken[:LISTED],
        "failed": [{k: v for k, v in f.items() if k not in ("entries", "on", "part", AT_KEY)} for f in failed[:LISTED]],
        "unknown_names": [{k: v for k, v in group.items() if k != SENT_KEY} for group in missed.values()],
        "more_failed": max(0, len(failed) - LISTED), "more_day_taken": max(0, len(taken) - LISTED),
        "imported_last_24h": imported, "import_limit": _limit(), "within_import_limit": within,
        "summary": summary_of(dry, len(rows), decided, failed, today, bound),
        "links": {"progress": links.page("progress"), **({"day": links.page("day", date=end)} if end else {})},
    }
    note = _note(dry, to_write, cardio_estimated, within, imported, out, bound is not None)
    if review:
        out["weight_review"] = review
        note = f"{note or ''} {_review_words(review, today)} Nothing is saved until the person confirms.".strip()
    if note:
        out["note"] = note
    if bound is not None:
        # entry_id is the row's own kind's (its kind) unless the source id was written as another kind (P6 fix round,
        # F1): then entry_kind names that kind, so the entry is never read as one of the row's kind. Only then, so an
        # answer whose entry is of the row's kind stays as it was, word for word.
        changed = [{"row": r["n"], "kind": r["kind"], "date": r["date"].isoformat(), "source": r["origin"],
                    "entry_id": r["was"], **({"entry_kind": r["was_kind"]} if r["was_kind"] != r["kind"] else {})}
                   for r in sorted(decided, key=lambda r: r["n"]) if r["outcome"] == "changed"]
        out.update(changed=changed[:LISTED], more_changed=max(0, len(changed) - LISTED))
    return out


def _repeated(decided: list[dict]) -> list[int]:
    """The rows (their n) that repeat an earlier row of the call: the same kind, day and content."""
    seen, out = set(), []
    for r in sorted(decided, key=lambda r: r["n"]):
        same = (r["kind"], r["date"], tuple(r["match"]) if isinstance(r["match"], list) else r["match"])
        if same in seen:
            out.append(r["n"])
        seen.add(same)
    return out


def _dated(decided: list[dict], failed: list[dict]) -> tuple:
    """(first, last) of the dates that passed, a refused row's included; (None, None) with none."""
    dated = [r["date"] for r in decided] + [f["on"] for f in failed if f.get("on")]
    return (min(dated), max(dated)) if dated else (None, None)


def summary_of(dry: bool, rows: int, decided: list[dict], failed: list[dict], today, bound=None, size=None) -> str:
    """A call's summary (_summary, then on a bound call the changed rows' line and the line of the notes not added
    (_notes_left; in the file's rows, each food is a row of its own)), its rows counted by size: size(ns),
    how many the rows numbered ns count for in the caller's unit; None, one a row, the call's own. The import page
    passes the file's rows each sent row was made from (import_file.file_rows), so every count it shows is in one
    unit. rows: how many rows were sent."""
    count = size or len
    by = {"written": [], "already_there": [], "day_taken": [], "changed": []}
    beaten = [r["n"] for r in decided if bound is not None and by_row(r)]
    for r in decided:
        if bound is None or not by_row(r):
            by[r["outcome"]].append(in_part(r))
    outcomes = {name: count(by[name]) for name in ("written", "already_there", "day_taken")}
    # In rows as sent, a row kept in part counts once, by what became of the rest of it, and what was refused of it is
    # said beside (_refused_in_part). The file's rows count line by line, so none is set apart there.
    rest = {} if size else {r["n"]: r["outcome"] for r in decided}
    outcomes["failed"] = count([in_part(f, out=True) for f in failed if f["row"] not in rest])
    in_rows = _refused_in_part(dry, [(f, rest[f["row"]]) for f in failed if f["row"] in rest])
    # Matched entries of food rows not already there whole: a written row, or a day-taken one, as counts has them.
    entries_there = sum(len(r["matched"]) for r in decided
                        if r["kind"] == "food_entry" and r["outcome"] in ("written", "day_taken"))
    start, end = _dated(decided, failed)
    text = _summary(dry, count(list(range(1, rows + 1))), outcomes, _counts(decided, failed), _ranges(decided, bound),
                    start, end, today, count(_repeated(decided)), entries_there, in_rows)
    if beaten:
        n = count(beaten)
        text += (f" {_n(n, 'row', 'rows')} {'is' if n == 1 else 'are'} left out for an earlier row of the same day: "
                 "Spotter keeps one such value a day.")
    if bound is not None:
        text += _added_words(decided, count, today, dry)
    if bound is not None and by["changed"]:
        text += " " + _words().IMPORT_CHANGED_LINE.format(rows=_n(count(by["changed"]), "row", "rows"))
    left = {r["n"]: r for r in decided if r.get("notes_left")} if bound is not None else {}
    if left:
        foods = [r["notes_left"] for r in left.values() if r["kind"] == "food_entry"] if size else []
        rows = count([n for n, r in left.items() if not (size and r["kind"] == "food_entry")]) + sum(foods)
        text += " " + NOTES_LEFT_LINE.format(rows=_n(rows, "row", "rows"))
    return text


# What became of the others of a row kept in part, by the row's outcome: (in a preview, after the write).
OTHERS = {"written": ("would go in", "went in"), "already_there": ("are already there",) * 2,
          "day_taken": ("are left out too", "were left out too"), "changed": ("are left out too", "were left out too")}


def _refused_in_part(dry: bool, kept: list[tuple]) -> str:
    """What was refused of the rows whose other sets or foods were not, what became of those others, and how to add what
    was refused; "" with no such row. kept: (the refusal, the row's outcome) each."""
    said = []
    for others in dict.fromkeys(OTHERS[outcome][not dry] for _, outcome in kept):
        rows = [f for f, outcome in kept if OTHERS[outcome][not dry] == others]
        numbers = [(sum(f["entries"] for f in rows if f["kind"] == kind), one, many)
                   for kind, one, many in (("lift_session", "set", "sets"), ("food_entry", "food", "foods"))]
        said.append(f"{lifts._joined([_n(*number) for number in numbers if number[0]])} in {_n(len(rows), 'row', 'rows')} "
                    f"{'was' if sum(number[0] for number in numbers) == 1 else 'were'} refused, not the whole "
                    f"{'row' if len(rows) == 1 else 'rows'}: the others {others}.")
    if said:
        said.append("To bring in what was refused too, correct it and preview again." if dry else
                    "To add what was refused, correct it and log it for its date.")
    return " ".join(said)


def _added_words(decided: list[dict], count, today, dry: bool) -> str:
    """What a bound call says of the days it adds up: how many rows, of which kinds, how many days, and one day's
    value; "" when no day has more than one row to write."""
    days = {key: rows for key, rows in _day_sums(r for r in decided if r["outcome"] == "written").items()
            if len(rows) > 1}
    if not days:
        return ""
    kinds = lifts._joined([rules.KIND_WORDS[k].lower() for k in measure_store.ADDING if any(k == x for _, x in days)])
    rows = count([r["n"] for some in days.values() for r in some])
    on, kind = max(days)
    first = f"{rules.KIND_WORDS[kind].lower()} on {formatting.day(on, today)}: {measurements.shown(kind, day_sum(days[on, kind]))}"
    return (f" {_n(rows, 'row', 'rows')} of {kinds} {'are' if dry else 'were'} added together by day, into "
            f"{_n(len(days), 'day', 'days')} ({first}).")


def _taker_id(taker: dict) -> int | None:
    """The id of the entry that holds the day: a held one's, or a row of this call's once written. None for a
    row of this call in a preview: by_row names it."""
    return taker["id"]


def _span(start, end, today) -> str:
    if start is None:
        return ""
    if start == end:
        return f" on {formatting.day(start, today)}"
    return f" from {formatting.days(start, end, today)}"


def _listing(counts: dict) -> str:
    return lifts._joined([_n(counts[k]["written"], *NOUNS[k]) for k in ORDER if counts[k]["written"]])


def _summary(dry: bool, total: int, outcomes: dict, counts: dict, ranges: dict, start, end, today,
             repeated: int = 0, entries_there: int = 0, in_rows: str = "") -> str:
    """The preview, written and run-again sentences: see the module notes."""
    span = _span(start, end, today)
    there, taken, refused = outcomes["already_there"], outcomes["day_taken"], outcomes["failed"]
    listing = _listing(counts)
    if dry:
        parts = ["Preview, nothing written.", f"{_n(total, 'row', 'rows')}{span}.",
                 f"Would write {listing}." if listing else "Would write nothing."]
        if entries_there:
            parts.append(f"{_n(entries_there, 'food entry', 'food entries')} in those rows "
                         f"{'is' if entries_there == 1 else 'are'} already there.")
        if repeated:
            parts.append(f"{_n(repeated, 'row repeats', 'rows repeat')} an earlier row of this call.")
        if there:
            parts.append(f"{_n(there, 'row is', 'rows are')} already there.")
        if taken:
            parts.append(f"{_n(taken, 'row falls', 'rows fall')} on days Spotter already holds.")
        if refused:
            parts.append(f"{_n(refused, 'row was', 'rows were')} refused.")
        if in_rows:
            parts.append(in_rows)
        weights = ranges["bodyweight_kg"]
        if weights:
            lo, hi = (formatting.show(weights[k], "weigh_in") for k in ("lowest", "highest"))
            parts.append(f"Every weigh-in is {lo}." if lo == hi else f"Weigh-ins run from {lo} to {hi}.")
        sizes = ranges["body_size_cm"]
        if sizes:
            lo, hi = (formatting.show(sizes[k], "cm") for k in ("lowest", "highest"))
            parts.append(f"Every body size is {lo}." if lo == hi else f"Body sizes run from {lo} to {hi}.")
        if ranges["heaviest_set_kg"]:
            parts.append(f"The heaviest set is {formatting.show(ranges['heaviest_set_kg'], 'weight_kg')}.")
        if ranges["longest_km"]:
            parts.append(f"The longest distance is {formatting.show(ranges['longest_km'], 'km')}.")
        return " ".join(parts)
    again = f" {_n(repeated, 'row', 'rows')} repeated an earlier row of this call." if repeated else ""
    if there == total:
        beside = again + (f" {in_rows}" if in_rows else "")
        if total == 1:
            return f"Nothing new: the row{span} is already there.{beside}"
        return f"Nothing new: all {_n(total, 'row', 'rows')}{span} are already there.{beside}"
    parts = [f"Imported {_count(outcomes['written'])} of {_n(total, 'row', 'rows')}{span}"
             + (f": {listing}." if listing else ".")]
    if entries_there:
        parts.append(f"{_n(entries_there, 'food entry', 'food entries')} in those rows "
                     f"{'was' if entries_there == 1 else 'were'} already there.")
    if repeated:
        parts.append(again.strip())
    if there and entries_there:  # beside the food entries' sentence: say these are rows
        parts.append(f"{_n(there, 'row was', 'rows were')} already there.")
    elif there:
        parts.append(f"{_count(there)} {'was' if there == 1 else 'were'} already there.")
    if taken:  # beside the food entries' sentence, these are named rows too
        parts.append(f"{_n(taken, 'row', 'rows') if entries_there else _count(taken)} "
                     f"{'was' if taken == 1 else 'were'} left out: "
                     f"{'its day already holds' if taken == 1 else 'their days already hold'} an entry.")
    if refused and entries_there:  # beside the food entries' sentence: say these are rows, as above
        parts.append(f"{_n(refused, 'row was', 'rows were')} refused.")
    elif refused:
        parts.append(f"{_count(refused)} {'was' if refused == 1 else 'were'} refused.")
    if in_rows:
        parts.append(in_rows)
    parts.append("Nothing was replaced.")
    return " ".join(parts)


def _note(dry: bool, to_write: list[dict], cardio_estimated, within: bool, imported: int, out: dict,
          bound: bool = False) -> str | None:
    notes = []
    if any(r["kind"] == "lift_session" for r in to_write):
        notes.append(SESSION_NOTE)
    if cardio_estimated is not None:
        notes.append(CARDIO_ESTIMATE_NOTE if cardio_estimated else NO_WEIGH_IN_NOTE)
    if out["more_failed"]:
        notes.append(f"The first {_count(LISTED)} refused rows are listed, and {_count(out['more_failed'])} more "
                     f"{'was' if out['more_failed'] == 1 else 'were'} refused.")
    if out["more_day_taken"]:
        notes.append(f"The first {_count(LISTED)} rows left out for a held day are listed, and "
                     f"{_count(out['more_day_taken'])} more {'was' if out['more_day_taken'] == 1 else 'were'} left out.")
    if dry and not within and bound and import_store.folded():
        # P6: a yes past the window is accepted, and Spotter writes the rest itself as the window allows
        notes.append(f"Spotter imports at most {_n(_limit(), 'entry', 'entries')} in any {IMPORT_HOURS} hours, and "
                     f"{_n(imported, 'was', 'were')} imported in the last {IMPORT_HOURS} hours: on a yes, Spotter "
                     "writes what fits now and the rest by itself later.")
    elif dry and not within:
        notes.append(f"Sent to be written, this call would be refused: {_count(imported)} rows were imported in the "
                     f"last {IMPORT_HOURS} hours, and the most is {_count(_limit())}.")
    return " ".join(notes) or None

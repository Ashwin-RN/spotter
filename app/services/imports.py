"""Import: a person's history brought over from another app, many dated rows in one call.

import_entries(user_id, data, by)
    data: rows (1 to 200 dated rows of mixed kinds), dry_run (true unless false is sent), weight_unit
    (kg, lb, st or st_lb), distance_unit (km or mi), length_unit (cm or in), token (a preview's), source (the app the
    rows came from) and own (names to keep as the person's own exercises). A unit is never assumed: a call whose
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
    keep them at the column's 2 dp, a weigh-in apart, which is kept unrounded with the number, unit and time it was
    written with. So the same file gives the same stored numbers every time. A
    refusal of a converted number quotes it as sent, with the range, in the call's unit.
      lift_session  sets [{exercise, weight, reps, times?, time_s?, distance?}] (times 1 to 20: one item for "3 sets
                    of 5"), notes?. At most 60 sets once times is counted. Each set is checked by what its lift
                    records: reps, a time, or a distance and time. An own lift a call makes records what its sets
                    show (_own_records).
      bodyweight    weight, notes?
      measurement   measurement_kind, value, notes?
      food_entry    entries [{description, kcal, meal, protein_g?, carbs_g?, fat_g?, portion?, notes?}] (1 to 30): the
                    other app's own numbers, stored as you_said, estimated false. From a Spotter export also who
                    supplied the number (_food_kept).
      cardio_entry  exercise, minutes, distance?, incline_pct?, speed? (in the call's distance unit an
                    hour, converted as distance is), avg_hr?, machine_kcal?, notes?

    Each row is checked by the rules its own log function uses (app.rules, lifts, body, food,
    cardio); a refusal names the row by its number as sent, from 1. A row that fails is left out, and
    the others go on. A name not on the exercise list is never
    guessed: the row fails with the closest names, and unknown_names groups each name once.
    A row that holds several things, a day's foods or a session's sets, keeps the others when some are refused, but
    for an exercise name Spotter does not know (_check_lift): they go in, and the row is listed as failed too, what was
    refused of it with the reasons; the summary counts the row once, as in, and says beside it how many were refused
    (_refused_in_part).

    The date: YYYY-MM-DD is that date. A timestamp with a non-zero offset keeps its own local date.
    One in UTC (Z or +00:00) is turned into the person's zone, and is the entry it wrote before, whatever the zone is
    now and whatever the person changed of the entry since: the moment and the zone are kept on its item, as imported
    (_as_stored). One with no offset is refused. A timestamp
    starts with YYYY-MM-DD (rules.ISO_DAY); any other form of a date (20261116, 2026-W01-1) is invalid_date.
    Never after today, and back to EARLIEST; ordinary logging keeps its two years.

    A row may carry source {namespace, id}, the call source, a namespace for every row. A row with an id is matched by
    the account, namespace and id first: the same id with the content it was imported with (every stored field, a
    time and an unrounded number too) is already there, and holds the entry that id wrote, never another; with other
    content it is changed, shown, and never written.

    The rule for every row its source id did not decide, judged against what the person held before the call:
      already there  the row matches an entry of that kind on that date: a live one, or a soft-deleted
                     one that was imported, so a row the person deleted never comes back. Or an
                     imported row of this person, on any date, live or deleted, holds the key this row
                     would be stored under: an edit keeps an imported row's key (entries.edit_entry),
                     so a row the person edited, moved or deleted is not written again
      day taken      no match, and that date holds a live entry of that kind: never added to, never
                     replaced. The result names the entry.
      written        otherwise
    A measurement keeps one value a day, so a row written earlier in the call counts as held for the rows after it, but
    steps and water add up over their day: a day's rows of them are judged together (_decide_sums), and each is written
    as one event. For every other kind
    each held entry matches one row only, and rows of the same call do not take each other's day, so
    two identical rows in one call both go in (occurrence), and both match when it runs again. Every row of
    the call first takes the imported rows that hold its own key, and only then does the value match run
    for what is left, so a row the person moved onto the day of another row is matched by its own row.
    A held day of measurements is held as its value (measure_store.days). A deleted entry an undo took back holds no
    row (_undone): an import after an undo writes again, and none of the undone entries is already there.

    What a row says of a set, a workout or a cardio entry beside its numbers stands flat beside its other fields, by the
    names log takes (shapes.DETAILS), and is checked by the same details.check: reps_left or rpe of a set, effort of the
    whole. start is when a workout or a cardio entry began (_start). A set item's times each have its details. None of it
    is in a key or in a row's content, so an import from before it was read is still already there.

    Filling, one rule (_fills): a row that matches a live entry, by its source, its key or its values, gives it each
    detail, and the start, that nobody has given. It changes none, clears none, adds no set and moves no number. What was
    given and taken out since stays out: as the versions it keeps show it (_taken_out), and, once they are gone, because
    an entry offered the same before is given nothing (said_digest, on its item). A detail goes to the set it was said of,
    or, where that can not be told, to none (_could_be). A row
    whose source id brings other content is shown as changed, never written, and fills. What is filled is counted by
    itself in the preview (filled_words), is part of the evidence, keeps a version of each entry (fill) and is an updated
    item of the batch, so the undo puts the entry back as it does any other it changed.

    A note on a row, a food's on its own entry. One form for none: a checked row or food holds notes only with text
    (_noted), so a file read in before notes were kept has the same content and is still already there. A note past its
    limit refuses the row and is never cut here. With a source id, a changed note is changed content, as above. A row
    matched by its key or values writes nothing, its note included: the notes the matched entries lack are counted
    (_notes_left), and the summary says so (NOTES_LEFT_LINE). A row of the page whose details were in its note before the
    page read them says that note too (notes_before): its key and its content with it are the row's own as well (_row_keys,
    _contents), so what an earlier import wrote of it is found as any row's own is, moved, changed or deleted.

    Order of work: weigh-ins (the timed ones of a day first), measurements, lift sessions, food, cardio; within a kind
    by date. So imported cardio gets its calorie estimate from body weight now, imported weigh-ins included. A Spotter
    export read back on the import page or in a chat (namespace spotter) may carry each cardio entry's own estimate,
    estimated_kcal and estimate_weight_kg: with both, the entry keeps them as the file has them, so a round trip leaves
    them as they were; with both sent blank it keeps none, as the export had none; with either left out, and for every
    other app's file, it is estimated from body weight now.

    Whole-call refusals, nothing written: the write limit (the call is one write, a dry run too),
    time_zone_not_set, invalid_field (a field the call does not take, a dry_run
    that is neither true nor false), invalid_unit, rows_out_of_range, missing_unit and items_out_of_range (more than
    1,000 sets and food entries, a set item counted as its times, security part 2, D34).

A preview and its yes (Stage 9, the owner's picks D5 and D6):
    A preview (dry_run true or left out; only true, false or left out are taken) writes no entry. It returns token,
    expires_at and batch: the token is a proposal (weight.pend) bound to the account, its authority and the evidence
    each row was decided on, for weight.HOLD; the batch is staged, with the six counts (ready, duplicate, changed,
    ambiguous, excluded, invalid). A weigh-in to be written needs a look when it is more than 3% from the average of
    its 7 days (weight.unusual), judged in the order the readings happened, or is more than two years old: a preview
    lists these under weight_review.
    A write (dry_run false) that sends the token writes exactly the previewed set, the rows sent being the previewed
    rows, or nothing at all and proposal_expired when the token ran out, was spent, or anything the rows were decided on
    has changed: the evidence is each row's outcome, the readings its weigh-ins were judged against, which of them need
    a look, the person's today, and with cardio to write every live weigh-in its calorie estimate rests on. A write with
    no token writes nothing: it answers missing_field, field token, with a fresh preview and its token, as
    entries.revision_asked does for a revision. A token sent again after its batch was published answers already_done
    with that batch, and writes nothing. The token is taken here only: log's confirm and cancel (weight.resolve) answer
    it as expired and leave it; cancel() cancels it.
    A published write records its batch and one item for each entry written (its kind, id and revision once
    committed), in the write's own transaction. Its entries and items take their ids by kind at once and go CHUNK rows
    to a statement (_write, _ledger).
    The import limit is IMPORT_LIMIT imported rows created in any 24 hours, counted over the five entry tables,
    deleted ones included, when a write publishes. A yes past it, or behind an import still being written, is accepted
    whole and written in parts (app/services/import_parts.py).
    The import page (app/services/import_file.py) stages a file's rows and binds its preview the same way (bound page),
    with bound choices: the person's choice for a held day (day taken), the last that covers it. "file" makes the day
    the file's rows: every row of it is written, one that was already there or changed among them, and every live entry
    of that day and kind (a cardio entry's exercise too, a measurement's kind too: waist and hips of one day are two
    choices) is deleted through the delete's own path, one a row matched and one edited since among them; each is an
    updated item, so an undo restores it. "both" writes the file's rows beside the person's, for weigh-ins, sessions and
    cardio only: food and measurements are totals, never added to another source's. A day of measurements is judged as
    it will stand (measure.judged), at the preview and at the write. The choices and the revisions of the entries "file" deletes are part of the evidence.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit), before any other read or work.
"""

import bisect
import hashlib
import json
import logging
from types import SimpleNamespace
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.orm import selectinload

from app import (db, details, fitness_store, formatting, import_store, links, measure_store, metrics, rules, shapes, users,
                 weight_store)
from app.models import FOOD_SOURCES, IMPORTED, User
from app.services import body, cardio, common, food, lifts, measure, measurements, weight
from app.services.common import check_by, check_data, check_write_limit, exercises, is_key, lock_user, no_account
from app.services.entries import SESSION_NOTE

log = logging.getLogger(__name__)

KIND = "import"
ROWS = (1, 200)
ITEMS_MAX = 1_000          # set items and food entries together, in one call
IMPORT_LIMIT = common.IMPORT_LIMIT  # imported rows created in any IMPORT_HOURS, the owner's word
CHUNK = 500                # rows one INSERT writes (_insert)
IN_LIST = 500              # the most values one IN list of a read holds (P6): longer lists go in chunks of this many
IMPORT_HOURS = common.IMPORT_WINDOW_HOURS
LISTED = 50                # the most rows failed and day_taken each list
TIMES = (1, 20)
PROBLEMS_SHOWN = 3         # the most problems one row's message repeats
EARLIEST = rules.EARLIEST  # a reviewed weigh-in may be this old: before it, the year is a mistake
NO_TIME = datetime.min.replace(tzinfo=timezone.utc)  # sorts rows with no time; never compared with a real one
BOTH_KINDS = ("bodyweight", "lift_session", "cardio_entry")  # "keep both": never for a total (food, a measurement)
ACTIVITIES = ("lift_session", "cardio_entry")  # two of these with other source ids are two, whatever their numbers

ORDER = ("bodyweight", "measurement", "lift_session", "food_entry", "cardio_entry")
ROW_FIELDS = {
    "lift_session": ("sets", "notes"),
    "bodyweight": ("weight", "notes"),
    "measurement": ("measurement_kind", "value", "notes"),
    "food_entry": ("entries",),  # a food's note is its entry's own field (BOUND_FOOD_FIELDS), never the row's
    "cardio_entry": ("exercise", "minutes", "distance", "incline_pct", "speed", "avg_hr", "machine_kcal", "notes"),
}
SET_FIELDS = ("exercise", "weight", "reps", "times")
TIMED_SET_FIELDS = (*SET_FIELDS, "time_s", "distance_m", "distance", "units")  # a set on the import page (_check_lift)
# What a row says beside its numbers: each level's names, those log takes too (shapes.detail_names), and a whole's start
START = "start"
# The note a session or a cardio row of the page had while its details were still kept in it, when that is not the note it
# has now ("" where it had none): no field of the entry, only what an earlier import of the row is known by (_row_keys)
NOTES_BEFORE = "notes_before"
SAID_NAMES = {level: frozenset(shapes.detail_names(level)) for level in ("set", *ACTIVITIES)}
SAID_LISTED = {"set": tuple(row.name for row in shapes.details_of("set")),
               **{kind: (START, *(row.name for row in shapes.details_of(kind))) for kind in ACTIVITIES}}
FOOD_FIELDS = ("description", "kcal", "meal")
# Page and chat alike (Stage 9, fix job F): what log keeps of a food, each as the file gives it.
BOUND_FOOD_FIELDS = (*FOOD_FIELDS, *rules.MACROS, "portion", "notes")
# A Spotter export read back (namespace spotter): who supplied the number, the macros' mark, and a saved or USDA food's
# amount and USDA id, as its food_entries.csv names them (_food_kept).
SPOTTER_FOOD_FIELDS = (*BOUND_FOOD_FIELDS, "source", "estimated", "macros_estimated", "servings", "grams", "usda_fdc_id")
CALL_FIELDS = ("rows", "dry_run", "weight_unit", "distance_unit", "length_unit")
BOUND_FIELDS = (*CALL_FIELDS, "token", "source", "own")
NAMESPACE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,31}")  # a source's namespace: the app, such as hevy
SPOTTER_SOURCE = "spotter"  # a Spotter export's own namespace, as the import page names it (import.js SHAPES)
SOURCE_ID = (1, 128)  # characters of a source id
UNITS = rules.UNITS  # the one table of factors, and its helpers below, are rules' (contract units.md, decision 15)
BODY_SIZES = tuple(k for k, (unit, *_rest) in rules.MEASUREMENTS.items() if unit == "cm")
NOUNS = {"bodyweight": ("weigh-in", "weigh-ins"), "measurement": ("measurement", "measurements"),
         "lift_session": ("lift session", "lift sessions"), "food_entry": ("food entry", "food entries"),
         "cardio_entry": ("cardio session", "cardio sessions")}
# A call's summary, when a row already there came with a note its entry does not have (_notes_left)
NOTES_LEFT_LINE = "The notes on {rows} already there were not added."
DATE_NOUNS = {"bodyweight": "weigh-ins", "measurement": "measurements", "lift_session": "sessions",
              "food_entry": "meals", "cardio_entry": "cardio sessions"}

DATE_FIX = "Give each row its date: YYYY-MM-DD, or its timestamp with its offset."
UNIT_FIX = ("Use kg, lb, st or st_lb for weight_unit (st_lb: stones and pounds as one value, such as 12 st 4 lb), km "
            "or mi for distance_unit, cm or in for length_unit.")
MEAL_FIX = "Give meal on each entry: breakfast, lunch, dinner or snack, as the export names it."
CARDIO_ESTIMATE_NOTE = "Calorie estimates for imported cardio use body weight now, as every earlier-dated entry's does."
NO_WEIGH_IN_NOTE = "No weigh-in yet, so imported cardio has no calorie estimate."

_AT = re.compile(r"^(Set|Entry) (\d+): ")


# ---------------------------------------------------------------- small pieces

def _count(n: int) -> str:
    return formatting.show(n, "count")


def _n(n: int, one: str, many: str) -> str:
    """'1 row', '214 rows': the count through the formatter, then the word."""
    return f"{_count(n)} {one if n == 1 else many}"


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


# rules' converted, inward and call_unit, under this module's names.
_converted, _inward, _call_unit = rules.converted, rules.inward, rules.call_unit

# Stone (Stage 9, job U): st, a weight in stones (14 lb, 6.35029318 kg, exactly), and st_lb, a weight in stones and
# pounds as one value, such as "12 st 4 lb", read as its pounds first (read_stones).
# A weigh-in sent in either keeps its original in pounds, exactly (weight_reading's original_unit holds kg or lb).
STONE, STONE_UNITS, STONES_AND_POUNDS = rules.STONE, rules.STONE_UNITS, rules.STONES_AND_POUNDS
WHOLE_STONES, read_stones = rules.WHOLE_STONES, rules.read_stones


def _table(field: str) -> dict:
    """The units a field takes here: rules' table, and stone for a weight (STONE_UNITS)."""
    return {**UNITS[field], **STONE_UNITS} if field == "weight_unit" else UNITS[field]


def _pounds(value):
    """read_stones' first part: the pounds of a weight in stones and pounds, or what does not read as it came."""
    return read_stones(value)[0]


def _from_stones(raw: dict, unit: str | None, page: bool) -> tuple[dict, list[dict]]:
    """(the row with each weight sent in st_lb read as its pounds (read_stones), so lb's factor converts it; the
    refusals of those that do not read): a weigh-in's under the row's unit, and a set's under its own unit on the
    import page, else the row's. A refused weight is never checked as pounds: a refused weigh-in goes back with its
    weight as sent, and its row's weight check is skipped (_check_rows); a refused set goes on at 0, so its weight is
    refused once and its other faults are still said. Any other row as it came."""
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
                                   UNIT_FIX)
        chosen[field] = key
    return chosen, None


# What each unit measures, in a refusal: "2 rows hold a weight."
UNIT_HELD = {"weight_unit": "a weight", "distance_unit": "a distance or a speed", "length_unit": "a body size"}


def _held_quantity(row, set_distance: bool = False) -> set[str]:
    """The units this row needs, from the row as sent: a weigh-in's or a set's weight, a cardio entry's distance
    or speed, a body size's value. A field left out or blank holds nothing. A row that is not what its kind
    takes needs nothing here: its own checks refuse it. set_distance (an assistant's import, fix job F): a set's
    distance, in the call's distance unit, needs distance_unit too."""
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
    beside miles an hour. With none, its speed is in its distance_unit."""
    if value is None:
        return {}, None
    speed = kind == "cardio_entry"
    if not isinstance(value, dict) or set(value) - set(UNITS) - ({SPEED_UNIT} if speed else set()):
        return {}, rules.error("invalid_field", "units must name weight_unit, distance_unit or length_unit"
                               + (", or speed_unit for a cardio entry's speed." if speed else "."), UNIT_FIX)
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

def _date(raw, user, today: date, noun: str) -> tuple[date | None, dict | None]:
    """The stored date for a row's date, back to EARLIEST: see the module notes."""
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
    if err is not None and err["error"] == "date_too_old":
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


def _told(level: str, raw: dict, own: frozenset, what: str, takes: tuple, where: str = "") -> tuple[dict, list[dict]]:
    """(what a row, or a set of one, says of itself beside its own fields (own), as it was sent: each name that is a
    detail's of this level (SAID_NAMES); the refusals of every other field). takes: what the refusal lists."""
    if raw.keys() <= own:  # as most are: nothing said, and nothing to refuse
        return {}, []
    said = {k: v for k, v in raw.items() if k not in own and shapes.key(k) in SAID_NAMES.get(level, ())}
    return said, _unknown_fields(raw, (*own, *said), what, f"{what.capitalize()} takes: {', '.join(takes)}", where)


def _start(value, user, on: date) -> tuple[str | None, dict | None]:
    """When a workout or a cardio entry began, as it is kept in original_time, or None with none sent; and what is wrong
    with it, in log's words (common.stated_time). Its day is the row's by the person's time zone, as log has it, or by
    the clock it is written in, as a row's own date is read (_date): somebody who trained in another zone has both."""
    if _blank(value):
        return None, None
    instant, err = common.stated_time(user, value, on)
    if err is not None and _on_day(value, on, ()):
        instant, err = datetime.fromisoformat(value), None
    return (None, err) if err else (instant.isoformat(), None)


def _on_day(start, on: date, zones: tuple) -> bool:
    """Whether a start is on this day by the clock it is written in, or by one of these time zones."""
    try:
        instant = datetime.fromisoformat(start)
        return instant.utcoffset() is not None and (instant.date() == on or any(
            instant.astimezone(users.zone_for(zone)).date() == on for zone in zones))
    except (TypeError, ValueError, OverflowError):
        return False


def _check_lift(raw: dict, today, by_name: dict, factor: float, far: float,
                own_units: bool) -> tuple[dict | None, list[dict], list]:
    """(checked, errors, missed names): a session through rules.check_session, set by set as sent, then
    times counted out. Weights are converted first. The date was checked already, back to EARLIEST (_date), so
    check_session judges the sets on today's date.
    A set may carry time_s (whole seconds) and a distance, as distance_m (metres, as Spotter's own export and log name
    it) or as distance in the call's distance unit (far, its factor), and every lift is taken, each set checked by what
    its lift records (R6): a hold's time, a carry's distance and time.
    own_units: a set may name its own units (the page's row_units); an assistant's set takes the call's units only.
    A refused set is left out and the session's other sets go in, as a food row's other entries do (_check_food), with
    left_out saying which sets and why. The session is refused whole when no set of it is left, when what is wrong is
    not one set's (its note, its number of sets), and, the one special case, when a set names an exercise Spotter does
    not know: the answer to that is to choose the name and send the session again, and one already written without
    those sets would hold its day against it."""
    errors = []
    items = raw.get("sets")
    sent = items if isinstance(items, list) else []
    converted, times, missed, factors, told = [], [], [], [], []
    names = list(by_name)
    lo, hi = rules.SESSION_SETS
    if len(sent) > hi:  # as log_lifts refuses it: never a session cut short
        return None, [rules.error("sets_count_out_of_range", f"The session has {_count(len(sent))} set items. It needs "
                                  f"{lo} to {hi}.", f"Send {lo} to {hi} items a session: one a set, or one with times "
                                  "for sets that repeat.")], missed
    takes = TIMED_SET_FIELDS if own_units else tuple(f for f in TIMED_SET_FIELDS if f != "units")
    own_fields, listed = frozenset(takes), (*takes, *SAID_LISTED["set"])
    for k, item in enumerate(sent, start=1):
        item = item if isinstance(item, dict) else {}
        where = f"Set {k}"
        said, errs = _told("set", item, own_fields, "a set", listed, where)
        errors += errs
        if said:
            said, errs = common.details_sent("set", said, where=where)
            errors += errs
        told.append(said)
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
        weighed, ran = factor, far
        if item.get("units") is not None:  # the set's own units (row_units): the import page
            own, err = row_units(item.get("units"))
            if err:
                errors.append({**err, "message": f"{where}: {err['message']}"})
            weighed = _table("weight_unit")[own["weight_unit"]] if "weight_unit" in own else factor
            ran = UNITS["distance_unit"][own["distance_unit"]] if "distance_unit" in own else far
        factors.append(weighed)
        one = {"exercise": item.get("exercise"), "weight_kg": _converted(item.get("weight"), weighed),
               "reps": item.get("reps"), "time_s": item.get("time_s"), "distance_m": item.get("distance_m")}
        if not _blank(item.get("distance")):
            if not _blank(item.get("distance_m")):
                errors.append(rules.error("invalid_field", f"{where}: distance and distance_m are both sent.",
                                          f"Send one distance on set {k}."))
            km = rules.to_float(_converted(item.get("distance"), ran))
            one["distance_m"] = item.get("distance") if km is None else km * 1000
        converted.append(one)
    if not isinstance(items, list):
        converted = items  # check_session refuses it in its own words
    _, sets, err = rules.check_session(today, converted, names, today, pounds=False)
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
    if errors and err is None and not missed:
        rest = _good_sets(errors, times)
        if rest is not None:
            keep, places = rest
            row, errs, _ = _check_lift({**raw, "sets": [sent[k] for k in keep]}, today, by_name, factor, far,
                                       own_units)
            if row is not None:
                row["left_out"] = {"errors": errors, "entries": len(places), "part": (tuple(places), sum(times))}
                return row, [], missed
    errors += [err] if err else []
    if errors:
        return None, errors, missed
    expanded = [{**x, "details": said} if said else x for x, said, count in zip(sets, told, times) for _ in range(count)]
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
                        for ex, n, w, r, t, d, *_ in sets))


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
    sent_in = "in" if kind in BODY_SIZES and factor != 1.0 else unit
    text = str(raw["value"]).strip()  # as measure.record keeps it
    # source: the number and unit as the export wrote them, kept beside the value
    return {"measurement_kind": kind, "value": value, "unit": unit, "match": (kind, float(value)),
            "source": (text if 0 < len(text) <= 48 else str(value), sent_in)}, []


def _check_food(s, user_id: int, raw: dict, spotter: bool) -> tuple[dict | None, list[dict]]:
    """Each entry through food._check_entry, as log_food checks it, with a meal required and no ids:
    the other app's own number, stored as you_said. protein_g, carbs_g, fat_g, portion and notes are kept as the file
    gives them, and of a Spotter export (spotter) what _food_kept reads."""
    allowed = SPOTTER_FOOD_FIELDS if spotter else BOUND_FOOD_FIELDS
    items = raw.get("entries")
    lo, hi = food.ENTRIES
    if not isinstance(items, list) or not lo <= len(items) <= hi:
        count = len(items) if isinstance(items, list) else 0
        return None, [rules.error("invalid_field", f"entries holds {_count(count)}. It needs {lo} to {hi}.",
                                  "Send entries as a list: one object per food, each with description, kcal and meal.")]
    errors, checked, ordinals = [], [], []
    for k, item in enumerate(items, start=1):
        mine = _check_food_entry(s, user_id, item, allowed, spotter, f"Entry {k}")
        if isinstance(mine, list):
            errors += mine
        else:
            checked.append(mine)
            ordinals.append(k)
    if not checked:
        return None, errors
    # ordinals: each checked entry's place in the row as sent, from 1, aligned with entries and never inside one
    # (_content hashes the entries): an item's key past a refused entry keeps the file's order (P6)
    out = {"entries": checked, "ordinals": ordinals, "match": [_food_match(e) for e in checked]}
    if errors:  # the day's other entries go in; the ones refused are left out, each with its reason (T-C)
        out["left_out"] = {"errors": errors, "entries": len(items) - len(checked)}
    return out, []


def _food_match(e: dict) -> tuple:
    """What a food entry is matched by: its meal, words and kcal."""
    return e["meal"], e["description"].casefold(), int(e["kcal"])


def _check_food_entry(s, user_id: int, item, allowed: tuple, spotter: bool, where: str):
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
    if entry is not None:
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
    """A food entry of an import, checked by log's rules as a stated number, given what the file says of it
    (Stage 9, fix job F). Nothing is estimated or worked out: each number is the file's.
    The macros' mark: null with no macro. Another app's macros are the file's numbers, so false. A Spotter export's
    mark is its own, true or false; left blank, true, as log reads a mark left out.
    Its mark of the kcal is of a saved food's entry alone: every other source says it by itself.
    Who supplied the number: another app's file, and a Spotter row with no source, stays you_said with estimated
    false: the model has no value for "from a file", and the entry's logged_by import
    says where it came from. A Spotter row keeps its source: you_said, claude_estimate (estimated true), saved_food
    with its servings, or usda with its grams and USDA id. The saved food's id is not kept: saved foods are not
    imported, so an id from another account names nothing here."""
    errors, out = [], dict(entry)
    held = any(out[m] is not None for m in rules.MACROS)
    out["macros_estimated"] = (True if held else None) if spotter else (False if held else None)
    marks = {}
    for field in ("estimated", "macros_estimated") if spotter else ():
        if _blank(item.get(field)):
            continue
        mark = item[field]
        text = mark.strip().casefold() if isinstance(mark, str) else mark
        if text in (True, "true", False, "false"):
            marks[field] = text in (True, "true")
        else:
            errors.append(rules.error("invalid_field", f"{where}: {field} '{rules.quote(mark)}' is not true or false.",
                                      f"Send {field} as true or false, or leave it out."))
    if held:
        out["macros_estimated"] = marks.get("macros_estimated", out["macros_estimated"])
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
        out["source"] = source
        out["estimated"] = source == "claude_estimate" or (source == "saved_food" and marks.get("estimated", False))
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
           "match": (exercise.id, cardio.near_minutes(values["minutes"]), None if km is None else round(km, 2))}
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
        """The held entry with this id, taken (a row's own, by its source), so no other row matches it."""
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


def _held(s, user_id: int, kind: str, dates: set, keys: set, today: date) -> _Held:
    model, out = import_store.destinations()[kind], _Held(kind)
    if not dates:
        return out
    if kind == "measurement":
        return _held_events(s, user_id, out, dates, keys, today)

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
                statement = statement.options(selectinload(model.sets))
            found.update((row.id, row) for row in s.scalars(statement.order_by(model.id)))
        for row in (found[k] for k in sorted(found)):
            if row.id in out.ids:
                continue
            live, key = row.deleted_at is None, row.dedupe_key if row.logged_by == IMPORTED else None
            notes = (row.notes,)
            if kind == "bodyweight":
                out.add(row.date, None, round(row.kg, 2), row.id, live, key=key, notes=notes)
            elif kind == "lift_session":
                match = _set_match([getattr(x, name) for name in common.SET_FIELDS] for x in row.sets)
                out.add(row.date, None, match, row.id, live, key=key, notes=notes)
            elif kind == "food_entry":
                out.add(row.date, None, (row.meal, row.description.casefold(), int(row.kcal)), row.id, live, key=key,
                        notes=notes)
            else:
                km = None if row.distance_km is None else round(row.distance_km, 2)
                out.add(row.date, row.exercise_id, (row.exercise_id, cardio.near_minutes(row.minutes), km), row.id, live, key=key,
                        notes=notes)
    return out


def _held_events(s, user_id: int, out: _Held, dates: set, keys: set, today: date) -> _Held:
    """_held for measurements. A live day is held as its value (measure_store.days), under the id
    of the event that decided it: a row matches when it gives that value. Each imported event of the call's dates
    and keys is held by its key, and a deleted one by its value too, so a row the person deleted never comes back.
    A day holds its events' notes, joined as an export read back brings them (Day.notes), and each by itself."""
    e = measure_store.Event
    end = None if max(dates) >= today else max(dates)  # today's value holds any event dated after it
    for day in measure_store.days(s, user_id, start=min(dates), end=end, today=today):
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


def _row_keys(r: dict) -> tuple:
    """Every key this row's entry may be stored under: its own, and the one with the note the row had before its details
    were read out of it (notes_before), so an entry brought in then is this row's, whatever was done with it since."""
    before = r.get(NOTES_BEFORE)
    return (_row_key(r),) if before is None else (_row_key(r), _row_key({**r, "notes": before}))


def _imported_since(s, user_id: int, since: datetime) -> list[datetime]:
    """When each imported row of this person created since then was made, oldest first, over the five
    entry tables, deleted ones included."""
    times = []
    for query in imported_queries(user_id, since):
        times += s.scalars(query)
    return sorted(times)


def imported_queries(user_id: int, since: datetime) -> list:
    """The selects _imported_since reads, created_at of this person's imported rows since then, one a table (P6: a
    part's write counts them and reads the one time it waits for, never the list, import_parts._wait_at)."""
    return [select(model.created_at.label("at")).where(model.user_id == user_id, model.logged_by == IMPORTED,
                                                       model.created_at >= since)
            for model in import_store.destinations().values()]


# ---------------------------------------------------------------- the import

def import_entries(user_id: int, data: dict | None, by: str) -> dict:
    """Bring rows over from another app: a preview with its token, a write bound to one, or with none a fresh preview
    and missing_field. Returns {kind: "import", dry_run, rows, from, to, units, counts, row_outcomes, ranges,
    day_taken, failed, unknown_names, more_failed, more_day_taken, changed, more_changed, imported_last_24h,
    import_limit, within_import_limit, summary, links, token, expires_at, batch[, note][, weight_review]} or
    {error, message, fix[, ...]}. See the module notes. own: the names to keep as the person's own, made first
    (_keep_own); a name the rows miss is then offered to keep (rules.OFFER), only on the person's say."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    if "own" not in data:
        with rules.offering(_words().OWN_IMPORT_FIELD):
            return _called(user_id, data, by)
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
            out = _called(user_id, {k: v for k, v in data.items() if k != "token"} | {"dry_run": True}, by)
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
            out = _called(user_id, data, by, own=wanted, made=_made_record(kept["made"]))
        if kept["said"] and isinstance(out.get("summary"), str):
            out = {**out, "summary": " ".join([*kept["said"], out["summary"]])}
        return out
    # A write sent with no token answers an error that carries the preview it made: that one is kept, names and all.
    return exercises_own.all_or_none(user_id, work, refused=lambda out: "error" in out and "token" not in out)


def _words():
    from app import agent_text  # here: it imports the services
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


def _called(user_id: int, data: dict, by: str, own=None, made: dict | None = None) -> dict:
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if not weight._allowed(s, user, by):
            return weight._refused()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        refused = _refused_whole(user, data)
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
        if dry:
            return out
        return {**rules.error(*_words().IMPORT_TOKEN_ASKED, field="token"), **out}


def _preview(s, user, rows: list, units: dict, namespace: str | None, by: str, *, own=None,
             made: dict | None = None) -> dict:
    """A preview: the rows decided as a write would decide them, nothing written, a staged batch and a token
    bound to the evidence they were decided on. own: the names the call kept as the person's own, bound to the token
    (_offered); made: what the call made of them, the batch's record, taken back if it is cancelled or ends."""
    bound = {"namespace": namespace}
    out = _run(s, user, rows, True, units, bound=bound)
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
    return _publish(s, user, json.loads(item.payload), item.evidence, batch, by)


def _end(s, user, batch) -> None:
    """A chat preview's batch ended unpublished (expired): what its preview made taken back first, as a page
    preview's is (import_file._undoes)."""
    from app.services import import_file
    import_file._undoes(s, user.id, batch)
    _settle(s, batch, "expired")


def _publish(s, user, payload: dict, evidence: str, batch, by: str) -> dict:
    """The rows of a preview, written as they were decided, with their batch and items, or nothing at all:
    proposal_expired when anything they were decided on has changed. The proposal is spent by then; the lock, the
    account, its rights and the write limit are checked by the caller, and the batch's row is held (_by_proposal)."""
    words = _words()
    sent = json.loads(payload["sent"])
    bound = {"namespace": sent.get("source"), "batch": batch, "by": by}
    out = _run(s, user, sent["rows"], False, sent["units"], approved=evidence, bound=bound)
    if "defer" in out:  # P6: accepted whole and written in parts after this call
        return _accepted(s, user, sent, batch, out["defer"])
    if "error" in out:  # something it rested on changed (_run)
        _end(s, user, batch)  # the proposal is spent: a new preview starts afresh
        return rules.error(*words.IMPORT_TOKEN_EXPIRED)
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
    """A preview set aside: its token spent and its batch cancelled, nothing written.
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
        if not is_key(token):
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
    held), excluded (none here: the import page's own count, which _ledger keeps) and invalid (refused)."""
    outcomes = {"written": 0, "already_there": 0, "changed": 0, "day_taken": 0}
    for r in decided:
        outcomes[r["outcome"]] += 1
    return {"ready": outcomes["written"], "duplicate": outcomes["already_there"], "changed": outcomes["changed"],
            "ambiguous": outcomes["day_taken"], "excluded": 0, "invalid": len(failed)}


def _batch_out(batch) -> dict:
    return {"id": batch.id, "status": batch.status, "counts": {name: getattr(batch, name) for name in import_store.COUNTS}}


def _ledger(s, user, decided: list[dict], failed: list[dict], batch, now: datetime, removed=(), filled=()) -> None:
    """The published batch, and one item for each entry written: its kind, id and revision as committed, the row's
    source, occurrence and content key; and one updated item for each entry a held day's "file" choice deleted
    (removed), with its revision before; and filled, the items of the entries filled. The batch's excluded count is the page's, kept. In the write's own
    transaction. Written CHUNK items to a statement, in this order. P6: each
    written item keeps its row's place (position, the row's n as sent, and ordinal, a food entry's place in its row
    from 1, else 0) and its plan group (grp, groups); an updated item its group. A written item also keeps the moment the
    file gave its row, None for a date alone, and the zone its date was read in (_as_imported)."""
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
                                ordinal=r["unmatched_ordinals"][part] if food else 0, grp=numbered.get(day_key(r)),
                                moment=r["instant"], zone=user.time_zone, said=said_digest([_told_by(r)])))
    for kind, entry_id, prior, revision, key in removed:
        written.append(updated_item(user.id, batch.id, kind, entry_id, prior, revision, numbered.get(key)))
    _insert(s, import_store.items, [*written, *filled], serial=True)
    for name, value in _six(decided, failed).items():
        if name != "excluded":  # rows a file's page left out before they were sent: none on any other path
            setattr(batch, name, value)
    batch.status, batch.published_at = "published", now
    s.flush()


def updated_item(user_id: int, batch_id: int, kind: str, entry_id: int, prior: int, revision: int, grp, *,
                 filled: bool = False, said: str | None = None) -> dict:
    """The item of an entry a held day's "file" choice deleted in its day's place, or one the batch filled (fill): its
    revision before and after. said: what the filled one was offered (said_digest)."""
    content = import_store.filled(kind, entry_id) if filled else \
        hashlib.sha256(json.dumps(["replaced", kind, entry_id]).encode("utf-8")).hexdigest()
    return dict(user_id=user_id, batch_id=batch_id, namespace=None, source_id=None, part=0, occurrence=1,
                content=content, outcome="updated", kind=kind, entry_id=entry_id, revision=revision,
                prior_revision=prior, position=None, ordinal=None, grp=grp, said=said)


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


def _refused_whole(user, data: dict) -> dict | None:
    if user.time_zone is None:
        return rules.error("time_zone_not_set",
                           "The person's time zone is not set, so today has no date to check against.",
                           "Set it with update_settings first: use the person's time zone if you know it, otherwise "
                           "ask once which city they are in. Then send the import again.")
    unknown = [k for k in data if k not in BOUND_FIELDS]
    if unknown:
        return rules.error("invalid_field", f"'{rules.quote(unknown[0])}' is not a field of an import.",
                           f"Use: {', '.join(BOUND_FIELDS)}.")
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
    # from the rows as sent, before any row is checked; a call's sets may hold a distance (fix job F)
    err = _missing_units(rows, units, set_distance=True)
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


def _check_rows(s, user, rows: list, units: dict, today: date, bound: dict) -> tuple[list[dict], list[dict], dict]:
    """(checked rows, failed rows, unknown names) for every row as sent. Every kind's date may go back to EARLIEST, and
    a row may carry its source; the second row of a call with one source id fails."""
    ids_seen: dict[tuple, int] = {}
    lift_names = {e.name: e for e in exercises(s, "lift", user.id)}
    activities: dict[str, tuple] = {}
    # A unit the call left out is needed by no row it holds (_missing_units), so its factor is never applied
    # to a number: 1, the stored unit, for a malformed row that its own checks refuse.
    factors = {f: _table(f)[units[f]] if f in units else 1.0 for f in UNITS}
    checked, failed, missed_names = [], [], {}
    page = bool(bound.get("page"))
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
        fields = (*ROW_FIELDS[kind], "source")
        if page:
            fields = (*fields, "units")  # the import page: the row's own units, converted here (row_units)
            if kind in ACTIVITIES:
                fields = (*fields, NOTES_BEFORE)
        source, source_err = _row_source(raw.get("source"), bound["namespace"])
        if source is not None:
            first = ids_seen.setdefault((source["namespace"], source["id"]), n)
            if first != n:
                source_err = rules.error("invalid_field", _words().IMPORT_SOURCE_TWICE[0].format(row=first),
                                         _words().IMPORT_SOURCE_TWICE[1])
        # What only a Spotter export may carry (a cardio entry's own estimate, a food entry's provenance) is read only
        # from a row whose own source is Spotter's: its namespace, or the call's when it names none
        spotter = (source["namespace"] if source is not None else bound["namespace"]) == SPOTTER_SOURCE
        # A Spotter export's cardio may carry its own estimate (_kept_estimate), on the page and in a chat alike
        estimate = spotter and kind == "cardio_entry"
        if estimate:
            fields = (*fields, *KEPT_ESTIMATE)
        # what is said of the whole of it, beside its own fields
        listed = SAID_LISTED.get(kind, ())
        mine = frozenset(("kind", "date", *fields, *listed[:1]))  # START is no detail: it is read by itself (_start)
        said, errors = _told(kind, raw, mine, f"a {kind} row", ("date", *fields, *listed))
        on, err = _date(raw.get("date"), user, today, DATE_NOUNS[kind])
        errors += [err] if err else []
        errors += [source_err] if source_err else []
        missed, mine, own = [], factors, {}
        if page and raw.get("units") is not None:
            own, err = row_units(raw.get("units"), kind)
            errors += [err] if err else []
            mine = {**factors, **{f: _table(f)[u] for f, u in own.items() if f != SPEED_UNIT}}
        raw, stones_errors = _from_stones(raw, own.get("weight_unit") or units.get("weight_unit"), page)
        errors += stones_errors  # a session with a stones weight that does not read stays refused whole
        if kind == "lift_session":
            row, errs, missed = _check_lift(raw, today, lift_names, mine["weight_unit"], mine["distance_unit"], page)
            missed = [(name, "lift") for name in missed]
        elif kind == "bodyweight" and stones_errors:
            row, errs = None, []  # its weight is refused already (read_stones)
        elif kind == "bodyweight":
            row, errs = _check_bodyweight(raw, mine["weight_unit"])
        elif kind == "measurement":
            row, errs = _check_measurement(raw, mine["length_unit"])
        elif kind == "food_entry":
            row, errs = _check_food(s, user.id, raw, spotter)
        else:
            speed = _table("distance_unit")[own[SPEED_UNIT]] if SPEED_UNIT in own else mine["distance_unit"]
            row, errs, missed = _check_cardio(s, raw, mine["distance_unit"], activities, user.id, estimate, speed)
            missed = [(name, "cardio") for name in missed]
        errors += errs
        if kind in ACTIVITIES:
            said, errs = common.details_sent(kind, said, raw) if said else ({}, [])
            start, err = _start(raw.get(START), user, on) if on is not None else (None, None)
            errors += errs + ([err] if err else [])
            before, err = common.entry_notes({"notes": raw.get(NOTES_BEFORE)})
            errors += [err] if err else []
            if row is not None:
                row.update(**({"details": said} if said else {}), **({START: start} if start else {}),
                           **({NOTES_BEFORE: before} if raw.get(NOTES_BEFORE) is not None else {}))
        if kind in ("bodyweight", "measurement"):  # the others' own checks read theirs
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
        if left is not None:  # food and sessions: the entries or sets refused are listed as the row's failure,
            # the rest go on
            part = {"part": left["part"]} if "part" in left else {}
            failed.append({**_failure(n, kind, on, raw.get("date"), left["errors"],
                                      _sets_out_said(left["part"][0]) if part else ""),
                           "on": on, "entries": left["entries"], **part})
            row.update(part)
        row["instant"] = _instant(raw["date"])
        if kind == "bodyweight":
            row["at"] = row["instant"]
        row["moment"] = _utc_moment(raw["date"])
        if source is not None:
            row["origin"] = source
        checked.append({**row, "n": n, "kind": kind, "date": on})
    for r in checked:
        r["keys"] = _row_keys(r)
        r["key"] = r["keys"][0]
    _as_stored(s, user, checked)  # before a day is added up: rows held on two days are never one day's
    if past := _past_a_day(checked):
        checked, _ = _refuse(past, checked, [], failed, bound)
    return checked, failed, missed_names


def _refuse(refused: list[tuple], checked: list[dict], to_write: list[dict], failed: list[dict], bound: dict) -> tuple:
    """(checked rows, rows to write) without the refused ones ((row, refusal) each), which are listed with the failed
    rows, and with no entry of their day given way."""
    failed += [{**_failure(r["n"], r["kind"], r["date"], None, [err]), "on": r["date"], "entries": 1}
               for r, err in refused]
    failed.sort(key=lambda f: f["row"])
    out, days = {r["n"] for r, _ in refused}, {day_key(r) for r, _ in refused}
    if bound.get("replaced"):
        bound["replaced"] = [x for x in bound["replaced"] if (x[0], date.fromisoformat(x[1]), x[2]) not in days]
    return [r for r in checked if r["n"] not in out], [r for r in to_write if r["n"] not in out]


def _by_source(s, user, checked: list[dict]) -> None:
    """Each row with a source id this account imported before is decided by it. The same content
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
        same = [item for item in standing if item.content in _contents(r)]
        if same:
            # The entries this id wrote: the row holds them, and no other row of the call can take them.
            r["outcome"], r["holds"] = "already_there", {item.entry_id for item in same}
        elif standing:  # "was" is the row's own kind's first entry when the source wrote one (as before P6), else the
            # first it wrote in another kind. undone_ids are ids among the row's own kind's held entries (_decide): an id
            # alone is one kind's, so an entry the source wrote in another kind is never one of them
            own = [item for item in standing if item.kind == r["kind"]]
            r["outcome"], r["was"] = "changed", (own or standing)[0].entry_id
            r["was_kind"] = (own or standing)[0].kind  # an entry id is one kind's: "was" is read with its kind
        else:  # corrected after its undo: decided afresh, and the entries the undo deleted never match it
            r["undone_ids"] = {item.entry_id for item in earlier if item.kind == r["kind"]}


def _sourced(s, user_id: int, sources: set) -> tuple[dict, set]:
    """The one reading of source identity (P6): ({(namespace, source id): [item, ...]} of every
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
    """Each held entry that is deleted and that an undone batch wrote (an undo took it back) is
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
                import_store.took_back(Item), Item.entry_id.in_(some))))
        h.drop_many(taken)


def _taken_back(s, user_id: int, undone: list) -> set:
    """The ids of the items among these (each of an undone batch) whose entry the undo took back, and is deleted now. An
    item whose entry the undo kept is not among them, whether the person deleted it since or not. Of an undo from before
    its items said so, one whose entry is deleted now."""
    out = set()
    models = import_store.destinations()
    by_kind: dict[str, list] = {}
    for item in undone:
        if item.undo not in (None, "reverted"):
            continue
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
            import_store.took_back(Item), Item.entry_id.in_(some))))
    for row in rows:
        if row.id not in taken:
            by_key.setdefault(row.dedupe_key, set()).add((kind, row.id))
    return by_key


def _content(r: dict) -> str:
    """SHA-256 of all a row stores, as checked: what a source id is compared by (an item's content). Unlike the
    duplicate key it rounds nothing and leaves nothing out: a weigh-in's time and unrounded weight, a measurement's
    number as sent, a session's notes and sets, each food entry whole, a cardio entry's every number and its notes. A
    weigh-in's, a measurement's or a food's note is in it only with text: with none, the content is what it was before
    these kinds had one (migration 0035). What is said beside the numbers, the start among it, is in none: with it, an
    import from before it was read would be another."""
    kind = r["kind"]
    if kind == "bodyweight":
        held = [r["kg"], r.get("at"), *_noted(r).values()]
    elif kind == "measurement":
        sent = r.get("source")
        held = [r["measurement_kind"], r["value"], r["unit"], rules.to_float(sent[0]) if sent else None,
                *_noted(r).values()]
    elif kind == "lift_session":
        held = [r["notes"], [x[:len(common.SET_FIELDS)] for x in r["keyed"]]]
    elif kind == "food_entry":
        held = r["entries"]
    else:
        held = [r["exercise"].id, r["values"], r["given"], r["notes"]] + ([r["kept"]] if r.get("kept") else [])
    text = json.dumps([kind, r["date"], held], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _contents(r: dict) -> set:
    """The content of a row, and its content with the note it had before (_row_keys)."""
    before = r.get(NOTES_BEFORE)
    return {r["content"]} if before is None else {r["content"], _content({**r, "notes": before})}


def _occurrences(checked: list[dict]) -> None:
    """Each row's place among the rows of its call with the same kind, date and content, from 1, in the order sent."""
    seen: dict[tuple, int] = {}
    for r in sorted(checked, key=lambda r: r["n"]):
        same = (r["kind"], r["date"], repr(r["match"]))
        seen[same] = seen.get(same, 0) + 1
        r["occurrence"] = seen[same]


def _as_stored(s, user, checked: list[dict]) -> None:
    """A row given as an exact moment (moment) takes the date its own entry was stored under, so
    the same moment is the same entry after the person changed their time zone. The key, the content a source id is
    compared by and the day a row falls on all hold the date, and the date of a moment is the time zone's: so the date
    is settled here, once, before any of them is read, for every kind. A row's own entry is an imported one stored
    under the row's key with the row's moment, or, of one whose file gave a date alone, with the date the moment has in
    the zone it was imported in (_as_imported): never by what the person may have changed of the entry since. Each entry
    is one row's (a food row's foods, one each), and an entry an undo took back is nobody's. Every other row stays on
    its date in the person's zone now."""
    for kind in ORDER:
        rows = [r for r in checked if r["kind"] == kind and r.get("moment") is not None]
        if not rows or not _from_another_zone(s, user, kind):
            continue  # nothing imported in another zone: every date stands as it was read
        model = import_store.destinations()[kind]
        keys = {}  # a row's n to {date: the keys it may be stored under with that date}
        for r in rows:
            day = r["moment"].date()
            near = [day + timedelta(days=k) for k in (-1, 0, 1) if date.min < day < date.max]
            keys[r["n"]] = {on: _row_keys({**r, "date": on}) for on in near}
        found: dict[str, list] = {}
        for some in chunks({key for mine in keys.values() for some in mine.values() for key in some}):
            for entry_id, key, zone, moment in s.execute(
                    _as_imported(user.id, kind).where(model.dedupe_key.in_(some)).order_by(model.id)):
                found.setdefault(key, []).append((entry_id, zone, moment))
        standing = key_entries(s, user.id, kind, set(found))
        for key, entries in found.items():
            found[key] = [e for e in entries if (kind, e[0]) in standing.get(key, ())]
        # each row's date now first, for all of them, so no row takes the entry of another that stands where it reads
        for stay in (True, False):
            for r in rows:
                most = len(r["entries"]) if kind == "food_entry" else 1
                for on, key in ((on, key) for on, some in keys[r["n"]].items() for key in some):
                    if r.get("settled") or (on == r["date"]) != stay:
                        continue
                    mine = [e for e in found.get(key, ()) if _its_moment(r["moment"], on, e[1], e[2])][:most]
                    if mine:
                        found[key] = [e for e in found[key] if e not in mine]
                        r["date"], r["keys"], r["settled"] = on, keys[r["n"]][on], True
                        r["key"] = r["keys"][0]


def _from_another_zone(s, user, kind: str) -> bool:
    """Whether the person has an imported entry of this kind that was read, or stands, in another zone than theirs."""
    Item, model = import_store.Item, import_store.destinations()[kind]
    return any(s.scalar(query.limit(1)) is not None for query in (
        select(Item.id).where(Item.user_id == user.id, Item.kind == kind, Item.outcome == "written",
                              Item.zone != user.time_zone),
        select(model.id).where(model.user_id == user.id, model.logged_by == IMPORTED, model.zone != user.time_zone)))


def _as_imported(user_id: int, kind: str):
    """The select of each imported entry of a kind: its id, its key, and the zone and the moment it was imported with,
    kept on its item. An item from before 0037 holds neither: then the entry's own, as they stand, but for the time of a
    session or a cardio entry, which no import wrote then: it was given since."""
    Item, model = import_store.Item, import_store.destinations()[kind]
    kept = Item.zone.is_not(None)
    return select(model.id, model.dedupe_key, case((kept, Item.zone), else_=model.zone),
                  case((kept, Item.moment), else_=None if kind in ACTIVITIES else model.occurred_at)).outerjoin(Item, and_(
                      Item.user_id == model.user_id, Item.kind == kind, Item.entry_id == model.id,
                      Item.outcome == "written")).where(model.user_id == user_id, model.logged_by == IMPORTED)


def _its_moment(moment: datetime, on: date, zone: str | None, held: datetime | None) -> bool:
    """Whether an entry stored under the date on is this moment's: by the moment it was imported with, to the second,
    else by the zone. One with neither says nothing, and is not."""
    if held is not None:
        return abs(held - moment) < timedelta(seconds=1)
    return zone is not None and moment.astimezone(users.zone_for(zone)).date() == on


def _decide(s, user, checked: list[dict], bound: dict) -> tuple[list[dict], list[dict]]:
    """(rows to write, day_taken rows). Each checked row gets "outcome", and a food row its "matched" and "unmatched"
    entries. A row's source id decides it first (_by_source), then _decide_rows the rest, then the person's choices for
    held days (_choose). Each row's key and date are settled already (_check_rows)."""
    for r in checked:
        r["content"] = _content(r)
    _occurrences(checked)
    _by_source(s, user, checked)
    today = users.today_for(user)
    held = {kind: _held(s, user.id, kind, {r["date"] for r in checked if r["kind"] == kind},
                        {key for r in checked if r["kind"] == kind for key in r["keys"]}, today) for kind in ORDER}
    pre_live = {kind: dict(h.live_days) for kind, h in held.items()}  # before the call
    in_order = sorted(checked, key=lambda r: (ORDER.index(r["kind"]), r["date"], r.get("at") is None,
                                              r.get("at") or NO_TIME, adds(r), r["n"]))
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
    to_write, day_taken = _decide_rows(in_order, held, pre_live)
    if bound.get("choices"):
        to_write, day_taken = _choose(s, user, bound, day_taken, in_order)
    _together(to_write)
    return to_write, day_taken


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
    day's total, as one always was; several are each an amount added to the day."""
    for rows in _day_sums(to_write).values():
        if len(rows) > 1:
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


def _decide_rows(in_order: list[dict], held: dict, pre_live: dict) -> tuple[list[dict], list[dict]]:
    """(rows to write, day_taken rows) of the rows their source did not decide.
    Weigh-ins, sessions, food and cardio: every row of the call takes the imported rows that hold its own key first,
    each holder once, and only then does the value match run for what is left. A holder is the import of a row of the
    same kind, date and content (the key covers them all), so a key match takes no other row's entry. A value match
    first could take, on its own date, a row the person moved there from another day, and leave that day's row with
    nothing to match: it was written again. Each held entry is one row's, so two identical readings of one call are two
    rows. A measurement keeps the day's one value, but steps and water add up over a day: their rows are judged together
    (_decide_sums). met: the held entries a row matched, whose notes are compared with its own (_notes_left)."""
    undecided = [r for r in in_order if not r.get("outcome")]
    for r in undecided:
        r["met"] = []
    for nth in (0, 1):  # by the key it has now, every row of the call, and only then by the one it had (_row_keys)
        for r in undecided:
            most = 0 if r["kind"] == "measurement" else len(r["entries"]) if r["kind"] == "food_entry" else 1
            for key in r["keys"][nth:nth + 1]:
                while len(r["met"]) < most and (there := held[r["kind"]].find_key(key, consume=True, origin=_origin(r))):
                    r["met"].append(there)
    for r in undecided:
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
    return to_write, day_taken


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
    of one kind (part) by the day each counts on (measure.counted), oldest first."""
    if kind == "measurement":
        return measure.counted(s, user_id, part, on)
    model = import_store.destinations()[kind]
    query = select(model).where(model.user_id == user_id, model.date == on, model.deleted_at.is_(None))
    if kind == "cardio_entry" and part is not None:
        query = query.where(model.exercise_id == part)
    return list(s.scalars(query.order_by(model.id)))


def _choose(s, user, bound: dict, day_taken: list[dict], in_order: list[dict]) -> tuple[list[dict], list[dict]]:
    """(rows to write, day_taken rows) once the bound choices are applied to the held days, each a day Spotter holds
    otherwise than the file (see the module notes). With "both" its left out rows are written beside the person's. With
    "file" the day is the file's rows: each of them is written, however it was decided, and every live entry of the
    day's kind (a cardio day's activity, a measurement day's kind) is named in bound["replaced"] with its revision, as
    [kind, date, part, [[id, revision], ...]]. Of a kind with one value a day the first of the file's rows is written
    and each later one is left out for it (by_row), as on a day Spotter did not hold. A row left out for another row of
    the call has no choice to make."""
    held = dict.fromkeys(day_key(r) for r in day_taken if not by_row(r))
    picks = {key: chosen(bound["choices"], *key) for key in held}
    first: dict[tuple, dict] = {}
    for r in in_order:
        key = day_key(r)
        pick = picks.get(key)
        if pick == "file":
            one = r if r["kind"] != "measurement" or adding(r) else first.setdefault(key, r)
            if one is not r:
                r["outcome"], r["taker"] = "day_taken", one.setdefault("held", {"id": None, "by_row": one["n"]})
                continue
            _whole(r)
        elif pick != "both" or r["outcome"] != "day_taken":
            continue
        r["outcome"], r["chosen"] = "written", pick
    replaced = {key: [[row.id, row.revision] for row in live_on(s, user.id, *key)]
                for key, pick in picks.items() if pick == "file"}
    bound["replaced"] = [[kind, on.isoformat(), part, ids] for (kind, on, part), ids
                         in sorted(replaced.items(), key=lambda item: (item[0][0], item[0][1], str(item[0][2] or "")))
                         if ids]
    return [r for r in in_order if r["outcome"] == "written"], [r for r in in_order if r["outcome"] == "day_taken"]


# ---------------------------------------------------------------- filling what nobody has said (figures-phase-2.md, 2g)

def _fills(s, user, decided: list[dict], bound: dict) -> list[dict]:
    """What this call's rows give the live entries they match, one for each entry, in the rows' order: {kind, id, revision,
    date, part, start: when it began, details: of the whole, sets: [[the set's place in its session, its details], ...]},
    each only with something in it. By the one rule of the module notes. An entry a "file" choice replaces gets none."""
    asked = [(r, {r["was"]} if r["outcome"] == "changed" else r.get("holds") or {h["id"] for h in r["met"]})
             for r in sorted(decided, key=lambda r: r["n"])
             if r["kind"] in ACTIVITIES and _says(r) and (
                 r["outcome"] == "already_there" or (r["outcome"] == "changed" and r["was_kind"] == r["kind"]))]
    if not asked:
        return []
    gone = {(kind, entry_id) for kind, _, _, ids in bound.get("replaced", ()) for entry_id, _ in ids}
    out: dict[tuple, dict] = {}
    for at in range(0, len(asked), IN_LIST):  # so many entries held at a time, however long the file is
        some = asked[at:at + IN_LIST]
        rows = {kind: _entries(s, user.id, kind, {x for r, ids in some if r["kind"] == kind for x in ids})
                for kind in ACTIVITIES}
        brings: dict[tuple, list] = {}  # an entry: the rows it is offered, in the file's order
        for r, ids in some:
            held = rows[r["kind"]]
            row = next((held[x] for x in sorted(ids) if x in held and (r["kind"], x) not in gone), None)
            if row is not None:
                brings.setdefault((r["kind"], row.id), []).append(r)
        items = _items_of(s, user.id, set(brings))
        new = {}  # those offered something they were not offered before: what of that is not there, the person took out
        for (kind, entry_id), its in brings.items():
            told = said_digest([_told_by(r) for r in its])
            if not any(item.said == told and not (item.prior_revision and item.undo == "reverted")
                       for item in items.get((kind, entry_id), ())):
                new[(kind, entry_id)] = rows[kind][entry_id], its, told
        states = _states(s, user.id, {key: row for key, (row, _, _) in new.items()})
        for (kind, entry_id), (row, its, told) in new.items():
            stood, by_import = states[(kind, entry_id)], import_store.own_steps(items.get((kind, entry_id), ()))
            lacks = [lack for r in its if any((lack := _lacking(user, r, row, stood, by_import)).values())]
            if not lacks:
                continue
            whole, sets = _taken_out(stood, by_import)
            had = out.setdefault((kind, row.id), {
                "kind": kind, "id": row.id, "revision": row.revision, "date": row.date.isoformat(),
                "part": getattr(row, "exercise_id", None), "start": None, "details": {}, "sets": {}, "said": told})
            for lack in lacks:  # of two rows of one entry, what the first says stands
                had["start"] = had["start"] or (None if START in whole else lack["start"])
                had["details"] = {**_but(lack["details"], whole), **had["details"]}
                for place, said in lack["sets"].items():
                    had["sets"][place] = {**_but(said, sets[place]), **had["sets"].get(place, {})}
    found = []
    for had in out.values():
        sets = [[place, said] for place, said in sorted(had["sets"].items()) if said]
        if had["start"] or had["details"] or sets:
            found.append({**{name: had[name] for name in ("kind", "id", "revision", "date", "part", "said")},
                          **({START: had["start"]} if had["start"] else {}),
                          **({"details": had["details"]} if had["details"] else {}), **({"sets": sets} if sets else {})})
    return found


def _items_of(s, user_id: int, entries: set) -> dict:
    """{(kind, id): the items that wrote or changed it} of these entries, of every import of the person's."""
    Item, out = import_store.Item, {}
    for kind in {kind for kind, _ in entries}:
        for some in chunks({entry_id for k, entry_id in entries if k == kind}):
            for item in s.scalars(select(Item).where(Item.user_id == user_id, Item.kind == kind, Item.entry_id.in_(some))):
                out.setdefault((kind, item.entry_id), []).append(item)
    return out


def _told_by(r: dict) -> list:
    """What a row, or a frozen unit's values, says beside its numbers: that it has a start, the details of the whole and
    those of each set."""
    return [bool(r.get(START)), r.get("details") or {}, [common.set_said(x) for x in r.get("keyed", r.get("sets", ()))]]


def said_digest(told: list) -> str | None:
    """What an entry was offered (_told_by of each of its rows), as its item keeps it: a digest, never the words. None with
    nothing said."""
    if not any(start or whole or any(sets) for start, whole, sets in told):
        return None
    return hashlib.sha256(json.dumps(told, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _but(said: dict, names) -> dict:
    return {name: value for name, value in said.items() if name not in names}


def _says(r: dict) -> bool:
    """Whether a session or a cardio row says anything beside its numbers and its note."""
    return bool(r.get("details") or r.get(START) or any(map(common.set_said, r.get("keyed", ()))))


def _entries(s, user_id: int, kind: str, ids) -> dict:
    """{id: entry} of the person's live sessions or cardio entries with these ids, a session with its sets."""
    model, out = import_store.destinations()[kind], {}
    for some in chunks(ids):
        query = select(model).where(model.user_id == user_id, model.id.in_(some), model.deleted_at.is_(None))
        if kind == "lift_session":
            query = query.options(selectinload(model.sets))
        out.update((row.id, row) for row in s.scalars(query.order_by(model.id)))
    return out


def _states(s, user_id: int, rows: dict) -> dict:
    """{(kind, id): [what it held before each change it still keeps a version of, in their order, and what it holds now]} of
    these entries ({(kind, id): entry})."""
    kept, out = fitness_store.Revision, {key: [] for key in rows}
    for kind in ACTIVITIES:
        for some in chunks({row.id for (k, _), row in rows.items() if k == kind and row.revision > 1}):
            for entry_id, before in s.execute(select(kept.entry_id, kept.before).where(
                    kept.user_id == user_id, kept.kind == kind, kept.entry_id.in_(some)).order_by(kept.id)):
                out[(kind, entry_id)].append(json.loads(before))
    for key, row in rows.items():
        out[key].append(common.version_of(row))
    return out


def _lacking(user, r: dict, row, stood: list, by_import: set) -> dict:
    """What a row says that the entry it matches does not hold, whoever gave or took it out: {start, details, sets}. A
    start of another day than the entry's now, and a detail its own numbers do not let it have (a time moving over its
    minutes), are not the entry's. A set gets what every set of the row it could be says alike (_could_be). stood: the
    entry's _states. by_import: the revisions an import moved it on from (import_store.own_steps)."""
    kind, held = r["kind"], details.load(row.details)
    beside = {x.at_most: getattr(row, x.at_most) for x in shapes.details_of(kind) if x.at_most}
    start = r.get(START) if row.occurred_at is None and _on_day(r.get(START), row.date, (user.time_zone, row.zone)) else None
    said = {name: value for name, value in r.get("details", {}).items()
            if name not in held and details.check(kind, {name: value}, beside)[1] is None}
    sets = {}
    if any(map(common.set_said, r.get("keyed", ()))):
        kept = lifts.set_rows(row)
        for place, (x, could) in enumerate(zip(kept, _could_be(r["keyed"], stood, by_import))):
            first, *others = [common.set_said(r["keyed"][k]) for k in could] or [{}]
            more = {name: value for name, value in first.items() if name not in common.set_said(x)
                    and all(other.get(name) == value for other in others)}
            if more:
                sets[place] = more
    return {"start": start, "details": said, "sets": sets}


def _unsaid(sets) -> list[tuple]:
    """Sets as details.carried takes a list that names no detail and no set by its number."""
    return [(x[0], None, *x[2:len(common.SET_FIELDS)]) for x in sets]


def _could_be(sent: list, stood: list, by_import: set) -> list[list[int]]:
    """For each set of an entry, the places in a row of the file (sent) of the sets it could be: read from the row to the
    oldest the entry is known to have stood, and on through each change since (_whose). Then, of an entry the person has
    changed, by what it says now."""
    lists = [common.version_sets(x["sets"]) for x in stood]
    could = _whose(sent, lists[0], set(range(stood[0]["revision"])) <= by_import)
    for was, now in zip(lists, lists[1:]):
        could = [sorted({n for k in before for n in could[k]}) for before in _whose(was, now, True)]
    if set(range(1, stood[-1]["revision"])) <= by_import:
        return could
    return [_by_words(sent, some, x) for some, x in zip(could, lists[-1])]


def _fits(old, new) -> bool:
    """Whether a set as it is now says no other thing than an old one did."""
    said = common.set_said(new)
    return all(said.get(name, value) == value for name, value in common.set_said(old).items())


def _of_another(old: list, k: int, could, new) -> bool:
    """Whether a set says a thing that was not said of the old one in its place (k), and was of another it could be."""
    its = common.set_said(old[k])
    return any((name, value) in common.set_said(old[m]).items() for name, value in common.set_said(new).items()
               if its.get(name) != value for m in could if m != k)


def _by_words(old: list, could, new) -> list[int]:
    """Those of these old sets a set could be, by what it says. None where it says what is said of none of them but
    otherwise: the person changed it, and which one it was is not known by it."""
    for name, value in common.set_said(new).items():
        its = [common.set_said(old[k])[name] for k in could if name in common.set_said(old[k])]
        if its and value not in its:
            return []
    return [k for k in sorted(could) if _fits(old[k], new)]


def _whose(old: list, new: list, sure: bool) -> list[list[int]]:
    """For each set of a list as it is now (new), the places in an earlier list of it (old) of the sets it could be: none
    where it is no old one. details.carried pairs them by their numbers, read from the first set on and from the last: a
    set the two readings do not agree on could be either. Then what the numbers do not say:
    1. A set that says another thing than an old one is not that set, unless no set went and the two lists are sure to be
       of the same sets (sure): then only what was said of it changed. Where what it says is said of none of those it could
       be, the person changed it, and it is none of them for certain. Where it is said of another, the sets moved up, and
       those beside it are not sure to be in their places either.
    2. Where an old set went, nobody can tell which of those with the very same numbers it was, nor which of those left
       over a set with other numbers was made from: it could be each of them.
    Of sets with the very same numbers as an old one, the new ones are the last, as log puts them."""
    size = len(common.SET_FIELDS)
    numbers = [[(x[0], *x[2:size]) for x in rows] for rows in (old, new)]

    if numbers[0] == numbers[1]:
        first = last = list(range(len(old)))
    else:
        first, last = _paired(old, new), [
            None if k is None else len(old) - 1 - k for k in reversed(_paired(old[::-1], new[::-1]))]
    loose: dict = {}  # a lift whose sets can not all be told: its sets that went, and those with other numbers since
    for lift in {x[0] for x in old}:
        places = {k for k, x in enumerate(old) if x[0] == lift}
        pairs = [(k, new[j]) for reading in (first, last) for j, k in enumerate(reading) if k in places]
        went = {k for reading in (first, last) for k in places - set(reading)}
        changed = {k for k, x in pairs if not _shown_alike(old[k], x)}
        if went or changed and any(k != n for k, n, x in zip(first, last, new) if x[0] == lift):
            loose[lift] = went | changed
    out, places = [], {}
    for j, (k, n) in enumerate(zip(first, last)):
        left = loose.get(new[j][0], set())
        if k is None or n is None and (left or not _shown_alike(old[k], new[j])):
            out.append([])  # a new one, or one that nobody can tell from a new one
            continue
        n = k if n is None else n
        could = {m for m, x in enumerate(numbers[0]) if x in (numbers[0][k], numbers[0][n])}
        if not (_shown_alike(old[k], new[j]) and _shown_alike(old[n], new[j])):
            could |= left
        if numbers[0][k] == numbers[0][n] and not could & left:
            places[j] = k
        out.append(_by_words(old, could, new[j]))
    # Those whose place is known: by it, unless one of the same numbers says what is said of another of them
    alike = {x: [k for k, y in enumerate(numbers[0]) if y == x] for x in numbers[0]}
    moved = set() if sure else {numbers[0][k] for j, k in places.items() if _of_another(old, k, alike[numbers[0][k]], new[j])}
    for j, k in places.items():
        if sure or numbers[0][k] not in moved:
            out[j] = [k]
    return out


def _paired(old: list, new: list) -> list[int | None]:
    """The place in old of each set of new, as details.carried pairs them, or None."""
    size = len(common.SET_FIELDS)
    return [its.get("at") for its in details.carried([(*x[:size], {"at": k}) for k, x in enumerate(old)], _unsaid(new)).details]


def _shown_alike(a, b) -> bool:
    """Whether two sets have the same numbers, as details.carried tells two weights apart."""
    size = len(common.SET_FIELDS)
    weights = [None if x[2] is None else details.weight_shown(x[2]) for x in (a, b)]
    return weights[0] == weights[1] and tuple(a[3:size]) == tuple(b[3:size])


def _taken_out(stood: list, by_import: set) -> tuple[set, list[set]]:
    """(names of the whole, [names, of each set in its order]): what was once said of an entry and is out of it now, by how
    it stood (_states). Each change is followed to the next: a name that was there, or was out, and is not there after it,
    is out. Whose set is whose is _whose's to say: of a set that could be several, a name is newly out where every one of
    them had it, and still out where any had. Only what an import filled and its own undo took back (by_import) was never
    taken out by anybody: an import after an undo writes again."""
    lists = [common.version_sets(x.get("sets", [])) for x in stood]
    whole, sets = set(), [set() for _ in lists[0]]
    for was, now, old, new in zip(stood, stood[1:], lists, lists[1:]):
        ours = was.get("revision") in by_import
        whole = (whole | (set() if ours else _names(was))) - _names(now)
        after = []
        for x, could in zip(new, _whose(old, new, True)):
            had = [] if ours else [set(common.set_said(old[k])) for k in could]
            out_of = could or [k for k, y in enumerate(old) if y[0] == x[0]]  # none it is for sure: any
            after.append((set().union(*(sets[k] for k in out_of)) | (set.intersection(*had) if had else set()))
                         - set(common.set_said(x)))
        sets = after
    return whole, sets


def _names(version: dict) -> set:
    """What a version has said of the whole entry, by name, its start among it."""
    return set(details.load(version.get("details"))) | ({START} if version.get("occurred_at") else set())


def fill(s, user_id: int, batch_id: int, fills: list[dict], by: str) -> list[dict]:
    """Each entry given what _fills found for it, its version kept first (common.keep_versions), as an edit keeps it: the
    items of the batch that say so. What an entry has stands, whatever a fill brings. The inline write's and a part's:
    either has just checked that every entry is at the revision its fill was decided on."""
    items = []
    for kind in ACTIVITIES:
        mine = [f for f in fills if f["kind"] == kind]
        for at in range(0, len(mine), IN_LIST):
            some = mine[at:at + IN_LIST]
            rows = _entries(s, user_id, kind, {f["id"] for f in some})
            if any(f["id"] not in rows or rows[f["id"]].revision != f["revision"] for f in some):
                raise RuntimeError("An entry to fill is not as it was read.")
            common.keep_versions(s, list(rows.values()), by)
            for f in some:
                row = rows[f["id"]]
                sets = sorted(row.sets, key=lambda x: x.id) if f.get("sets") else []
                if f.get(START) and row.occurred_at is None:
                    row.occurred_at, row.original_time = _began(f[START])
                if f.get("details"):
                    row.details = details.dump({**f["details"], **details.load(row.details)})
                for place, said in f.get("sets", ()):
                    sets[place].details = details.dump({**said, **details.load(sets[place].details)})
                items.append(updated_item(user_id, batch_id, kind, row.id, f["revision"], row.revision, None, filled=True,
                                          said=f["said"]))
            s.flush()
    return items


def _began(start: str) -> tuple[datetime, str]:
    """A start as an entry keeps it: in UTC (occurred_at), and as it was said (original_time)."""
    return datetime.fromisoformat(start).astimezone(timezone.utc), start


def fill_key(f: dict) -> tuple:
    """The day key (day_key) of the entry a fill is of."""
    return f["kind"], date.fromisoformat(f["date"]), f["part"] if f["kind"] == "cardio_entry" else None


FILLED_NOUNS = {"lift_session": ("workout", "workouts"), "cardio_entry": ("cardio entry", "cardio entries")}


def filled_words(fills: list[dict], dry: bool) -> str:
    """The count of what is filled, a sentence a kind: "412 workouts already there get their start time, length (410) and
    reps left (96)." A name with a number is of so many of them. "" with none."""
    said, words = [], {START: "start time", **{row.name: row.label.lower() for row in shapes.DETAILS}}
    for kind, nouns in FILLED_NOUNS.items():
        names = [{*f.get("details", ()), *(name for _, of in f.get("sets", ()) for name in of), *({START} & set(f))}
                 for f in fills if f["kind"] == kind]
        if names:
            each = {name: sum(name in x for x in names) for name in words}
            what = lifts._joined([word + (f" ({_count(each[name])})" if each[name] < len(names) else "")
                                  for name, word in words.items() if each[name]])
            one = len(names) == 1
            said.append(f"{_n(len(names), *nouns)} already there {('gets' if one else 'get') if dry else 'got'} "
                        f"{'its' if one else 'their'} {what}.")
    return " ".join([*said, f"Nothing else of {'it' if len(fills) == 1 else 'them'} {'changes' if dry else 'changed'}."]) \
        if said else ""


# ---------------------------------------------------------------- the write

def _whole(r: dict) -> None:
    """A row that is written whole, whatever of it was matched: each food of it, and its note with it."""
    r.pop("notes_left", None)
    if r["kind"] == "food_entry":
        r["matched"], r["unmatched"] = [], list(r["entries"])
        r["unmatched_ordinals"] = r.get("ordinals") or list(range(1, len(r["entries"]) + 1))


def _days_refused(s, user, bound: dict, to_write: list[dict]) -> list[tuple[dict, dict]]:
    """(row, refusal) of each measurement whose day could not hold it as the day will stand once this import is written
    (measure.judged): what goes of it by a "file" choice, and what comes."""
    rows = [r for r in to_write if r["kind"] == "measurement"]
    goes = [measure.Stand(entry_id, part, date.fromisoformat(on), None, None)
            for kind, on, part, ids in bound.get("replaced", ()) if kind == "measurement" for entry_id, _ in ids]
    faults = measure.judged(s, user.id, goes, [measure.Stand(None, r["measurement_kind"], r["date"], r["value"],
                                                             r.get("mode", "total")) for r in rows])
    return [(r, faults[day]) for r in rows if (day := (r["measurement_kind"], r["date"])) in faults] if faults else []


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
    original_value, original_unit, dedupe_key, and mode when it is not a total}; lift_session {notes, dedupe_key,
    sets}; food_entry {dedupe_key, entries, each with o, its place in the row}; cardio_entry {exercise_id, notes,
    dedupe_key, estimated_kcal, estimate_weight_kg, and cardio.NUMBER_FIELDS}. A weigh-in, a measurement and a food have
    notes too, only with text (_noted); a session and a cardio entry have details and start, only when said (_beside), and
    a set's details are the last of its items. estimate: a cardio row's {kcal, weight_kg}, or None."""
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
                "dedupe_key": lifts.session_key(on, r["notes"], r["keyed"]), "sets": [list(x) for x in r["keyed"]],
                **_beside(r)}
    if kind == "food_entry":
        return {"dedupe_key": food.entry_key(on, [food.entry_tuple(e) for e in r["unmatched"]]),
                "entries": [{"o": o, "meal": e["meal"], "description": e["description"], "kcal": e["kcal"],
                             "source": e["source"], "estimated": e["estimated"], **_food_beside(e)}
                            for e, o in zip(r["unmatched"], r["unmatched_ordinals"])]}
    ex, values = r["exercise"], r["values"]
    return {"exercise_id": ex.id, "notes": r["notes"] or "", "dedupe_key": cardio.cardio_key(on, ex.id, r["given"]),
            "estimated_kcal": estimate["kcal"] if estimate else None,
            "estimate_weight_kg": estimate["weight_kg"] if estimate else None,
            **{f: values[f] for f in cardio.NUMBER_FIELDS}, **_beside(r)}


def _beside(r: dict) -> dict:
    """{details, start} of a session or a cardio row, each only when the file said it: a frozen unit without them is what
    it was before they were read."""
    return {name: r[name] for name in ("details", START) if r.get(name)}


def cardio_estimate(r: dict, kg) -> dict | None:
    """A cardio row's calorie estimate: a Spotter export's own, where its row kept one (_kept_estimate), as the file
    has it; else cardio.estimate's own sum on kg, body weight now read once for the call, or None with no weight or
    no MET."""
    if r.get("kept"):
        return {"kcal": r["kept"]["estimated_kcal"], "weight_kg": r["kept"]["estimate_weight_kg"]}
    ex = r["exercise"]
    return None if kg is None or ex.met is None else {
        "kcal": metrics.cardio_kcal(ex.met, kg, r["values"]["minutes"]), "weight_kg": kg}


# The row builders the inline write (_write) and a part (write_units) share (P6): each a table's columns from a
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
    return {"occurred_at": None, "original_time": None, **values, "user_id": user_id, "logged_by": IMPORTED, "revision": 1,
            "zone": zone, "created_at": now, "updated_at": now, "deleted_at": None}


def _said_columns(v: dict) -> dict:
    """The columns of what a frozen session or cardio entry says beside its numbers, its start among them."""
    began = dict(zip(("occurred_at", "original_time"), _began(v[START]))) if v.get(START) else {}
    return {**({"details": details.dump(v["details"])} if v.get("details") else {}), **began}


def _session_rows(user_id: int, zone, on: date, v: dict, entry_id: int) -> tuple[dict, list[dict]]:
    session = _timed_row(user_id, zone, id=entry_id, date=on, notes=v["notes"], dedupe_key=v["dedupe_key"],
                         **_said_columns(v))
    sets = [{"user_id": user_id, "session_id": entry_id, **common.set_values(x)} for x in v["sets"]]
    return session, sets


def _food_row(user_id: int, zone, on: date, key: str, e: dict, entry_id: int) -> dict:
    return _timed_row(user_id, zone, id=entry_id, date=on, meal=e["meal"], description=e["description"],
                      kcal=e["kcal"], source=e["source"], estimated=e["estimated"], saved_food_id=None, dedupe_key=key,
                      notes=e.get("notes", ""), **{k: e[k] for k in FOOD_KEPT if e.get(k) is not None})


def _cardio_row(user_id: int, zone, on: date, v: dict, entry_id: int) -> dict:
    return _timed_row(user_id, zone, id=entry_id, date=on, exercise_id=v["exercise_id"], notes=v["notes"],
                      dedupe_key=v["dedupe_key"], estimated_kcal=v["estimated_kcal"],
                      estimate_weight_kg=v["estimate_weight_kg"], **{f: v[f] for f in cardio.NUMBER_FIELDS},
                      **_said_columns(v))


def _write(s, user, to_write: list[dict], today: date) -> bool | None:
    """The rows, written in the order of work: weigh-ins first, so cardio's estimate sees them. Whether that estimate
    had a body weight to go by; None when no cardio needed one. The entries take their ids by kind at once
    (weight_store.allocate_many, ascending in the order of work) and go CHUNK to a statement, with the person's zone
    read once. A weigh-in is built by weight.values, a measurement as its event, a session, food entry or cardio entry
    as fitness_store._complete completes one (revision 1, its times, the zone), and a session's sets after it, numbered
    by the database in the order sent. Each written row is given as its id and revision, all _ledger and the held days
    read of it. The rows are built from their frozen values by the builders a part's write_units uses (P6)."""
    by_kind = {kind: [r for r in to_write if r["kind"] == kind] for kind in ORDER}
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
        if "held" in r:  # a measurement of this call that holds its day for the rows after it
            r["held"]["id"] = r["row"].id
    return estimated


def write_units(s, user, part_units: list, zone: str) -> list[dict]:
    """One part's frozen units written (P6, section 6.4 step 9) with the row builders _write uses: ids from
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
                          entry_id=entry_id, revision=1, position=u["k"], ordinal=ordinal, grp=u.get("g"),
                          moment=None if u.get("moment") is None else datetime.fromisoformat(u["moment"]), zone=zone,
                          said=said_digest([_told_by(u["values"])])))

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


def _evidence(decided: list[dict], failed: list[dict], judged: list) -> list:
    """All that decides what this call writes: each row's content and outcome, its source, occurrence and the entry a
    changed row names, the rows refused, and the readings its weigh-ins were judged against. Taken before the write,
    which gives the new rows their ids."""
    return [[[r["n"], r["key"], r["outcome"], _taker_id(r["taker"]) if "taker" in r else None,
              [food.entry_tuple(e) for e in r.get("unmatched", ())],
              r.get("origin"), r["occurrence"], r.get("was")] for r in decided],
            [[f["row"], f["error"]] for f in failed], judged]


def _cardio_basis(s, user, to_write: list[dict]) -> list | None:
    """What a write's cardio estimate rests on beside its own weigh-ins: every live weigh-in of the person, by
    id and revision, as body.current reads them in _write. None when the call writes no cardio."""
    if not any(r["kind"] == "cardio_entry" for r in to_write):
        return None
    w = weight_store.Weight
    return [list(row) for row in s.execute(select(w.id, w.revision).where(
        w.user_id == user.id, w.deleted_at.is_(None)).order_by(w.id))]


def decide(s, user, rows: list, units: dict, bound: dict) -> "import_parts.Decision":
    """The decide half of _run (P6, section 7): the rows checked and decided as a preview decides them, nothing
    written and no window or limit checked. Returns import_parts.Decision(out, bound): out exactly what
    _run(s, user, rows, True, units, bound=bound) answers, and bound the same dict _run fills (namespace, choices, by,
    page, decided, failed, evidence, replaced)."""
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


def _run(s, user, rows: list, dry: bool, units: dict, *, bound: dict, approved: str | None = None) -> dict:
    """Check, decide, and write unless dry. bound ({namespace[, batch, choices, by, page]}) is given what was decided:
    the evidence, the decided rows, the refused ones, the names missed. approved: a write's, the evidence of the
    preview the person said yes to. A call that no longer matches it writes nothing: proposal_expired, the one error
    here. A write records its batch, or, when it cannot all be written now, is given back as {"defer": Decision}."""
    today = users.today_for(user)
    now = db.utcnow()
    decided, failed, missed = _check_rows(s, user, rows, units, today, bound)
    to_write, day_taken = _decide(s, user, decided, bound)
    if refused := _days_refused(s, user, bound, to_write):
        decided, to_write = _refuse(refused, decided, to_write, failed, bound)
    fills = _fills(s, user, decided, bound)
    review, judged = _review(s, user, to_write, today)
    evidence = _evidence(decided, failed, judged)
    # A write rests on more than its rows: which weigh-ins need a review, the day it is today (a future date), and the
    # weigh-ins a cardio estimate reads. A change in any is a new preview.
    extra = {"today": today.isoformat(), "review": review, "cardio": _cardio_basis(s, user, to_write)}
    if bound.get("choices"):  # the page's held days: what was chosen, and what "file" would delete
        extra.update(choices=[[c["kind"], c["from"].isoformat(), c["to"].isoformat(), c["choice"], c.get("part")]
                              for c in bound["choices"]], replaced=bound.get("replaced", []))
    if fills:  # the entries filled, each at its revision, and with what
        extra["fills"] = fills
    evidence.append(extra)
    bound.update(evidence=evidence, decided=decided, failed=failed, missed=missed, fills=fills)
    if not dry:
        if common.fingerprint("baseline", {"rows": evidence}) != approved:
            return weight._expired()
        review = None  # the person has seen it
    writing = sum(_written_count(r) for r in to_write)
    since = now - timedelta(hours=IMPORT_HOURS)
    admission = common.ADMISSION.get()  # D5: the imported rows an erase removed still count
    imported = len(_imported_since(s, user.id, since)) + (
        len(admission.carried("import", user.id, since)) if admission is not None else 0)
    within = imported + writing <= IMPORT_LIMIT

    def answer(preview: bool, estimated: bool | None) -> dict:
        return _result(rows, preview, units, decided, failed, day_taken, missed, to_write, imported, within,
                       estimated, today, review, fills)

    if dry:
        return answer(True, _estimated(s, user, to_write, today))
    if not within or _unfinished(s, user.id):
        # P6: past the window, over the limit, or behind an unfinished import of the account: nothing is written in
        # this request. The caller builds the plan from this decision, accepts it, and the runner writes it in parts.
        from app.services import import_parts
        return {"defer": import_parts.Decision(answer(True, _estimated(s, user, to_write, today)), bound)}
    removed = _remove_replaced(s, user, bound)
    # With nothing to write there is no estimate to speak of
    estimated = _write(s, user, to_write, today) if to_write else None
    filled = fill(s, user.id, bound["batch"].id, fills, bound.get("by", "web"))
    _ledger(s, user, decided, failed, bound["batch"], now, removed, filled)
    return answer(False, estimated)


def _ranges(decided: list[dict]) -> dict:
    def span(values):
        return {"lowest": min(values), "highest": max(values)} if values else None
    weights = [rules.keep(r["kg"], 2) for r in decided if r["kind"] == "bodyweight"]
    sizes = [r["value"] for r in decided if r["kind"] == "measurement" and r["measurement_kind"] in BODY_SIZES]
    # a weight lifted is above 0: a bodyweight set's 0, a band's 0 and an assisted lift's help are none
    sets = [x["weight_kg"] for r in decided if r["kind"] == "lift_session" for x in r["sets"]
            if x["weight_kg"] is not None and x["weight_kg"] > 0]
    km = [r["values"]["distance_km"] for r in decided if r["kind"] == "cardio_entry"
          if r["values"]["distance_km"] is not None]
    return {"bodyweight_kg": span(weights), "body_size_cm": span(sizes),
            "heaviest_set_kg": max(sets) if sets else None, "longest_km": max(km) if km else None}


def _counts(decided: list[dict], failed: list[dict]) -> dict:
    counts = {kind: {"written": 0, "already_there": 0, "day_taken": 0, "failed": 0} for kind in ORDER}
    for r in decided:
        if r["outcome"] == "changed":  # listed under changed, never counted by kind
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


def _result(rows, dry, units, decided, failed, day_taken, missed, to_write, imported, within,
            cardio_estimated, today, review, fills=()) -> dict:
    outcomes = {"written": 0, "already_there": 0, "day_taken": 0, "failed": len(failed), "changed": 0}
    for r in decided:
        outcomes[r["outcome"]] += 1
    counts = _counts(decided, failed)
    ranges = _ranges(decided)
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
        "imported_last_24h": imported, "import_limit": IMPORT_LIMIT, "within_import_limit": within,
        "summary": summary_of(dry, len(rows), decided, failed, today, fills=fills),
        "links": {"progress": links.page("progress"), **({"day": links.page("day", date=end)} if end else {})},
    }
    note = _note(dry, to_write, cardio_estimated, within, imported, out)
    if review:
        out["weight_review"] = review
        note = f"{note or ''} {_review_words(review, today)} Nothing is saved until the person confirms.".strip()
    if note:
        out["note"] = note
    # entry_id is the row's own kind's (its kind) unless the source id was written as another kind (P6 fix round,
    # F1): then entry_kind names that kind, so the entry is never read as one of the row's kind. Only then, so an
    # answer whose entry is of the row's kind stays as it was, word for word.
    changed = [{"row": r["n"], "kind": r["kind"], "date": r["date"].isoformat(), "source": r["origin"],
                "entry_id": r["was"], **({"entry_kind": r["was_kind"]} if r["was_kind"] != r["kind"] else {})}
               for r in sorted(decided, key=lambda r: r["n"]) if r["outcome"] == "changed"]
    return {**out, "changed": changed[:LISTED], "more_changed": max(0, len(changed) - LISTED)}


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


def summary_of(dry: bool, rows: int, decided: list[dict], failed: list[dict], today, size=None, fills=()) -> str:
    """A call's summary (_summary, then the changed rows' line and the line of the notes not added (_notes_left; in
    the file's rows, each food is a row of its own)), its rows counted by size: size(ns),
    how many the rows numbered ns count for in the caller's unit; None, one a row, the call's own. The import page
    passes the file's rows each sent row was made from (import_file.file_rows), so every count it shows is in one
    unit. rows: how many rows were sent. fills: the entries filled, counted by themselves at the end (filled_words)."""
    count = size or len
    by = {"written": [], "already_there": [], "day_taken": [], "changed": []}
    beaten = [r["n"] for r in decided if by_row(r)]
    for r in decided:
        if not by_row(r):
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
    text = _summary(dry, count(list(range(1, rows + 1))), outcomes, _counts(decided, failed), _ranges(decided),
                    start, end, today, count(_repeated(decided)), entries_there, in_rows, bool(fills))
    if beaten:
        n = count(beaten)
        text += (f" {_n(n, 'row', 'rows')} {'is' if n == 1 else 'are'} left out for an earlier row of the same day: "
                 "Spotter keeps one such value a day.")
    text += _added_words(decided, count, today, dry)
    if by["changed"]:
        text += " " + _words().IMPORT_CHANGED_LINE.format(rows=_n(count(by["changed"]), "row", "rows"))
    left = {r["n"]: r for r in decided if r.get("notes_left")}
    if left:
        foods = [r["notes_left"] for r in left.values() if r["kind"] == "food_entry"] if size else []
        rows = count([n for n, r in left.items() if not (size and r["kind"] == "food_entry")]) + sum(foods)
        text += " " + NOTES_LEFT_LINE.format(rows=_n(rows, "row", "rows"))
    return f"{text} {filled_words(fills, dry)}" if fills else text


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
    """What a call says of the days it adds up: how many rows, of which kinds, how many days, and one day's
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
             repeated: int = 0, entries_there: int = 0, in_rows: str = "", fills: bool = False) -> str:
    """The preview, written and run-again sentences: see the module notes. fills: entries already there get something, so
    no sentence says that nothing is written or new, but that no entry is."""
    span = _span(start, end, today)
    there, taken, refused = outcomes["already_there"], outcomes["day_taken"], outcomes["failed"]
    listing = _listing(counts)
    if dry:
        nothing = "Would write no new entry." if fills else "Would write nothing."
        parts = ["Preview, nothing written.", f"{_n(total, 'row', 'rows')}{span}.",
                 f"Would write {listing}." if listing else nothing]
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
        nothing = "No new entry" if fills else "Nothing new"
        if total == 1:
            return f"{nothing}: the row{span} is already there.{beside}"
        return f"{nothing}: all {_n(total, 'row', 'rows')}{span} are already there.{beside}"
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


def _note(dry: bool, to_write: list[dict], cardio_estimated, within: bool, imported: int, out: dict) -> str | None:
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
    if dry and not within:
        # P6: a yes past the window is accepted, and Spotter writes the rest itself as the window allows
        notes.append(f"Spotter imports at most {_n(IMPORT_LIMIT, 'entry', 'entries')} in any {IMPORT_HOURS} hours, and "
                     f"{_n(imported, 'was', 'were')} imported in the last {IMPORT_HOURS} hours: on a yes, Spotter "
                     "writes what fits now and the rest by itself later.")
    return " ".join(notes) or None

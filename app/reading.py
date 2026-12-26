"""The one reader of what an assistant sent (contract stage-10-fewer-calls, section 4): other names of a field, a known
field in the wrong place, a list's words, a unit said beside a number, stones, and days said in words.

  without_nulls(function, sent, clears, holders) -> the call
        for every function, before any other rule: a field sent as null is a field not sent, but where it clears one.
  tidy(function, sent) -> Tidied        names, numbers with their units, places, then list words. It needs no account.
        For log, edit_entry, restore_entry and delete_entry (the last two: the kind alone) and each of their items; a
        call of any other function comes back as it was.
  fill(function, arguments, person) -> (arguments, refusal | None)
        what needs the account: the unit of a bare weight or distance, days said in words, a time with no offset. For a
        note, and for a function that reads, the days alone.
  word(kind, field, value) -> str | None        one word of a closed list, or None when it is not one.

A value is read only when all four hold; if one fails, reading it would be a guess:
  R1 one meaning: exactly one thing Spotter takes can be meant, never by how close the spelling is.
  R2 nothing is lost: what a reading leaves out is also in a text that is kept.
  R3 no number is made up: a unit comes from the field's name, from beside the number, or, for weight and distance
     alone, from the person's setting (fill).
  R4 the places agree: one thing sent in two places with two values is refused.
What fails R2 or R4 is in Tidied.problems, and so is a field that could belong to one of several parts, and a weight
that does not read. Anything else that is not read passes on as it was sent, and the service refuses it in its own
words. A call with problems is not run: its arguments are there for the checks that follow, so one answer can hold
every problem.

What is said of a set or of an entry beside its numbers (shapes.DETAILS) is read by the names of its rows alone, its other
names among them, at the place it belongs to: a set's in the part, the whole's in details. "3 min" is read there by the
row's own units. app/details.py judges the value.

A new kind or field is read by being in the tables: LOG and EDIT (where each field goes), NAMES (its other names), UNITS
(the unit in its name), LISTS (a closed list's words) or NO_LIST, DAYS or OTHER_DAYS. tests/test_calls_reading.py
compares each with what is published and fails for one that is missing.

Pure: no database, no account, no service. It imports rules, the exercise list, log_shape, where log's kind words and
fields are written once, and shapes, for the words of the kinds of day.
"""

import copy
import difflib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from decimal import Decimal

from app import exercises, log_shape, rules, shapes


@dataclass(frozen=True)
class Tidied:
    """A call as tidy left it. arguments: canonical names, places and list words. problems: rules.error dicts, each
    with field, and with item when it is in items."""
    arguments: dict
    problems: tuple = ()


@dataclass(frozen=True)
class Person:
    """What fill needs of the account: today and zone are the person's own, the units their settings."""
    today: date
    zone: tzinfo
    weight_unit: str
    distance_unit: str


def key(text) -> str:
    """The one folding of a name or a word: case, _ and -, brackets and spaces. Never the spelling."""
    return " ".join(re.sub(r"[_\-()\[\]{}]", " ", str(text)).casefold().split())


# ---------------------------------------------------------------- where each field goes

@dataclass(frozen=True)
class Shape:
    """Where a kind's fields go in one function: at the top, in details, or in each row of its list, which stands at
    rows (a path), None for a kind with no list. made: whether a list may be started from loose fields. level: whose
    details (shapes.LEVELS) its own details hold, None for a kind that has none, and of_row whose its rows do. unlisted:
    more of details, which guide alone names."""
    top: tuple
    details: tuple = ()
    row: tuple = ()
    rows: str | None = None
    made: bool = False
    level: str | None = None
    of_row: str | None = None
    unlisted: tuple = ()


BARE = {"weight": "weight_unit", "distance": "distance_unit"}  # no unit in the name: the person's setting gives it
_TOP = ("kind", *log_shape.TOP_FIELDS)
LOG = {
    "lifts": Shape((*_TOP, "parts"), log_shape.folded_details("lifts"), log_shape.folded_row("lifts"), "parts", True,
                   log_shape.level_of("lifts"), log_shape.SET, log_shape.UNLISTED["lifts"]),
    "cardio": Shape((*_TOP, "parts"), log_shape.folded_details("cardio"), log_shape.folded_row("cardio"), "parts", True,
                    log_shape.level_of("cardio")),
    "food": Shape(_TOP, log_shape.folded_details("food"), log_shape.folded_row("food"), "details.entries", True),
    **{kind: Shape(_TOP, log_shape.folded_details(kind), level=log_shape.level_of(kind))
       for kind in ("bodyweight", "measurement", *log_shape.STEP_DETAILS)},
    "context": Shape(("kind", "date", "allow_repeat", "key"),
                     ("text", "kind", "subject", "exercise", "body_region", "for_date", "until", "supersedes")),
}
_ENTRY = ("kind", "entry_id", "revision", "key")
# edit_entry's sets take the place of every set there is, so none is ever made of a loose field.
EDIT = {
    "lifts": Shape((*_ENTRY, "date", "notes", "sets", "set_details", "details"), (),
                   ("exercise", "set_number", "weight_kg", "weight_lb", "reps", "time_s", "distance_m", "weight"), "sets",
                   level=log_shape.level_of("lifts"), of_row=log_shape.SET),
    "bodyweight": Shape((*_ENTRY, "date", "kg", "lb", "weight", "notes")),
    "measurement": Shape((*_ENTRY, "date", "value", "notes")),
    "food": Shape((*_ENTRY, "date", "meal", "description", "kcal", "protein_g", "carbs_g", "fat_g", "portion",
                   "notes")),
    "cardio": Shape((*_ENTRY, "date", "exercise", "minutes", "distance_km", "distance_mi", "distance", "incline_pct",
                     "speed_kmh", "speed_mph", "avg_hr", "machine_kcal", "notes", "details"), level=log_shape.level_of("cardio")),
    "climb": Shape((*_ENTRY, "date", "scale", "grade", "attempts", "completed", "notes", "details"), level=log_shape.level_of("climb")),
    "day": Shape((*_ENTRY, "date", "state", "notes")),
    "event": Shape((*_ENTRY, "date", "word", "until", "notes")),
    "number": Shape((*_ENTRY, "date", "word", "value", "moment", "method", "notes")),
    "context": Shape((*_ENTRY, "text", "note_kind", "subject", "exercise", "body_region", "date", "for_date", "until",
                      "state")),
}
# What the rows of a list may share, so that said once beside the list it is each row's: {field: the field that must be
# one and the same in every row for that to hold, or None}. A set must have a lift, and a meal is eaten together. exact
# is about the lift's name, so it goes with one name alone. Never a field that counts or measures one row: reps, kcal.
SHARED = {"lifts": {"movement": None, "exercise": None, "exact": ("movement", "exercise")}, "food": {"meal": None}}
# And what is said of a set, but an amount: "all paused" is each set's, and "2 left" is of one.
_SAID_ONCE = {row.name: None for row in shapes.details_of(log_shape.SET) if row.kept != shapes.AMOUNT}
LISTED_AS = ("parts", "sets", "entries")  # a kind's list, by any of Spotter's own names for one

# ---------------------------------------------------------------- the kind

NOTE_WORDS = ("context", "note", "notes")
# The kinds edit_entry, delete_entry and restore_entry take: log's own words, and the words an answer gives in kind. And
# log's everyday words, but for a kind with something saved beside its entries, which such a word could mean as well: a
# workout may be a routine, and a meal a saved food.
ENTRY_WORDS = {key(w): w for w in (*log_shape.FOLDED_KINDS, *log_shape.TABLE_WORDS.values(), "climb", "saved_food", "routine",
                                   "program", "goal")}
SAVED_TOO = ("lifts", "food")
_CARDIO_ALONE = (key("cardio"), key(log_shape.TABLE_WORDS["cardio"]))  # the kind's own names, which say no activity
# Every name of a lift or an activity on Spotter's list, by its key: its own, its aliases and the plain words for it.
_NAMED = {kind: frozenset(rules.name_key(name) for name in (*words, *(name for row in exercises.MOVEMENTS if row.kind == of
                                                                      for name in (row.name, *row.aliases))))
          for kind, of, words in (("lifts", "lift", exercises.WORDS), ("cardio", "cardio", exercises.ACTIVITY_WORDS))}
_EDITED = {**{table: kind for kind, table in log_shape.TABLE_WORDS.items()}, **{k: k for k in EDIT}}

# ---------------------------------------------------------------- other names of a field

_EVERY = (("notes", "note"), ("entry_id", "id"))
_WHEN = (("occurred_at", "start", "start_time", "started_at", "started"), (log_shape.END, "end_time", "ended_at", "ended"))
# For each kind, the names that mean one field: Spotter's own two names for it, the name an answer gives it among them,
# or a word with that one meaning. Which of them a function takes is in its Shape. A unit in a name (weight_lbs, lbs) is
# UNITS' to read. A weigh-in has one number, so a measurement's word for its number, value, is its weight. figures is no
# kind of entry: it is what get_figures takes, where a call names a period.
NAMES = {
    "lifts": (("movement", "exercise"), *_EVERY, *_WHEN),
    "cardio": (("movement", "exercise", "activity"), *_EVERY, _WHEN[0]),
    "bodyweight": (("weight", "value"), *_EVERY),
    "measurement": (("kind", "measurement_kind", "measurement"), *_EVERY),
    "food": (("kcal", "kcals", "calories"), *_EVERY),
    "climb": _EVERY,
    "day": _EVERY,
    "event": _EVERY,
    "number": _EVERY,
    "context": (("kind", "note_kind"), ("exercise", "movement"), ("text", "notes", "note"), ("date", "effective_on"),
                ("entry_id", "id")),
    "figures": (("over", "period", "time", "timeframe", "time_frame", "time_range", "date_range", "range", "since", "last"),),
}
# The names an answer gives an entry's fields that no call takes, each with why it is not read as another. kind.name is
# one that another kind takes.
ANSWERS_ONLY = {
    "Spotter's own record of the entry": (
        "logged_by", "created_at", "updated_at", "deleted_at", "ended_on", "superseded_by", "zone", "source",
        "new_bests", "exercise_id"),
    "worked out by Spotter, never sent": (
        "pace", "pace_per_km", "estimate", "estimated_kcal", "estimate_weight_kg", "estimated_max_kg", "volume_kg",
        "category", "region", "muscle"),
    "a count, not a field": ("exercises",),
    "the same thing as value, kg or occurred_at beside it, as first said": (
        "original_value", "original_unit", "original_time"),
    "a time of day no call sends for this kind": ("climb.occurred_at",),
    "a family of lifts, named by one of them: read as exercise it would be that one lift": ("family",),
    "a saved food's or a USDA food's own name, or what the person ate: its id says which food it is": (
        "food", "saved_food_name", "serving_label"),
}

# ---------------------------------------------------------------- numbers and units

# The unit in a field's own name: field -> (what it measures, the unit).
UNITS = {"weight_kg": ("weight", "kg"), "kg": ("weight", "kg"), "weight_lb": ("weight", "lb"), "lb": ("weight", "lb"),
         "time_s": ("time", "s"), "minutes": ("time", "min"), "distance_m": ("distance", "m"),
         "distance_km": ("distance", "km"), "distance_mi": ("distance", "mi"), "speed_kmh": ("speed", "kmh"),
         "speed_mph": ("speed", "mph"), "incline_pct": ("incline", "%"), "avg_hr": ("average heart rate", "bpm"),
         "machine_kcal": ("machine kcal", "kcal"), "kcal": ("kcal", "kcal"), "grams": ("grams", "g"),
         "protein_g": ("protein", "g"), "carbs_g": ("carbs", "g"), "fat_g": ("fat", "g")}
# Every field whose number is also read from a text that says its unit, such as "80 kg": value is _measured_value's.
AS_TEXT = frozenset((*UNITS, *BARE, "value"))
_G, _KCAL = {"g": ("g", "gram", "grams")}, {"kcal": ("kcal", "kcals", "calories")}
# How each unit is said, for what is measured: m is metres of a distance, and no unit of a time.
UNIT_WORDS = {
    "weight": {"kg": ("kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"), "lb": ("lb", "lbs", "pound", "pounds"),
               "st": ("st", "stone", "stones"), "st_lb": ("st lb", "stones and pounds")},
    "time": {"s": ("s", "sec", "secs", "second", "seconds"), "min": ("min", "mins", "minute", "minutes"),
             "h": ("h", "hr", "hrs", "hour", "hours")},
    "distance": {"m": ("m", "metre", "metres", "meter", "meters"), "km": ("km", "kms", "kilometre", "kilometres",
                                                                         "kilometer", "kilometers"),
                 "mi": ("mi", "mile", "miles")},
    "speed": {"kmh": ("kmh", "km/h", "kph"), "mph": ("mph", "mi/h")},
    "incline": {"%": ("%", "pct", "percent")}, "average heart rate": {"bpm": ("bpm",)},
    "machine kcal": _KCAL, "kcal": _KCAL, "grams": _G, "protein": _G, "carbs": _G, "fat": _G,
}
_UNIT_OF = {what: {said: unit for unit, words in units.items() for said in words} for what, units in UNIT_WORDS.items()}
# Units that turn into one another exactly, each in the smallest. A kg and a lb never do: each has its own field.
_MILE = Decimal(repr(rules.OTHER_FIELDS["distance_mi"][1])) * 1000  # in metres
_EXACT = {"lb": ("weight", Decimal(1)), "st": ("weight", Decimal(14)), "s": ("time", Decimal(1)),
          "min": ("time", Decimal(60)), "h": ("time", Decimal(3600)), "m": ("distance", Decimal(1)),
          "km": ("distance", Decimal(1000)), "mi": ("distance", _MILE)}
_ALONE = ("weight", "time", "distance")  # what a unit's word alone, as a field's name, can only be
_NOT_ALONE = ("hr", "min")  # but these: a heart rate, a least


def _number_names() -> dict:
    """{a folded name: (what it measures, its unit or None)}: weight, weight lbs and lbs; duration and duration min."""
    names = {}
    for what, units in _UNIT_OF.items():
        for said in (what, "duration") if what == "time" else (what,):
            names[said] = (what, None)
            names.update({f"{said} {unit_said}": (what, unit) for unit_said, unit in units.items()})
        if what in _ALONE:  # one letter alone could be anything
            names.update({unit_said: (what, unit) for unit_said, unit in units.items()
                          if len(unit_said) > 1 and unit_said not in _NOT_ALONE})
    return names


_NUMBER_NAMES = _number_names()
_WITH_UNIT = re.compile(r"\s*([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))\s*([^0-9\s.][^0-9]*?)\s*")
_STONES_SAID = re.compile(r"[0-9]\s*st(?:ones?)?(?![a-z])", re.IGNORECASE)
WEIGHT_FIX = "Send it as weight, such as 12 st 4 lb, 60 kg or 135 lb."

# ---------------------------------------------------------------- the closed lists

# A body region's other words, as memory.REGION_WORDS has them. back is a guess by R1, and kept as it is there.
_REGION_WORDS = {"shoulder": "shoulders", "bicep": "biceps", "tricep": "triceps", "calf": "calves",
                 "quad": "quadriceps", "quads": "quadriceps", "hamstring": "hamstrings", "glute": "glutes",
                 "lat": "lats", "trap": "traps", "knees": "knee", "abs": "abdominals", "back": "lower back"}
_NOTE_KINDS = ("fact", "constraint", "preference", "intention")


def _list(words, others=None) -> dict:
    """{a folded word: the word Spotter takes}: each word, its other words, and each with a plural s more or less."""
    table = {**{key(w): w for w in words}, **{key(said): w for said, w in (others or {}).items()}}
    for said, w in list(table.items()):
        if len(said) > 3 and not said.endswith("ss"):
            table.setdefault(said[:-1] if said.endswith("s") else said + "s", w)
    return table


LISTS = {
    "context": {"kind": _list(_NOTE_KINDS), "note_kind": _list(_NOTE_KINDS),
                "subject": _list(("aims", "body", "food", "training", "life", "gaps")),
                "body_region": _list((*exercises.MUSCLE_NAMES, "knee"), _REGION_WORDS),
                "state": _list(("active", "resolved", "done", "cancelled"))},
    "food": {"meal": _list(rules.MEALS)},
    "measurement": {"kind": _list(rules.MEASUREMENTS, log_shape.MEASURE_WORDS), "mode": _list(("total", "increment")),
                    "unit": _list(("in", *dict.fromkeys(unit for unit, *_ in rules.MEASUREMENTS.values())),
                                  {"inch": "in", "inches": "in", "centimetre": "cm", "centimeter": "cm", "hour": "h",
                                   "hr": "h", "hrs": "h", "step": "steps", "millilitre": "ml", "milliliter": "ml"})},
    "bodyweight": {"mode": _list(("reading",)), "action": _list(("confirm", "cancel")),
                   "intent": _list(("unclear", "bodyweight"))},
    "lifts": {"action": _list(("confirm", "cancel"))},
    # A word that says two things of two kinds of day passes on, and is read once the kind is known (shapes.state).
    "day": {"about": shapes.abouts(), "state": shapes.states()},
    **{shape: {"about": _list([kind.name for kind in shapes.of(shape)], {
        word: kind.name for kind in shapes.of(shape) for word in kind.finds})} for shape in (shapes.EVENT, shapes.NUMBER)},
}
# A test's unit by its one name, where it is one of UNIT_WORDS. Any other goes on as it was sent (services/happened.py).
LISTS["number"] |= {"moment": _list(shapes.MOMENTS), "unit": {
    said: unit for what in _ALONE for said, unit in _UNIT_OF[what].items() if unit != "st_lb"}}
# Every field that is no closed list. kind at the top is read by its own words, above.
NO_LIST = frozenset((
    "date", "notes", "allow_repeat", "key", "parts", "entry_id", "revision", "sets", "new_session", "session_id", "own",
    "movement", "exercise", "weight_kg", "weight_lb", "weight", "reps", "time_s", "minutes", "distance_m",
    "distance_km", "distance_mi", "distance", "exact", "set_number", "incline_pct", "speed_kmh", "speed_mph", "avg_hr",
    "machine_kcal", "occurred_at", "end", "set_details", "details", "kg", "lb", "proposal", "entries", "value",
    "description", "kcal", "estimated",
    "portion", "protein_g", "carbs_g", "fat_g", "macros_estimated", "saved_food_id", "servings", "usda_fdc_id", "grams",
    "text", "for_date", "until", "supersedes", "scale", "grade", "attempts", "completed", "word", "method"))


def word(kind: str, field: str, value) -> str | None:
    """The word of a closed list a value is, or None: no such list, or no word of it as spelled."""
    return LISTS.get(kind, {}).get(field, {}).get(key(value)) if isinstance(value, str) else None


# ---------------------------------------------------------------- the days

# Each function's fields that hold a day already past: these take today, yesterday, 3 days ago or a weekday. name[].x is
# x in each of the list name. An item's is read as its own call's date is (_each).
DAYS = {
    "log": ("date", "items[].date"), "edit_entry": ("date", "items[].date"), "get_log": ("date", "before"),
    "get_progress": ("from_date", "to_date"), "get_figures": ("from_date", "to_date"),
    "get_data": ("from_date", "to_date", "queries[].from_date", "queries[].to_date"),
}
# Every other published day, passed on as sent: a day to come, and a file's own date.
OTHER_DAYS = {
    "log": ("details.until", "details.for_date"), "edit_entry": ("until", "for_date"),
    "set_goal": ("target_date",), "save_program": ("start_on",),
    "import_entries": ("rows[].date",), "get_figures": ("over",),
}
_CURSOR = ("get_log", "before")  # a day or the last answer's cursor: what is no day goes on as it is


# ---------------------------------------------------------------- one call, taken apart

class _Unread(Exception):
    """A details or a list that is not one: nothing in the call is moved, and the service refuses it."""


def _json(value, shape):
    """An object or a list sent as JSON text, read; anything else as sent."""
    if isinstance(value, str):
        try:
            read = json.loads(value)
        except (ValueError, RecursionError):
            return value
        return read if isinstance(read, shape) else value
    return value


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# ---------------------------------------------------------------- what is said beside the numbers

SAID_OF_A_SET = frozenset(shapes.detail_names(log_shape.SET))  # every name of it, by its key


def _by_level(level: str | None) -> dict:
    """{a name's key: (the field it is, its row, its way)} of a level, {} for none."""
    return {name: (way.name if way else row.name, row, way)
            for name, (row, way) in (shapes.detail_names(level) if level else {}).items()}


_FEET = {"ft": ("foot", "feet")}
_OF_MOST = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/|(?:out )?of)\s*([0-9]+)\s*")


def _unit_said(text: str, row, way) -> tuple | None:
    """(the number, how many of the kept unit its unit holds) of a text such as "3 min", by the units the row is read back
    in and what turns into them exactly, or None. The unit of "7 of 10" is None: a number on a scale that ends at 10."""
    scale = _OF_MOST.fullmatch(text)
    if scale:
        most = way.zero if way else row.high if row.shows[0][0] == "" else None
        return (Decimal(scale[1]), None) if most == int(scale[2]) else None
    found = _WITH_UNIT.fullmatch(text)
    if found is None or rules.to_float(found[1]) is None:
        return None
    word_said = key(found[2])
    for unit, size in ((unit, Decimal(repr(size))) for unit, size in (*row.shows, *row.miles) if unit):
        if word_said in (unit, unit.removesuffix("s"), *_FEET.get(unit, ())):
            return Decimal(found[1]), size
        what, holds = _EXACT.get(unit, (None, None))
        said = _UNIT_OF.get(what, {}).get(word_said)
        if said in _EXACT:
            return Decimal(found[1]), _EXACT[said][1] / holds * size
    return None


def said_of(function: str, kind) -> tuple:
    """The names something is said of a whole entry of this kind by, in this function, or ()."""
    found = _kind_of(function, kind)[1] if function in ("log", "edit_entry") else None
    shape = (LOG if function == "log" else EDIT).get(found)
    return log_shape.said_names(shape.level) if shape else ()


def _plain(number: Decimal):
    return int(number) if number == number.to_integral_value() else float(number)


class _Call:
    """One call of one kind, held as its places: "top", "details" and each row's index, with a path for each field as
    the person's assistant sent it."""

    def __init__(self, function: str, kind: str, sent: dict):
        self.kind, self.shape = kind, (LOG if function == "log" else EDIT)[kind]
        self.edits = function != "log"
        self.problems: list[dict] = []
        self.sent = sent
        shape = self.shape
        # An edit's kind is the entry's, never a field; a note's own kind and a measurement's are fields of details.
        self.own = {*shape.top, *shape.details, *shape.unlisted, *shape.row} - (set() if "kind" in shape.details
                                                                              else {"kind"})
        self.names = {key(f): f for f in self.own}
        for group in NAMES[kind]:
            for field in self.own & set(group):
                self.names.update({key(name): field for name in group if key(name) not in self.names})
        self.measured = {UNITS[f] for f in self.own if f in UNITS}
        self.of_whole, self.of_set = _by_level(shape.level), _by_level(shape.of_row)
        self.said_whole, self.said_set = ({field for field, *_ in names.values()} for names in (self.of_whole, self.of_set))
        self.fields = self.own | self.said_whole | self.said_set
        self._take_apart()

    # ---- apart and together

    def _take_apart(self):
        self.top = dict(self.sent)
        details = _json(self.sent.get("details"), dict)
        if details is not None and not isinstance(details, dict):
            raise _Unread
        self.details = dict(details or {})
        if self.details:
            self.top.pop("details")
        self.rows, self.at = [], self.shape.rows or "parts"
        found = []
        for place, held in (("top", self.top), ("details", self.details)):
            for name in LISTED_AS:
                if name not in held:
                    continue
                rows = _json(held[name], list)
                path = name if place == "top" else f"details.{name}"
                if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows):
                    found.append((path, held, name, rows))
                elif path == self.shape.rows and not _blank(rows) and rows != []:
                    raise _Unread
        if not found:
            return
        if not self.shape.rows and len(found[0][3]) > 1:
            raise _Unread  # several of a kind that has no list
        self.at, rows = found[0][0], found[0][3]
        for path, held, name, more in found:
            if more == rows:
                held.pop(name)
            else:
                self.refuse(path, f"{self.at} and {path} hold two different lists.",
                            f"Send one list, as {self.shape.rows or self.at}.")
        self.rows = [dict(r) for r in rows]

    def together(self) -> dict:
        """The call again, each thing in its one place, and a container that nothing changed as it was sent."""
        out = dict(self.top)
        rows = [r for r in self.rows if r or self.shape.rows]
        if rows:
            path = self.shape.rows or self.at
            if path.startswith("details."):
                self.details[path.partition(".")[2]] = rows
            else:
                out[path] = rows
        if self.details:
            out["details"] = self.details
        for name, shape in (("details", dict), *((n, list) for n in LISTED_AS)):
            if name in out and isinstance(self.sent.get(name), str) and _json(self.sent[name], shape) == out[name]:
                out[name] = self.sent[name]
        return out

    # ---- places

    def places(self):
        yield "top", self.top
        yield "details", self.details
        yield from enumerate(self.rows)

    def path(self, place, name) -> str:
        return name if place == "top" else f"details.{name}" if place == "details" else f"{self.at}[{place}].{name}"

    def homes(self, field) -> list[str]:
        shape = self.shape
        own = [home for home, takes in (("top", shape.top), ("details", (*shape.details, *shape.unlisted)), ("row", shape.row))
               if field in takes and not (home == "top" and field == "kind")]
        return own or [home for home, takes in (("details", self.said_whole), ("row", self.said_set)) if field in takes]

    def said_at(self, place, name) -> tuple | None:
        """(the field, its row, its way) a name says beside the numbers at a place, or None. In details the whole's come
        first; anywhere else a name the kind reads as its own is that."""
        name = key(name)
        if place == "details" and name in self.of_whole:
            return self.of_whole[name]
        found = self.of_set.get(name) or self.of_whole.get(name)
        a_number = _NUMBER_NAMES.get(name, (None,))[0] in {what for what, _ in self.measured}
        if name in self.names or (a_number and not (place == "top" and found and key(found[0]) == name)):
            return None
        return found

    def refuse(self, path, message, fix, code="invalid_field"):
        self.problems.append(rules.error(code, message, fix, field=path))

    def same(self, field, one, other) -> bool:
        if isinstance(one, str) and isinstance(other, str) and one.strip() == other.strip():
            return True
        listed = word(self.kind, field, one)
        if listed is not None:
            return listed == word(self.kind, field, other)
        number = rules.to_float(one)
        return one == other if number is None else number == rules.to_float(other)

    def put(self, place, held: dict, field, value, path):
        """A value into its one place. Another value there already is R4's refusal, and the one there stays."""
        if field not in held or (held[field] is None and not self.edits):
            held[field] = value
        elif not (value is None and not self.edits) and not self.same(field, held[field], value):
            here = self.said.get((place, field), self.path(place, field))
            self.refuse(path, f"{path} and {here} are one thing, sent with two values.",
                        f"Send it once, as {self.path(place, field)}.")
        self.said.setdefault((place, field), path)

    # ---- the four steps

    def read(self) -> dict:
        self.said = {}  # (place, field) -> the path it was sent at
        self._as_answered()
        for place, held in self.places():
            self._names(place, held)
        for place, held in self.places():
            self._numbers(place, held)
        self._units_done()
        if not self.edits:
            self._named_elsewhere()
        self._places()
        if not self.edits:
            self._named_by_the_kind()
            self._counted()
        for place, held in self.places():
            for field in held.keys() & LISTS.get(self.kind, {}).keys():
                if not (place == "top" and field == "kind"):
                    held[field] = word(self.kind, field, held[field]) or held[field]
        if self.kind == "context":
            self._region()
        return self.together()

    def _as_answered(self):
        """What was said of a set or a session under details in its row, as an answer gives it, is said of it; and the rows
        of set_details are read as a list of sets is."""
        for i, row in enumerate(self.rows if self.shape.level else ()):
            inner = _json(row.get("details"), dict)
            if isinstance(inner, dict):
                row.pop("details")
                place, held = (i, row) if self.of_set else ("details", self.details)
                for name, value in inner.items():
                    self.put(place, held, name, value, self.path(i, f"details.{name}"))
        some = _json(self.top.get("set_details"), list) if "set_details" in self.shape.top else None
        if isinstance(some, list) and some and all(isinstance(row, dict) for row in some):
            of_sets = _Call("edit_entry", self.kind, {"sets": some})
            read = of_sets.read()
            self.top["set_details"] = read["sets"]
            for name, value in read.get("details", {}).items():
                self.put("details", self.details, name, value, f"set_details.{name}")
            self.problems += [{**p, **{part: p[part].replace("sets[", "set_details[") for part in ("message", "fix", "field")}}
                              for p in of_sets.problems]

    def _names(self, place, held):
        for name in list(held):
            said = self.said_at(place, name)
            field = said[0] if said else self.names.get(key(name))
            if field is None or field == name or name == "key" or (place == "top" and key(name) == "kind"):
                continue
            if field == "entry_id" and isinstance(place, int) and self.shape.row:
                continue  # an id in a row is the row's own
            if held[name] is None and not (said and self.edits):
                continue  # nothing was sent: an edit's null under another name must not clear a field
            value, path = held.pop(name), self.path(place, name)
            # The call's own kind is there: this one is a field of details. So is a word for the whole's, such as length,
            # whose field a part has too.
            if place == "top" and field == "kind" or said and place != "details" and field in self.said_whole & self.own:
                self.put("details", self.details, field, value, path)
            else:
                self.put(place, held, field, value, path)

    # ---- numbers

    def is_unit(self, name, what) -> bool:
        """Whether a name holds the unit of what is measured, and is no field of the kind's own."""
        return name not in self.fields and key(name) in ("unit", "units", f"{what} unit")

    def _hint(self, place, held, what):
        """((place, name) of a unit sent beside a number, the unit) for what it measures: the number's own place first,
        then, for a row, the call's."""
        near = [(place, held)] + [p for p in (("details", self.details), ("top", self.top)) if p[0] != place]
        for at, there in near:
            for name, value in there.items():
                if self.is_unit(name, what) and isinstance(value, str):
                    unit = _UNIT_OF[what].get(key(value))
                    if unit:
                        return (at, name), unit
        return None, None

    def _numbers(self, place, held):
        self.used = getattr(self, "used", set())
        for name in list(held):
            if said := self.said_at(place, name):
                self._said_number(place, held, name, *said)
                continue
            if name in self.own:
                what, named = UNITS.get(name) or ((name, None) if name in BARE else (None, None))
            else:
                what, named = _NUMBER_NAMES.get(key(name), (None, None))
            if self.kind == "measurement" and name == "value":
                self._measured_value(place, held)
            if what is None or what not in {w for w, _ in self.measured}:
                continue
            hint, beside = self._hint(place, held, what)
            value = held[name]
            number, said, wrong = self._said(what, value, beside)
            units = {u for u in (named, said, beside) if u}
            if {"st", "st_lb"} & units:  # 12 st 4 lb says stones and pounds, so the unit beside it may be either
                agree = {"st", "st_lb", "lb"} if said == "st_lb" else {"st", "st_lb"}
                wrong = wrong or named not in (None, "st") or not units <= agree
                units = {"lb" if said == "st_lb" else "st"}
            if what == "weight" and named is None and number is None and isinstance(value, (str, bool)):
                wrong = wrong or not _blank(value)  # a weight in words, or 12 4: which unit is not said
            if wrong or len(units) > 1:
                self._number_refused(what, self.path(place, name), value)
                continue
            if not units or (number is None and value is not None):
                continue
            field, factor = self._field(what, units.pop())
            if field is None:
                continue
            if value is not None and (factor != 1 or rules.to_float(value) is None):  # else the number stays as sent
                kept = _plain(number * factor)
                if rules.to_float(kept) is None:
                    continue
                value = kept
            if hint:
                self.used.add(hint)
            path = self.path(place, name)
            if field == name:
                held[name] = value
            else:
                held.pop(name)
                self.put(place, held, field, value, path)

    def _said_number(self, place, held, name, field, row, way):
        """An amount said with its unit, in the unit it is kept in, or under the name that takes it as it was said. A name
        that has a unit, with another beside the number, is refused, as every number's is."""
        value = held[name]
        read = _unit_said(value, row, way) if row.kept == shapes.AMOUNT and isinstance(value, str) else None
        if read is None:
            return
        number, size = read
        if size is None:
            held[name] = _plain(number)
            return
        path = self.said.get((place, field), self.path(place, field))
        same = next((one for one in row.ways if not one.zero and Decimal(repr(one.by)) == size), None)
        if (way is not None and way is not same) or (way is None and size != 1 and path.endswith(field)):
            self.refuse(path, f"{path} '{rules.as_sent(value)}' has two units.", "Send it once, in the unit the person said.")
            return
        held.pop(name)
        self.put(place, held, same.name if same else field, _plain(number if same else number * size), path)

    def _said(self, what, value, beside):
        """(the number, the unit in its text or None, whether it is refused here). number None: not one, left as sent.
        Stones and pounds in one text come back as their pounds, with st_lb as the unit."""
        if value is None:
            return None, None, False
        if isinstance(value, str) and what == "weight" and not _blank(value):
            one = _WITH_UNIT.fullmatch(value)  # one number and one unit, such as 12 st or 12.5 stone
            one_unit = one is not None and key(one.group(2)) in _UNIT_OF[what]
            if beside == "st_lb" or (_STONES_SAID.search(value) and not one_unit):
                pounds, refused = rules.read_stones(value)
                return (None, None, True) if refused else (Decimal(str(pounds)), "st_lb", False)
        if isinstance(value, str) and (found := _WITH_UNIT.fullmatch(value)):
            unit = _UNIT_OF[what].get(key(found.group(2)))
            if unit and rules.to_float(found.group(1)) is not None:
                return Decimal(found.group(1)), unit, False
        if rules.to_float(value) is None:
            return None, None, False
        if beside == "st_lb" and what == "weight":  # a number alone is whole stones there
            pounds, refused = rules.read_stones(value)
            return (None, None, True) if refused else (Decimal(str(pounds)), "st_lb", False)
        return Decimal(str(value).strip()), None, False

    def _field(self, what, unit):
        """(the field of this shape for a unit, the factor to it): its own, else the first it turns into exactly."""
        fields = {UNITS[f][1]: f for f in (*self.shape.top, *self.shape.details, *self.shape.row)
                  if f in UNITS and UNITS[f][0] == what}
        if unit in fields:
            return fields[unit], Decimal(1)
        if unit in _EXACT:
            for other, field in fields.items():
                if other in _EXACT:
                    return field, _EXACT[unit][1] / _EXACT[other][1]
        return None, None

    def _number_refused(self, what, path, value):
        shown = rules.as_sent(value)
        if what == "weight":
            self.refuse(path, f"{path} '{shown}' does not read as one weight in one unit.", WEIGHT_FIX)
        else:
            self.refuse(path, f"{path} '{shown}' has two units.", f"Send the {what} once, in the unit the person said.")

    def _measured_value(self, place, held):
        """A measurement's value with its unit in the text: the unit goes in unit, which details has beside value."""
        found = _WITH_UNIT.fullmatch(held["value"]) if isinstance(held["value"], str) else None
        unit = word("measurement", "unit", found.group(2)) if found and "unit" in self.fields else None
        if unit and rules.to_float(found.group(1)) is not None:
            path = self.path(place, "value")
            held["value"] = _plain(Decimal(found.group(1)))
            self.put(place, held, "unit", unit, path)

    def _units_done(self):
        """Each unit that gave a number its unit is read, and goes; one that did not stays, to be refused."""
        for place, held in self.places():
            for at, name in self.used:
                if at == place:
                    held.pop(name, None)

    # ---- a field in the wrong place

    def _places(self):
        for place, held in (("top", self.top), ("details", self.details)):
            shared = {**SHARED.get(self.kind, {}), **(_SAID_ONCE if self.of_set else {})}
            for field in sorted((f for f in held if f in self.fields), key=lambda f: bool(shared.get(f))):
                homes = self.homes(field)
                # key: the wrapper reads it from the call as sent, so a moved one would look kept and hold nothing.
                if place in homes or len(homes) != 1 or field == "key" or (place == "top" and field == "kind"):
                    continue
                if place == "details" and field in self.said_whole:  # its own place, where a part has the same name
                    continue
                if held[field] is None and not (self.edits and homes[0] == "details"):  # one that says it is cleared
                    continue
                path = self.said.get((place, field), self.path(place, field))
                if homes[0] != "row":
                    self.put(homes[0], getattr(self, homes[0]), field, held.pop(field), path)
                elif len(self.rows) > 1 and self._shares(field, shared):
                    self._share(field, held, path)
                elif len(self.rows) > 1:
                    self.refuse(path, f"{path} could be for any of the {len(self.rows)} in {self.at}.",
                                f"Send {field} in each one of {self.shape.rows} it is for.")
                elif self.rows or self.shape.made:
                    self.at = self.at if self.rows else self.shape.rows
                    self.rows = self.rows or [{}]
                    self.put(0, self.rows[0], field, held.pop(field), path)
        for field in {f: None for row in self.rows for f in row
                      if f in self.fields and f not in self.shape.row and f not in self.said_set}:
            homes = self.homes(field)
            holding = [i for i, row in enumerate(self.rows) if row.get(field) is not None]
            if len(homes) != 1 or field == "key" or not holding:
                continue
            path = self.said.get((holding[0], field), self.path(holding[0], field))
            first = self.rows[holding[0]][field]
            if len(holding) < len(self.rows) or not all(self.same(field, row[field], first) for row in self.rows):
                self.refuse(path, f"{field} is for the whole call, and {self.at} do not all carry the same one.",
                            f"Send {self.path(homes[0], field)} once, and what differs in a call of its own.")
                continue
            for row in self.rows:
                row.pop(field)
            self.put(homes[0], getattr(self, homes[0]), field, first, path)

    def _shares(self, field, shared) -> bool:
        """Whether a field said once beside the rows is every row's (SHARED)."""
        if field not in shared:
            return False
        first = self.rows[0]
        return all(name not in self.shape.row or first.get(name) is not None and all(
            self.same(name, row.get(name), first[name]) for row in self.rows) for name in shared[field] or ())

    def _share(self, field, held, path):
        """A shared field into each row. A row with another of its own is R4's refusal, and then no row is given it."""
        for i, row in enumerate(self.rows):
            if row.get(field) is not None and not self.same(field, row[field], held[field]):
                own = self.said.get((i, field), self.path(i, field))
                self.refuse(path, f"{path} is said for all of {self.shape.rows}, and {own} is another.",
                            f"Send {field} in each one of {self.shape.rows}, or once if it is the same for all.")
                return
        value = held.pop(field)
        for row in self.rows:
            if row.get(field) is None:
                row[field] = value

    # ---- what a session's kind and its numbers say

    def _named_elsewhere(self):
        """No place names the lift or the activity, and of all the fields this kind does not take exactly one holds the
        name of one, such as mode run on cardio: that is its name, whatever it was sent as. Never action or proposal,
        which are a yes or a no to a weigh-in or a set that waits."""
        plain = self.kind == "lifts" or self.kind == "cardio" and key(self.sent["kind"]) in _CARDIO_ALONE
        if not plain or any(not _blank(held.get("movement")) for _, held in self.places()):
            return
        found = [(place, held, name) for place, held in self.places() for name, value in held.items()
                 if name not in (*self.fields, "action", "proposal") and isinstance(value, str) and rules.name_key(value) in _NAMED[self.kind]]
        if len(found) == 1:
            [(place, held, name)] = found
            self.put(place, held, "movement", held.pop(name), self.path(place, name))

    def _named_by_the_kind(self):
        """A cardio session with no activity named takes the kind's own word for it, as sent: run, with 5 km, is a run.
        The kind's plain name says none. Whether the word is an activity is the exercise list's to say."""
        if self.kind == "cardio" and len(self.rows) == 1 and self.rows[0] and key(self.sent["kind"]) not in _CARDIO_ALONE:
            if _blank(self.rows[0].get("movement")):
                self.rows[0]["movement"] = self.sent["kind"]

    def _counted(self):
        """With no session named, a lift's set numbers that run 1, 2, 3 in the order sent say only that order: left out.
        Any others could name sets that are already there, and stay to be refused."""
        if self.kind != "lifts" or self.details.get("session_id") is not None:
            return
        lifts = {}
        for row in self.rows:
            lifts.setdefault(rules.name_key(str(row.get("movement"))), []).append(row)
        for sets in lifts.values():
            if [rules.to_float(row.get("set_number")) for row in sets] == list(range(1, len(sets) + 1)):
                for row in sets:
                    row.pop("set_number")

    # ---- a note's body region

    def _region(self):
        """A body region with its side, and one that is no region of the list. The side must be in the note's text, for
        Spotter stores none (R2). What is refused here is left out or read, so nothing refuses it a second time."""
        place, held = ("top", self.top) if self.edits else ("details", self.details)
        said, table = held.get("body_region"), LISTS["context"]["body_region"]
        if not isinstance(said, str) or _blank(said) or key(said) in table:
            return
        path = self.said.get((place, "body_region"), self.path(place, "body_region"))
        words = key(said).split()
        sides = _sides(words)
        dropped = {"left", "right", "both", "side", "sides"} | ({"and"} if {"left", "right"} <= set(words) else set())
        region = table.get(" ".join(w for w in words if w not in dropped)) if sides else None
        if region is None:
            near = difflib.get_close_matches(key(said), list(table), n=1, cutoff=0.85)
            hint = f"If {table[near[0]]} is meant, send body_region {table[near[0]]}. Else l" if near else "L"
            self.refuse(path, f"{path} '{rules.quote(said)}' is not one region Spotter keeps.",
                        f"{hint}eave body_region out, keep the place in text, and send subject body.")
            held.pop("body_region")
            if _blank(held.get("subject")):
                held["subject"] = "body"
            return
        held["body_region"] = region
        text = held.get("text")
        if not isinstance(text, str) or not sides <= _sides(_spoken(text)):
            self.refuse(path, f"{path} '{rules.quote(said)}' has a side that text does not say.",
                        f"Put the side in text, and send body_region {region}.")


# right and left as other words: "right now", "I left the gym". Read as no side, so the most that goes wrong is a
# refusal that asks for the side in text.
_NO_SIDE = {"right": frozenset(("now", "away", "after", "before", "when", "then", "as", "at", "from", "in", "on", "up",
                                "through", "down", "here", "there", "back", "off", "out", "until", "about")),
            "left": frozenset(("the", "a", "an", "my", "it", "them", "for", "off", "out", "over", "work", "home",
                               "early", "to", "at", "with", "him", "her"))}


def _spoken(text: str) -> list[str]:
    """A text's words, less each left or right that is no side."""
    words = re.findall(r"[a-z]+", text.casefold())
    return [w for w, after in zip(words, [*words[1:], ""]) if after not in _NO_SIDE.get(w, ())]


def _sides(words) -> set:
    found = {"left", "right"} & set(words)
    return {"left", "right"} if "both" in words else found


# ---------------------------------------------------------------- tidy

def _kind_of(function: str, said) -> tuple:
    """(the kind word to pass on, the shape it is read by or None). log's own words go on as they were sent: its answer
    and its call row say them."""
    if not isinstance(said, str):
        return said, None
    if key(said) in NOTE_WORDS:
        return "context", "context"
    found = log_shape.resolve_kind(said)
    if function == "log":
        return said, found[0] if found else log_shape.shape_of(said)
    everyday = log_shape.TABLE_WORDS[found[0]] if found and found[0] not in SAVED_TOO else said
    kept = ENTRY_WORDS.get(key(said), everyday)
    return kept, _EDITED.get(kept)


def _tidy_one(function: str, sent: dict) -> tuple[dict, list[dict]]:
    if "kind" not in sent:
        return sent, []
    said, kind = _kind_of(function, sent["kind"])
    sent = {**sent, "kind": said}
    if kind is None or function not in ("log", "edit_entry"):
        return sent, []
    try:
        call = _Call(function, kind, sent)
        return call.read(), call.problems
    except _Unread:
        return sent, []


def nothing(value) -> bool:
    """A value that says nothing: null, false, or an empty text, list or object."""
    return value is None or value is False or (isinstance(value, str | list | dict) and not value)


def _items(arguments: dict):
    """items as a call runs it: a list, an object or a null sent as JSON text is read."""
    return _json(arguments.get("items"), list | dict | None)


def several(arguments) -> bool:
    """Whether a call is one of items: it holds a list of them, or nothing but items. An empty list or a null beside a
    call's own fields is a field left out, as some clients send one. The one rule: whatever reads or runs a call asks here."""
    if not isinstance(arguments, dict) or "items" not in arguments:
        return False
    return not nothing(_items(arguments)) or not any(name not in ("items", "key") for name in arguments)


def _each(arguments: dict, one) -> tuple[dict, list[dict]]:
    """one(item) -> (the item, its problems) for each of a call's items, or for the call itself when it is one entry, with
    no items then. A problem in an item says which."""
    if not several(arguments):
        return one({name: value for name, value in arguments.items() if name != "items"})
    items = _items(arguments)
    if not isinstance(items, list):  # no list of items: what runs the call refuses it
        return arguments, []
    out, problems = [], []
    for i, item in enumerate(items):
        found = []
        if isinstance(item, dict):
            item, found = one(item)
        out.append(item)
        problems += [{**p, "message": f"items[{i}]: {p['message']}", "field": f"items[{i}].{p['field']}", "item": i}
                     for p in found]
    return ({**arguments, "items": out} if out != items else arguments), problems


def details_of(kind) -> tuple | None:
    """The fields of details that log takes for a kind as sent, or None when it names none."""
    found = _kind_of("log", kind)[1]
    return (*LOG[found].details, *LOG[found].unlisted, *log_shape.said_names(LOG[found].level)) if found in LOG else None


def named_otherwise(function: str, call: dict, name) -> bool:
    """Whether a name is another name of a field the call's kind takes, so a null under it can mean that field."""
    kind = _kind_of(function, call.get("kind"))[1] if function in ("log", "edit_entry") else None
    if kind is None:
        return False
    read = _Call(function, kind, {})
    if key(name) in read.names or read.said_at("top", name) is not None:
        return True
    return _NUMBER_NAMES.get(key(name), (None,))[0] in {what for what, _ in read.measured}


def _less_nulls(value, holders, says=frozenset()):
    """A value without the nulls of the objects in it. One of holders sent as JSON text is read when it holds a null. says:
    the names, by key, whose null says something there."""
    if isinstance(value, dict):
        return {name: _held(name, one, holders, says) for name, one in value.items() if one is not None or key(name) in says}
    return [_less_nulls(one, holders, says) for one in value] if isinstance(value, list) else value


def _held(name, value, holders, says=frozenset()):
    """A field's value without the nulls in it (_less_nulls). A field that is not one of holders and holds nulls alone is
    left as sent: Spotter does not know what it says, and emptied it would pass for one that says nothing."""
    read = _json(value, list | dict) if name in holders else value
    kept = _less_nulls(read, holders, says)
    return value if kept == read or (name not in holders and nothing(kept)) else kept


def _things(function: str, said):
    """thing(name): what a name in an edit of this kind says: its field, or what its number measures, so distance and
    distance_km are one thing. (thing, the kind's own fields), or the names as they are and None for any other call."""
    kind = _kind_of(function, said)[1] if function == "edit_entry" else None
    if kind is None:
        return (lambda name: name), None
    read = _Call(function, kind, {})

    def thing(name):
        said = read.said_at("top", name)
        if said is not None:
            return said[1].name
        field = name if name in read.fields else read.names.get(key(name))
        if field is not None:
            return UNITS[field][0] if field in UNITS else field
        what = _NUMBER_NAMES.get(key(name), (None,))[0]
        return what if what in {w for w, _ in read.measured} else name

    return thing, read.fields


def without_nulls(function: str, sent: dict, clears, holders=()) -> dict:
    """A call without the fields sent as null: some clients send every field a function publishes, null where the person
    said nothing, so a null is a field not sent, at the top, in an item and at any depth. One null says something: that
    of a field that a null clears (clears(kind) names them), under any name of it. It stays, once, and only while the
    kind has such a field and nothing else in the call gives the same thing a value. holders: the fields that hold a
    list or an object, which may come as JSON text. In an edit a null under the name of something said of a set, in its
    list, or of the whole, in details, says that it is cleared, and stays. sent is never changed."""
    def one(call):
        said = sent.get("kind") if _blank(call.get("kind")) else call["kind"]  # an item's may be said once beside them
        thing, fields = _things(function, said)
        clearing = {thing(name) for name in clears(said) if fields is None or name in fields}
        given = {thing(name) for name, value in call.items() if value is not None and name != "kind"}
        kept = {}
        for name in sorted((n for n, value in call.items() if value is None), key=lambda n: n not in (fields or ())):
            if thing(name) in clearing - given:
                kept.setdefault(thing(name), name)
        level = EDIT[kind].level if (kind := _kind_of(function, said)[1] if function == "edit_entry" else None) else None
        whole = frozenset(_by_level(level))
        of_a_set = SAID_OF_A_SET if kind == "lifts" else frozenset()
        return {name: value if value is None else _held(name, value, holders, whole if name == "details" else of_a_set)
                for name, value in call.items()
                if value is not None or name in kept.values()}

    if function not in READ_BY or not several(sent):
        return one(sent)
    items = _items(sent)
    out = _less_nulls(sent, holders)
    if isinstance(items, list):
        out["items"] = [one(item) if isinstance(item, dict) else item for item in items]
    return out


READ_BY = ("log", "edit_entry", "restore_entry", "delete_entry")
# What may be said once beside items for all of them. Never notes: what the person said of one entry is not every one's.
BESIDE = {"log": ("kind", "date"), "edit_entry": ("kind", "date"), "restore_entry": ("kind",)}


def _agrees(function: str, field: str, own, beside) -> bool:
    """Whether an item says nothing else than what is said beside the items: the same day as written, the same kind, or
    a word that says more of it (waist under measurement)."""
    if _blank(own) or own == beside:
        return True
    if not isinstance(own, str) or not isinstance(beside, str):
        return False
    if key(own) == key(beside):
        return True
    if field != "kind":
        return False
    if function != "log":
        return _kind_of(function, own)[0] == _kind_of(function, beside)[0]
    one, all_of = log_shape.resolve_kind(own), log_shape.resolve_kind(beside)
    if one is None or all_of is None or one[0] != all_of[0]:
        return False
    plain = (key(all_of[0]), key(log_shape.TABLE_WORDS[all_of[0]]))  # says the kind and no more
    return key(beside) in plain or (one == all_of and one[0] != "cardio")  # run and walk are one kind, and differ


def _share_out(function: str, arguments: dict) -> dict:
    """A call of items with what is said once beside them put in each (BESIDE). Where an item says another, it stays
    beside them, and the call is refused. A note takes a call of its own, so nothing is shared under its kind."""
    items = _items(arguments) if several(arguments) else None
    if not isinstance(items, list) or key(arguments.get("kind")) in NOTE_WORDS:
        return arguments
    out, inside = dict(arguments), [item for item in items if isinstance(item, dict)]
    for field in BESIDE.get(function, ()):
        said = out.get(field)
        if nothing(said) or _blank(said) or not inside or not all(_agrees(function, field, item.get(field), said) for item in inside):
            continue
        out.pop(field)
        for item in inside:
            if _blank(item.get(field)):
                item[field] = said
        out["items"] = items
    return out


def tidy(function: str, sent: dict) -> Tidied:
    """A call as sent, in Spotter's own names, places and words. See the module notes. sent is never changed."""
    if function not in READ_BY or not isinstance(sent, dict):
        return Tidied(sent)
    arguments, problems = _each(_share_out(function, copy.deepcopy(sent)), lambda one: _tidy_one(function, one))
    return Tidied(arguments, tuple(problems))


# ---------------------------------------------------------------- fill

def _day(function: str, field: str, held: dict, path: str, person: Person) -> list[dict]:
    value = held.get(field)
    if not isinstance(value, str) or _blank(value) or rules.to_date(value) is not None:
        return []
    day = rules.said_date(value, person.today)
    if day is not None:
        held[field] = day.isoformat()
        return []
    if (function, field) == _CURSOR:
        return []
    weekday = rules.WEEKDAYS[person.today.weekday()].title()
    return [rules.error("invalid_date", f"{path} '{rules.quote(value)}' does not say one day.",
                        f"Today is {weekday} {person.today.isoformat()} for the person. Send the day as YYYY-MM-DD, or "
                        "say today, yesterday, 3 days ago, or a weekday other than today's.", field=path)]


def _fill_days(function: str, arguments: dict, person: Person) -> list[dict]:
    problems = []
    for path in DAYS.get(function, ()):
        outer, _, inner = path.partition("[].")
        if not inner:
            problems += _day(function, outer, arguments, outer, person)
            continue
        rows = _json(arguments.get(outer), list)
        if isinstance(rows, list):
            rows = [dict(r) if isinstance(r, dict) else r for r in rows]
            for i, row in enumerate(rows):
                if isinstance(row, dict):
                    problems += _day(function, inner, row, f"{outer}[{i}].{inner}", person)
            if rows != _json(arguments[outer], list):
                arguments[outer] = rows
    return problems


def _fill_units(call: _Call, person: Person):
    """A bare weight or distance in the unit the person set. Beside another of the same thing the two must agree."""
    for place, held in call.places():
        for bare, setting in BARE.items():
            takes = call.shape.row if isinstance(place, int) else getattr(call.shape, place)
            value = held.get(bare)
            if bare not in held or bare not in takes or (value is not None and rules.to_float(value) is None):
                continue
            near = {**call.top, **call.details, **held}
            if any(call.is_unit(name, bare) for name in near):
                continue  # a unit is there that Spotter does not know: the person's own would be a guess
            field = next(f for f in takes if UNITS.get(f) == (bare, getattr(person, setting)))
            others = [f for f in held if f != bare and UNITS.get(f, ("",))[0] == bare and held[f] is not None]
            if any(f != field or not call.same(f, held[f], value) for f in others):
                path = call.path(place, bare)
                call.refuse(path, f"{path} and {call.path(place, others[0])} are one thing, sent twice.",
                            f"Send the {bare} once, in the unit the person said.")
                continue
            held.pop(bare)
            held[field] = held.get(field) if others else value


_HOUR = re.compile(r"[0-2][0-9]:[0-5][0-9](?::[0-5][0-9])?")


def _fill_clock(call: _Call, person: Person):
    """A time of day alone, such as 18:00, is of the entry's day, and an end is the first such time after its start."""
    day = rules.to_date(call.top.get("date")) or person.today
    for _, held in call.places():
        for name in ("occurred_at", log_shape.END):
            said = held.get(name)
            if name not in call.fields or not isinstance(said, str) or not _HOUR.fullmatch(said.strip()):
                continue
            on, start = day, rules.local_instant(held.get("occurred_at"), person.zone) if name == log_shape.END else None
            if start is not None:
                on = start.astimezone(person.zone).date()
                last = rules.local_instant(f"{on.isoformat()}T{said.strip()}", person.zone)
                if last is not None and last <= start and on < date.max:
                    on += timedelta(days=1)
            held[name] = f"{on.isoformat()}T{said.strip()}"


def _fill_instant(call: _Call, person: Person, name: str = "occurred_at"):
    for place, held in call.places():
        said = held.get(name)
        if name not in call.fields or not isinstance(said, str):
            continue
        try:
            naive = datetime.fromisoformat(said.strip()).tzinfo is None and len(said.strip()) > 10
        except ValueError:
            continue
        if not naive:
            continue
        at = rules.local_instant(said, person.zone)
        if at is not None:
            held[name] = at.isoformat()
            continue
        path = call.path(place, name)
        call.refuse(path, f"{path} '{rules.quote(said)}' is not one moment on the person's clock: the clock "
                    "changed then.",
                    "Send the time with its offset, such as 2026-10-25T01:30:00+01:00.")


def _fill_one(function: str, arguments: dict, person: Person) -> tuple[dict, list[dict]]:
    arguments = dict(arguments)
    problems = _fill_days(function, arguments, person)
    kind = _kind_of(function, arguments.get("kind"))[1] if function in ("log", "edit_entry") else None
    if kind is None or kind == "context":
        return arguments, problems
    try:
        call = _Call(function, kind, arguments)
    except _Unread:
        return arguments, problems
    _fill_units(call, person)
    _fill_clock(call, person)
    _fill_instant(call, person)
    _fill_instant(call, person, log_shape.END)
    return call.together(), problems + call.problems


def fill(function: str, arguments: dict, person: Person) -> tuple[dict, dict | None]:
    """A tidied call with what the account gives it, and one refusal of everything that does not read, or None."""
    if not isinstance(arguments, dict) or function not in DAYS:
        return arguments, None
    out, problems = _each(copy.deepcopy(arguments), lambda one: _fill_one(function, one, person))
    return out, rules.combine(problems)

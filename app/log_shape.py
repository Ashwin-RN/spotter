"""log's shape (contract docs/contracts/log-and-guide.md): the kinds one log call takes, the words it reads for each,
and route, which turns a log call into a call of the kind's own function, in that function's own shape.

A kind is open text that Spotter checks (OPEN_WORDS, MEASURE_WORDS), never a list in a schema. The numbers lifts and
cardio share go in parts, one part a set or the one cardio session (mcp_schemas.LogPartIn); a kind's own fields go in
details; date, notes, allow_repeat and key go at the top. route gives the kind, its function's name (a key of
mcp_schemas.LOG_ARGUMENTS) and the arguments in that function's own shape, so the kind's argument model, its step and
its service judge them. route refuses only what the shape itself makes wrong:
a field in the wrong place, a key the kind does not take, the part counts, a time or a distance it cannot convert, and
before all of them an action with no proposal (answers_nothing).

A time goes as time_s or minutes and a distance as distance_m, distance_km or distance_mi, as the person said it
(decision 51). route converts each to the kind's own column: a lift's time_s and distance_m, a cardio session's
minutes and distance_km. A cardio distance_mi goes on as log_cardio takes it, and its service converts it.

said_as_sent says a kind's own refusal in the names log was sent: a set's exercise as movement, "Set 3" as parts[2],
kg as details.kg, "Entry 2" as details.entries[1], and one of the five functions' names as log. A range refusal of a
time or a distance route converted names the field and the value as sent (out_of_range).

convert_item is the same forms for an item another function holds in a kind's numbers, such as a routine's lift or
cardio item (routines-and-programs.md, the note of 2026-11-22): the place passed in names the item in each refusal,
such as "Lift 2", so the whole-second rule, the two-forms refusal and the as-sent wording of a converted number's
range refusal are log's own. A place is a part's index for log, or such a name; log's own texts never change.

It imports only app.mcp_schemas and app.rules from the app: the judge and the call log read it, so it never loads
app.main, app.mcp_server or app.calllog. It reads the five's argument models and words, never a registered function.
"""

import dataclasses
import difflib
import json
import math
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from app import details as said_details, rules, shapes
from app.mcp_schemas import (
    LOG_ARGUMENTS, NEAR_CUTOFF, NEAR_MISSES, PART_DISTANCE_KM_DESCRIPTION, PART_DISTANCE_M_DESCRIPTION,
    PART_DISTANCE_MI_DESCRIPTION, PART_MINUTES_DESCRIPTION, PART_MOVEMENT_DESCRIPTION, PART_TIME_S_DESCRIPTION, RESULTS,
    FoodEntryIn, LogPartIn,
)

# ---------------------------------------------------------------- the kinds and their words

# The kind each of the five log functions records, in the order guide lists them.
KIND_FUNCTIONS = {"lifts": "log_lifts", "bodyweight": "log_bodyweight", "measurement": "log_measurement",
                  "food": "log_food", "cardio": "log_cardio"}
KINDS = tuple(KIND_FUNCTIONS)
LOG_FUNCTIONS = tuple(KIND_FUNCTIONS.values())
# log takes one kind more for each shape of app/shapes.py that has a kind: the shape's own name, with these fields in
# details. The kinds of a shape and their words are data of shapes.py, checked by its service; this module names only a
# shape's fields, so one more kind of a shape changes nothing here.
SHAPE_DETAILS = {"day": ("about", "state"), "event": ("about", "word", "until"),
                 "number": ("about", "word", "value", "unit", "moment", "method")}
# And a climb, and what a person took or did, each by its own name. None of these has a function of the five: each has a step of its
# own (mcp_server.STEPS).
STEP_DETAILS = {**SHAPE_DETAILS, "climb": ("scale", "grade", "attempts", "completed"),
                "taken": ("name", "count", "form", "holds", "per"), "thing": ("name", "follow", "unit"),
                "exercise": ("name", "main", "also", "from")}
# What a kind says of a field in details that is none of its own, in place of the ones it takes: where that goes. (message, fix)
STEP_ELSEWHERE = {"thing": ("thing takes no amount: it only starts or stops tracking one.",
                            "Nothing was saved. To log one they had: kind taken, details: {name: sauna, count: 1}."),
                  "exercise": ("exercise takes only which muscles a lift of theirs works.",
                               "Nothing was saved. To log what they did: kind lifts or cardio, with parts.")}
STEP_WORDS = {**{kind: kind for kind in STEP_DETAILS}, "climbs": "climb", "climbing": "climb", "bouldering": "climb",
              "supplement": "taken", "supplements": "taken"}
FOLDED_KINDS = (*KINDS, *STEP_DETAILS)

# The word each kind's entries carry in Spotter's own answers and in edit_entry, delete_entry and restore_entry
# (decision 52): log's five words map to these, and every other word goes on as it was sent.
TABLE_WORDS = {"lifts": "lift_session", "bodyweight": "bodyweight", "measurement": "measurement",
               "food": "food_entry", "cardio": "cardio_entry"}


def table_word(kind: Any) -> Any:
    """The table word for one of log's five kind words, exactly as written; any other value as it was sent."""
    return TABLE_WORDS.get(kind, kind) if isinstance(kind, str) else kind


SET = "set"  # the level of one part of a lift (shapes.LEVELS)


def level_of(kind: Any) -> str | None:
    """The level of shapes.LEVELS a kind's whole entry is, by log's word or by the table's, or None for a kind of which
    nothing can be said beside its numbers."""
    level = table_word(kind)
    return level if isinstance(level, str) and level in shapes.LEVELS and level != SET else None


def fold(word: str) -> str:
    """A kind word as the checks read it: lower case, _ and - as spaces, one space between words."""
    return " ".join(word.casefold().replace("_", " ").replace("-", " ").split())


# The words open text takes for each kind, after fold(): the kind itself and the plain words for it.
OPEN_WORDS = {
    "lifts": "lifts", "lift": "lifts", "lifting": "lifts", "weights": "lifts", "weight training": "lifts",
    "strength": "lifts", "gym": "lifts", "sets": "lifts", "workout": "lifts",
    "bodyweight": "bodyweight", "body weight": "bodyweight", "weight": "bodyweight", "weigh in": "bodyweight",
    "weighin": "bodyweight", "scale": "bodyweight",
    "measurement": "measurement", "measurements": "measurement", "body measurement": "measurement",
    "food": "food", "meal": "food", "meals": "food", "eating": "food", "nutrition": "food", "diet": "food",
    "cardio": "cardio", "run": "cardio", "running": "cardio", "walk": "cardio", "walking": "cardio",
    "cycling": "cardio", "ride": "cardio", "swim": "cardio", "swimming": "cardio", "rowing": "cardio",
    "treadmill": "cardio",
    # The words Spotter's own log answers give in kind, where the answer's word is not the kind's own (decision 44).
    "lift session": "lifts", "food entry": "food", "cardio entry": "cardio",
}
# A measurement's own word as the kind: the measurement it names, which route fills in as details.kind.
MEASURE_WORDS = {**{fold(k): k for k in rules.MEASUREMENTS}, "sleep": "sleep_hours",
                 "resting heart rate": "resting_hr", "heart rate": "resting_hr", "pulse": "resting_hr",
                 "water": "water_ml"}
KIND_WORDS = (*OPEN_WORDS, *MEASURE_WORDS)


def resolve_kind(word: Any) -> tuple[str, str | None] | None:
    """(the kind, the measurement a measurement's own word names, else None) for a kind word, or None when Spotter
    logs no such kind."""
    if not isinstance(word, str):
        return None
    folded = fold(word)
    if folded in OPEN_WORDS:
        return OPEN_WORDS[folded], None
    if folded in MEASURE_WORDS:
        return "measurement", MEASURE_WORDS[folded]
    return None


def closest_word(word: Any) -> str | None:
    """The kind word nearest to one Spotter does not take, by spelling, or None."""
    shown = word if isinstance(word, str) else _json(word)
    near = difflib.get_close_matches(fold(shown), list(KIND_WORDS), n=1, cutoff=0.6)
    return near[0] if near else None


def note_word(word: Any) -> str:
    """The kind word as the call row may keep it: one of Spotter's own words, folded, with _ between words; any other
    word is "other". The free text sent is never kept."""
    if isinstance(word, str) and fold(word) in KIND_WORDS:
        return fold(word).replace(" ", "_")
    return "other"


def shape_of(word: Any) -> str | None:
    """The kind of STEP_DETAILS a kind word names, or None."""
    return STEP_WORDS.get(fold(word)) if isinstance(word, str) else None


# ---------------------------------------------------------------- the fields

PART_FIELDS = tuple(f for f in LogPartIn.model_fields if f != "set_number")  # movement, weight_kg, weight_lb, reps, time_s, distance_m, exact, ...
# A part's fields each kind's function takes as they are, and the field each one is in that function.
PART_MAP = {"lifts": {"movement": "exercise", "weight_kg": "weight_kg", "weight_lb": "weight_lb", "reps": "reps",
                      "time_s": "time_s", "distance_m": "distance_m", "exact": "exact", "set_number": "set_number"},
            "cardio": {"movement": "exercise", "minutes": "minutes", "distance_km": "distance_km",
                       "distance_mi": "distance_mi"}}
# The other forms of a time or a distance each kind takes, and the column route converts each to (decision 51).
CONVERTED = {"lifts": {"minutes": "time_s", "distance_km": "distance_m", "distance_mi": "distance_m"},
             "cardio": {"time_s": "minutes", "distance_m": "distance_km"}}
# Every part field a kind takes, in LogPartIn's order. A cardio part takes no weight, reps or exact.
PART_TAKES = {kind: tuple(f for f in PART_FIELDS if f in PART_MAP[kind] or f in CONVERTED[kind]) for kind in PART_MAP}
FORMS = (("time_s", "minutes"), ("distance_m", "distance_km", "distance_mi"))  # the forms of one number
TOP_FIELDS = ("date", "notes", "allow_repeat", "key")
NOTES_KINDS = ("lifts", "cardio")  # the kinds whose own argument model holds notes; with_entry_notes gives the rest theirs
LOG_FIELDS = ("kind", "parts", "details", *TOP_FIELDS)
DETAIL_FIELDS = {"lifts": ("new_session",),
                 "cardio": ("incline_pct", "speed_kmh", "speed_mph", "avg_hr", "machine_kcal"),
                 "bodyweight": ("kg", "lb"), "food": ("entries",), "measurement": ("kind", "value")}
# What a kind takes in details beside them, which a refusal's list of its fields does not name.
MORE_DETAILS = {"lifts": ("session_id", "own", "action", "proposal"), "cardio": ("occurred_at", "own"),
                "bodyweight": ("intent", "weight", "mode", "action", "proposal", "occurred_at"),
                "measurement": ("mode", "unit", "occurred_at")}
OWN_KINDS = ("lifts", "cardio")  # the kinds whose details.own keeps a name as the person's own exercise
# As exercises_own.sent_names reads it, and a person's own word for one on the list: {"name": ..., "is": ...} (own_words).
OWN_WORD = {"name": "Their word.", "is": "The listed name."}
OWN_TYPES = [{"type": "string"}, {"type": "array", "items": {"type": "string"}}, {
    "type": "object", "properties": {name: {"type": "string", "description": words} for name, words in OWN_WORD.items()}}]
# A workout's start and end: route makes its minutes of the two. guide names them, and log's schema leaves them to it.
END = "end"
UNLISTED = {"lifts": ("occurred_at", END)}
LIFT_ANSWER = ("action", "proposal")  # the person's answer to a set that waits (services/slips.py): sent with no parts
NO_UNIT = ("weight", "distance")  # a number with no unit in its field's name: reading gives it one before route
KNOWN_DETAILS = frozenset(f for fields in DETAIL_FIELDS.values() for f in fields)  # any kind's own detail field

# Decision 51's conversions, in exact decimals, by (the form sent, the kind's column): a mile in km is rules' own.
_MILE_KM = Decimal(repr(rules.OTHER_FIELDS["distance_mi"][1]))
_CONVERSIONS = {("minutes", "time_s"): lambda n: n * 60, ("distance_km", "distance_m"): lambda n: n * 1000,
                ("distance_mi", "distance_m"): lambda n: n * _MILE_KM * 1000,
                ("time_s", "minutes"): lambda n: n / 60, ("distance_m", "distance_km"): lambda n: n / 1000}
# The same, back: a number in the kind's column in the form sent.
_BACK = {("minutes", "time_s"): lambda n: n / 60, ("distance_km", "distance_m"): lambda n: n / 1000,
         ("distance_mi", "distance_m"): lambda n: n / (_MILE_KM * 1000),
         ("time_s", "minutes"): lambda n: n * 60, ("distance_m", "distance_km"): lambda n: n * 1000}
# Each form's unit and what it measures, in a refusal's words.
UNIT_WORDS = {"time_s": ("seconds", "time"), "minutes": ("minutes", "time"), "distance_m": ("metres", "distance"),
              "distance_km": ("km", "distance"), "distance_mi": ("mi", "distance")}

# ---------------------------------------------------------------- log's words (model-read)

LOG_DESCRIPTION = (
    "Records one entry of a kind: lifts, bodyweight, measurement, food or cardio. Lifts and cardio send their "
    "numbers in parts. A kind's own fields go in details, as guide gives them for that kind. A message about "
    "several kinds takes one call for each, and each measurement its own call. Returns what the kind's own log "
    "returns."
)
LOG_KIND_DESCRIPTION = (
    "What is logged, in a word: lifts, bodyweight, measurement, food or cardio, or a measurement's own word, such as "
    "waist, sleep, steps, resting heart rate or water. guide with topic write_log names every kind."
)
LOG_REPEAT_DESCRIPTION = (
    "true logs it even when it matches an entry of that kind from the last 10 minutes. Send it only when the "
    "person confirms it was a separate entry. Lifts need none: every call adds its sets."
)
# A part's words by field, as LogPartIn carries them: the five of a time or a distance are written once, in
# mcp_schemas beside the model, and read back here under the same names.
PART_DESCRIPTIONS = {name: field.description for name, field in LogPartIn.model_fields.items()}
SHARED_PART_DESCRIPTIONS = {"time_s": PART_TIME_S_DESCRIPTION, "minutes": PART_MINUTES_DESCRIPTION,
                            "distance_m": PART_DISTANCE_M_DESCRIPTION, "distance_km": PART_DISTANCE_KM_DESCRIPTION,
                            "distance_mi": PART_DISTANCE_MI_DESCRIPTION}
MOVEMENT_DESCRIPTION = PART_MOVEMENT_DESCRIPTION


# ---------------------------------------------------------------- what route gives

@dataclasses.dataclass(frozen=True)
class Routed:
    """One log call, routed. kind is one of KINDS, one of STEP_DETAILS (whose function is None), or None when the
    word resolved to none. function is the kind's function, a key of LOG_ARGUMENTS. arguments are in that function's own
    shape, or None with a refusal. refusal is Spotter's answer for what the shape makes wrong, every problem at once, or
    None. word is the kind word as the call row may keep it (note_word). converted holds each time or distance route converted, as (the part's index, the
    field sent, the value sent, the kind's column), so said_as_sent can say a refusal of it as sent."""
    kind: str | None
    function: str | None
    arguments: dict | None
    refusal: dict | None
    word: str
    converted: tuple = ()

    @property
    def model(self):
        """The kind's argument model, or None when no kind resolved."""
        return LOG_ARGUMENTS[self.function] if self.function else None

    @property
    def result(self):
        """The kind's result model, or None when no kind resolved."""
        return RESULTS[self.function] if self.function else None


def _json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return repr(value)


def _shown(value: Any) -> str:
    """A refused value as JSON writes it, cut, in single quotes when it is text."""
    if isinstance(value, str):
        return f"'{rules.quote(value)}'"
    return rules.quote(_json(value))


def key_shown(key: Any) -> str:
    """A key as a message names it: a control or format character as its escape, cut. The same as mcp_server's own
    key_shown, which this module does not import."""
    text = str(key)
    return rules.quote("".join(repr(ch)[1:-1] if unicodedata.category(ch)[0] == "C" else ch for ch in text))


def _error(code: str, message: str, fix: str, field: str) -> dict:
    return rules.error(code, message, fix, field=field)


def _words(kind: str) -> str:
    return ", ".join(PART_TAKES[kind])


def _own(kind: str) -> str:
    return ", ".join(DETAIL_FIELDS[kind])


def _near(kind: str, row: str, key: Any, taken) -> str:
    """The sentence after an unknown key's fix: the kind's own near-miss row (mcp_schemas.NEAR_MISSES), else the
    nearest field the kind takes by spelling, said as sent."""
    if not isinstance(key, str):
        return ""
    sentence = NEAR_MISSES.get(row, {}).get(key)
    if not sentence:
        close = difflib.get_close_matches(key, list(taken), n=1, cutoff=NEAR_CUTOFF) if len(key) <= rules.NAME_MAX else []
        sentence = f"The nearest field is {close[0]}." if close else ""
    return " " + said(sentence, kind) if sentence else ""


def _part_problem(kind: str, i: int, key: Any) -> dict | None:
    """A part's key the kind does not take there, or None."""
    at = f"parts[{i}].{key_shown(key)}"
    if key in PART_TAKES[kind] or key in PART_MAP[kind]:
        return None
    if key in PART_FIELDS:  # another kind's part field: only a cardio part reaches here
        other = next(k for k in PART_MAP if k != kind)
        return _error("invalid_field", f"{at}: a {kind} part takes no {key}.",
                      f"A {kind} part takes: {_words(kind)}. {key} is a {other} part's field. To log {other}, send "
                      f"kind {other}.", at)
    if key == "exercise":
        return _error("invalid_field", f"{at}: a part names its lift or activity in movement.",
                      f"Send it as parts[{i}].movement.", at)
    if key in DETAIL_FIELDS[kind]:
        return _error("invalid_field", f"{at}: {key} goes in details.", f"Send it as details.{key}.", at)
    if key in TOP_FIELDS:
        return _error("invalid_field", f"{at}: {key} goes at the top of write_log, beside kind.",
                      f"Send {key} at the top of write_log, not in a part.", at)
    row = "set" if kind == "lifts" else KIND_FUNCTIONS[kind]
    return _error("invalid_field", f"parts[{i}]: '{key_shown(key)}' is not a field of a {kind} part.",
                  f"A {kind} part takes: {_words(kind)}." + _near(kind, row, key, PART_TAKES[kind]), at)


def folded_details(kind: str) -> tuple:
    """Every field of a kind's details, for app/reading.py: route's own, and the weight of a weigh-in with no unit in
    its name."""
    return STEP_DETAILS[kind] if kind in STEP_DETAILS else (*DETAIL_FIELDS[kind], *MORE_DETAILS.get(kind, ()))


def folded_row(kind: str) -> tuple:
    """The same for one of the kind's list: a set, the one cardio session or a food entry; () for a kind with none."""
    return {"lifts": (*PART_TAKES["lifts"], "set_number", "weight"), "cardio": (*PART_TAKES["cardio"], "distance"),
            "food": (*FoodEntryIn.model_fields, "notes")}.get(kind, ())


def said_names(level: str | None) -> tuple:
    """Every name something said of a level is sent by, once read: each detail's own, and each of its ways'."""
    return tuple(dict.fromkeys(way.name if way else row.name for row, way in shapes.detail_names(level).values())) if level else ()


def _apart(level: str | None, sent: dict, own) -> tuple[dict, dict]:
    """(what sent says of a level beside its numbers, the rest): a name the kind itself takes there is its own."""
    names = shapes.detail_names(level) if level else {}
    said = {name: value for name, value in sent.items() if name not in own and shapes.key(name) in names}
    return said, {name: value for name, value in sent.items() if name not in said}


def _checked(level: str | None, said: dict, place: str, entry: dict | None = None) -> tuple[dict, list[dict]]:
    """(what was said, as details.check gives it, less what says nothing; its problems, each with its place). A blank text
    clears a detail in an edit. In a log there is none to clear, so it is refused, as in every other field."""
    if not said:
        return {}, []
    found, err = said_details.check(level, said, entry, where=place)
    problems = err.get("errors", [err]) if err else []
    problems += [rules.error("invalid_field", f"{place}: {name} is empty.", f"Give {name} a value, or leave it out.")
                 for name, value in said.items() if isinstance(value, str) and not value.strip()]
    if problems:
        return {}, [{**one, "field": place} for one in problems]
    return {name: value for name, value in found.items() if value is not None}, []


def _lasted(details: dict, said: dict) -> list[dict]:
    """A workout's end, in place of its minutes: the time from its start, worked out here. Its problems."""
    end, at = details.pop(END, None), f"details.{END}"
    if end is None:
        return []
    start = details.get("occurred_at")
    if start is None:
        return [_error("missing_field", f"{at} needs the time it started.", "Send details.occurred_at too.", at)]
    try:
        minutes = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60
    except (TypeError, ValueError):
        return [_error("invalid_date", f"{at} {_shown(end)} and the start {_shown(start)} are not two times of a day.",
                       "Send each as a date and a time, such as 2026-12-20T19:10.", at)]
    if minutes <= 0:
        return [_error("invalid_date", f"{at} is not after the start.", "Send the times as the person said them.", at)]
    if said.get("minutes") is not None and rules.to_float(said["minutes"]) != minutes:
        return [_error("invalid_field", f"details.minutes and {at} do not agree: from the start to the end is "
                                        f"{rules.as_sent(minutes)} minutes.", "Send one of the two.", at)]
    said["minutes"] = minutes
    return []


def answers_nothing(sent: dict, at: str = "action") -> dict | None:
    """The refusal of an action sent with no proposal, or None. An action is the person's yes or no to a question that
    waits, and the proposal says to which, so by itself it answers none, whatever it holds and whatever came beside it. Asked
    before any other check, for every kind that takes one: a new entry sent with an action is told what to leave out, and
    never that a question has ended. at: the field as the caller sent it."""
    action, proposal = (sent.get(name) not in (None, "") for name in ("action", "proposal"))
    if proposal or not action:
        return None
    return _error("invalid_confirmation", f"{at} answers a question that waits, and no proposal came with it.",
                  f"For a new entry, leave {at} out and send the rest again. To answer a question, send only {at}, confirm "
                  "or cancel, with its proposal and a key.", at)


def action_alone(kind: str, details: dict) -> dict | None:
    """answers_nothing of the details log was sent for a kind that takes an action, or None."""
    return answers_nothing(details, "details.action") if "action" in folded_details(kind) else None


def _detail_problem(kind: str, key: Any) -> dict | None:
    """A details key the kind does not take, or None."""
    at = f"details.{key_shown(key)}"
    if key in (*folded_details(kind), *UNLISTED.get(kind, ())) and key not in NO_UNIT:
        return None
    takes = PART_TAKES.get(kind, ())
    if takes and (key in takes or key in ("exercise", "sets")):
        if kind == "lifts":
            fix = f"Send it in parts, one part a set: {_words(kind)}."
        else:
            fix = f"Send it as parts[0].{'movement' if key == 'exercise' else key}."
        return _error("invalid_field", f"{at}: {'sets go' if key == 'sets' else key + ' goes'} in a part.", fix, at)
    if key in TOP_FIELDS:
        return _error("invalid_field", f"{at}: {key} goes at the top of write_log, beside kind.",
                      f"Send {key} at the top of write_log, not in details.", at)
    return _error("invalid_field", f"'{at}' is not a field {kind} takes in details.",
                  f"In details, {kind} takes: {_own(kind)}. guide with topic {kind} gives each."
                  + _near(kind, KIND_FUNCTIONS[kind], key, (*DETAIL_FIELDS[kind], *takes)), at)


def _number(value: Any) -> Decimal | None:
    """A number as the published Number reads one (rules.to_float): a JSON number or number text, never a bool."""
    number = rules.to_float(value)
    if number is None:
        return None
    try:
        return Decimal(repr(number))
    except InvalidOperation:
        return None


def _plain(number: Decimal) -> int | float:
    """A converted number as JSON writes it: a whole one with no point."""
    return int(number) if number == number.to_integral_value() else float(number)


def _listed(fields, last: str) -> str:
    fields = list(fields)
    return fields[0] if len(fields) == 1 else f"{', '.join(fields[:-1])} {last} {fields[-1]}"


def _named(place: Any) -> bool:
    """Whether a place is an item's name, such as "Lift 2" (convert_item), rather than a log part's index."""
    return isinstance(place, str)


def _at_error(place: Any, code: str, message: str, fix: str, field: str) -> dict:
    """A refusal at a place: a log part's names its field, as every refusal of log's shape does; an item's has none,
    as the refusals of the function that holds it have none."""
    return rules.error(code, message, fix) if _named(place) else _error(code, message, fix, field)


def _convert(kind: str, i: Any, part: dict, row: dict, converted: list) -> list[dict]:
    """The forms of decision 51 in one part: two forms of one number refused when either is converted; each form the
    kind does not keep converted into row, in its own column, and noted in converted as (i, the field sent, the value
    sent, the column). A converted number too large for any number Spotter reads is refused here, in the kind's own
    range as said_as_sent says it. i is the part's index, or an item's place (convert_item), which each refusal names
    instead: "Lift 2: minutes 0.505 is not a whole number of seconds." Returns the problems."""
    problems = []
    named = _named(i)
    head = i if named else f"parts[{i}]"
    for forms in FORMS:
        sent = [f for f in forms if f in PART_TAKES[kind] and part.get(f) is not None]
        if len(sent) > 1 and any(f in CONVERTED[kind] for f in sent):
            what = "time" if forms[0] == "time_s" else "distance"
            problems.append(_at_error(i, "invalid_field", f"{head} has {_listed(sent, 'and')}: send one.",
                                      f"Send the {what} once, in the field of the unit the person said: "
                                      f"{_listed((f for f in forms if f in PART_TAKES[kind]), 'or')}.", head))
    if problems:
        return problems
    for sent, column in CONVERTED[kind].items():
        value = part.get(sent)
        if value is None:
            continue
        at = f"parts[{i}].{sent}"
        said_at, give_at = (f"{i}: {sent}", f"{sent} on {i.lower()}") if named else (at, at)
        number = _number(value)
        if number is None:
            problems.append(_at_error(i, "invalid_field", f"{said_at} must be a number, not {_shown(value)}.",
                                      f"Give {give_at} as a number.", at))
            continue
        number = _CONVERSIONS[(sent, column)](number)
        if column == "time_s" and number != number.to_integral_value():
            again = f"time_s on {i.lower()}" if named else f"parts[{i}].time_s"
            problems.append(_at_error(i, "invalid_field",
                                      f"{said_at} {rules.as_sent(value)} is not a whole number of seconds.",
                                      f"Send the time as {again}, in whole seconds.", at))
            continue
        if not math.isfinite(float(number)):
            message, fix = out_of_range(kind, i, sent, value, column)
            problems.append(_at_error(i, "invalid_field", message, fix, at))
            continue
        row[column] = _plain(number)
        converted.append((i, sent, value, column))
    return problems


def _read(value: Any, shape: type) -> Any:
    """A list or an object sent as JSON text, read; anything else as sent."""
    if isinstance(value, str):
        try:
            read = json.loads(value)
        except ValueError:
            return value
        return read if isinstance(read, shape) else value
    return value


def _route_shape(shape: str, arguments: dict, problems: list) -> Routed:
    """route's half for a kind of STEP_DETAILS: no parts, its own fields in details with what may be said of it beside them
    (shapes.DETAILS), and the date and notes of any kind. A null says nothing, but the service asks for what is missing."""
    takes = STEP_DETAILS[shape]
    fix = f"In details, {shape} takes: {', '.join(takes)}. guide with topic {shape} gives each."
    details, parts = _read(arguments.get("details"), dict), _read(arguments.get("parts"), list)
    if parts not in (None, []):
        problems.append(_error("invalid_field", f"{shape} takes no parts.", f"Leave parts out. {fix}", "parts"))
    if details is not None and not isinstance(details, dict):
        problems.append(_error("invalid_field", "details must be an object of the kind's own fields.", fix, "details"))
        details = None
    details = {k: v for k, v in (details or {}).items() if not (v is None and k in KNOWN_DETAILS)}
    entry_said, details = _apart(level_of(shape), details, takes)
    entry_said, wrong = _checked(level_of(shape), entry_said, "details")
    problems += wrong
    others = [key for key in details if key not in takes]
    if shape in STEP_ELSEWHERE and others:
        problems.append(_error("invalid_field", *STEP_ELSEWHERE[shape], f"details.{key_shown(others[0])}"))
        others = []
    for key in others:
        top = key in TOP_FIELDS
        at = f"details.{key_shown(key)}"
        problems.append(_error("invalid_field", f"{at}: {key} goes at the top of write_log, beside kind." if top else
                               f"'{at}' is not a field {shape} takes in details.",
                               f"Send {key} at the top of write_log, not in details." if top else fix, at))
    if problems:
        return Routed(shape, None, None, rules.combine(problems), shape)
    top = {k: arguments[k] for k in TOP_FIELDS if arguments.get(k) is not None}
    return Routed(shape, None, {**details, **top, **({"details": entry_said} if entry_said else {})}, None, shape)


def route(arguments: Any) -> Routed:
    """A log call as sent, routed to its kind's function (Routed). Every problem the shape makes is refused at once,
    with the kind when one resolved. A lift part is a set and the one cardio part the session, movement as exercise,
    each time and distance in the kind's own column; details are the kind's own fields; date, notes, allow_repeat and
    key go on as sent, null included. A null on a part field or a detail field the kind does not take there is left
    out; any other name is refused, null or not. A measurement's own word as the kind fills in details.kind, a null
    details.kind included; under kind measurement, details.kind takes the same words. One of STEP_DETAILS is a kind
    too. What a part or details says beside the numbers (shapes.DETAILS) is checked here (details.check) and goes on under
    one name, details, in the set or beside the entry's own fields, there only when something was said. Never raises."""
    arguments = arguments if isinstance(arguments, dict) else {}
    word = arguments.get("kind")
    problems = []
    for key in arguments:
        if key not in LOG_FIELDS:
            where = ("A part's numbers go in parts, a list of parts." if key in PART_FIELDS or key in ("exercise", "sets")
                     else "A kind's own fields go in details, as guide gives them.")
            problems.append(_error("invalid_field", f"'{key_shown(key)}' is not a field of write_log.",
                                   f"write_log takes: {', '.join(LOG_FIELDS)}. {where}", key_shown(key)))
    if "kind" not in arguments:
        problems.append(_error("missing_field", "write_log needs kind: what is logged.",
                               "Send kind, such as lifts or food. guide with topic write_log lists every kind.", "kind"))
        return Routed(None, None, None, rules.combine(problems), "other")
    if (shape := shape_of(word)) is not None:
        return _route_shape(shape, arguments, problems)
    found = resolve_kind(word)
    if found is None:
        shown = word if isinstance(word, str) else _json(word)
        near = closest_word(word)
        problems.append(_error("invalid_field", f"'{rules.quote(shown)}' is not a kind Spotter logs.",
                               f"Use {', '.join(FOLDED_KINDS[:-1])} or {FOLDED_KINDS[-1]}. guide with topic write_log lists every "
                               "kind." + (f" The closest: {near}." if near else ""), "kind"))
        return Routed(None, None, None, rules.combine(problems), note_word(word))
    kind, measure = found
    function = KIND_FUNCTIONS[kind]
    # As the library reads a function's list or object sent as JSON text, before the checks.
    details, parts = _read(arguments.get("details"), dict), _read(arguments.get("parts"), list)
    if isinstance(details, dict) and (refused := action_alone(kind, details)):
        return Routed(kind, function, None, rules.combine([refused]), note_word(word))
    if details is not None and not isinstance(details, dict):
        problems.append(_error("invalid_field", "details must be an object of the kind's own fields.",
                               f"Send the fields of {kind} in details, as an object: {_own(kind)}. guide with topic "
                               f"{kind} gives them.", "details"))
    if parts is not None and not isinstance(parts, list):
        fix = (f"Send parts as a list, one object a part: {_words(kind)}." if kind in PART_MAP
               else f"{kind} takes no parts: leave parts out.")
        problems.append(_error("invalid_field", "parts must be a list of parts.", fix, "parts"))
    details = dict(details) if isinstance(details, dict) else {}
    parts = parts if isinstance(parts, list) else ([] if parts is None else None)
    answers = kind == "lifts" and any(details.get(name) is not None for name in LIFT_ANSWER)
    if kind == "lifts" and not answers:
        details = {k: v for k, v in details.items() if v is not None or k not in LIFT_ANSWER}
    if answers and (parts or any(v not in (None, False) and k not in LIFT_ANSWER for k, v in details.items())
                    or any(arguments.get(k) is not None for k in ("date", "notes"))):
        problems.append(_error("invalid_confirmation", "A yes or a no to a set that waits cannot change it.",
                               "Send kind lifts with only details.action, details.proposal and a key.", "details"))
    if parts is not None and kind not in PART_MAP and parts:
        problems.append(_error("invalid_field", f"{kind} takes no parts.",
                               f"Leave parts out and send the fields of {kind} in details: {_own(kind)}. guide with "
                               f"topic {kind} gives them.", "parts"))
    elif parts is not None and kind == "lifts" and not parts and not answers:
        problems.append(_error("missing_field", "lifts needs parts: one part a set.",
                               f"Send each set as a part, in order: {_words(kind)}.", "parts"))
    elif parts is not None and kind == "cardio" and len(parts) != 1:
        if not parts:
            problems.append(_error("missing_field", "cardio needs parts: one part, the session.",
                                   f"Send one part: {_words(kind)}.", "parts"))
        else:
            problems.append(_error("invalid_field", f"cardio takes exactly 1 part, the session: {len(parts)} were "
                                                    "sent.",
                                   f"Send one part: {_words(kind)}. Another session takes a call of its own.", "parts"))
    rows, converted = [], []
    for i, part in enumerate(parts if kind in PART_MAP and parts else []):
        if not isinstance(part, dict):
            problems.append(_error("invalid_field", f"parts[{i}] must be an object of named fields.",
                                   f"Send each part with its named fields: {_words(kind)}.", f"parts[{i}]"))
            continue
        # A null on a part field the kind does not take is left out, as the five read a null: log's schema offers
        # every part field to every part, null included. Any other name stays, null or not.
        part = {k: v for k, v in part.items() if not (v is None and k in PART_FIELDS and k not in PART_TAKES[kind])}
        set_said, part = _apart(SET if kind == "lifts" else None, part, PART_FIELDS)
        set_said, found_here = _checked(SET, set_said, f"parts[{i}]")
        found_here += [p for p in (_part_problem(kind, i, key) for key in part) if p]
        problems += found_here
        row = {PART_MAP[kind][key]: value for key, value in part.items() if key in PART_MAP[kind]}
        if set_said:
            row["details"] = set_said
        if not found_here:
            problems += _convert(kind, i, part, row, converted)
        rows.append(row)
    # The same for details: a null on another kind's own field is left out, and so is a null details.kind where the
    # kind word names the measurement.
    entry_said, details = _apart(level_of(kind), details, folded_details(kind))
    details = {k: v for k, v in details.items() if not (v is None and k in KNOWN_DETAILS and (
        k not in DETAIL_FIELDS[kind] or (k == "kind" and measure is not None)))}
    if kind == "lifts":
        problems += _lasted(details, entry_said)
    entry_said, wrong = _checked(level_of(kind), entry_said, "details", rows[0] if kind == "cardio" and rows else None)
    problems += wrong
    if kind == "measurement" and measure is None and isinstance(details.get("kind"), str):
        # details.kind takes a measurement's own word as the kind does: sleep is sleep_hours either way.
        details["kind"] = MEASURE_WORDS.get(fold(details["kind"]), details["kind"])
    for key in details:
        problem = _detail_problem(kind, key)
        if problem:
            problems.append(problem)
    same = isinstance(details.get("kind"), str) and MEASURE_WORDS.get(fold(details["kind"])) == measure
    if measure is not None and "kind" in details and not same:  # the same word again, or its own name, agrees
        inner = details["kind"] if isinstance(details["kind"], str) else _json(details["kind"])
        problems.append(_error("invalid_field", f"kind {rules.quote(word)} and details.kind {rules.quote(inner)} differ.",
                               "Send one measurement's kind: as the kind, or in details.kind with kind measurement.",
                               "details.kind"))
    if problems:
        return Routed(kind, function, None, rules.combine(problems), note_word(word))
    if measure is not None:
        details["kind"] = measure
    # As sent, null included: the kind's own model takes or refuses a null as its function does.
    top = {k: arguments[k] for k in TOP_FIELDS if k in arguments}
    if kind == "lifts":
        routed = {**({} if answers else {"sets": rows}), **details, **top}
    elif kind == "cardio":
        routed = {**rows[0], **details, **top}
    else:
        routed = {**details, **top}
    if entry_said:  # the one name what was said is handed on by, of a set (above) and of the whole
        routed["details"] = entry_said
    return Routed(kind, function, routed, None, note_word(word), tuple(converted))


# ---------------------------------------------------------------- a kind's own refusal, as log was sent

# Whole sentences of the kinds' refusals said for the shape, before the names below.
REFUSAL_SWAPS = {
    "lifts": (("Send one row per set, 1 to 60 rows: exercise,", "Send one part per set, 1 to 60 parts: movement,"),
              ("Give an exercise name on", "Give movement on"), (" takes: sets, ", " takes: parts, ")),
    "bodyweight": (("the body weight in kg", "the body weight in details.kg"), ("or in lb,", "or in details.lb,")),
}
# How a refusal names an item of the kind's list, and the list as log was sent it.
ITEM_WORDS = {"lifts": ("set", "parts"), "food": ("entry", "details.entries")}
_FUNCTION_NAME = re.compile(rf"\b(?:{'|'.join(LOG_FUNCTIONS)})\b")


def sent_names(kind: str) -> dict:
    """Each field of the kind's function that log's shape moves, as log was sent it."""
    names = {own: f"details.{own}" for own in DETAIL_FIELDS[kind]}
    if kind == "lifts":
        names["exercise"] = "movement"  # sets is a plain word too: as a field, a hand swap says it
    if kind == "cardio":
        names.update({own: f"parts[0].{sent}" for sent, own in PART_MAP[kind].items()})
    return names


def _name_pattern(names) -> re.Pattern:
    """A field's name where a refusal means the field: not in quotes or a longer name, not a unit after a number
    ("400 kg", "30 minutes"), not plain words ("in kg", "the minutes", "the exercise list", "a kind of")."""
    longest = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    return re.compile(rf"(?<![\w.'\[])(?<!\d )(?<!in )(?<!the )(?:{longest})(?![\w'\]])(?! list| of )")


_PATTERNS = {kind: (_name_pattern(sent_names(kind)), sent_names(kind)) for kind in KINDS}
# Every other field of a kind's details is a plain word too, such as unit, mode and state: it is the field where a
# sentence starts with it or asks for it. Not of a kind whose refusals are worded whole, for a write and a change alike.
WORDED_WHOLE = ("exercise",)
_DETAILS = {kind: re.compile(r"(?:^|(?<=\. )|(?<=Give )|(?<=Send )|(?<=Use ))"
                             rf"(?:{'|'.join(folded_details(kind))})(?![\w.'])") for kind in FOLDED_KINDS if kind not in WORDED_WHOLE}


def said(text: str, kind: str) -> str:
    """One text of a kind's refusal in the names log was sent."""
    for old, new in REFUSAL_SWAPS.get(kind, ()):
        text = text.replace(old, new)
    item = ITEM_WORDS.get(kind)
    if item:
        text = re.sub(rf"\b{item[0]} (\d+)\b", lambda m: f"{item[1]}[{int(m[1]) - 1}]", text, flags=re.I)
    text = _FUNCTION_NAME.sub("log", text)
    if kind in _PATTERNS:
        pattern, names = _PATTERNS[kind]
        text = pattern.sub(lambda m: names[m[0]], text)
    return text if kind in WORDED_WHOLE else _DETAILS[kind].sub(lambda m: f"details.{m[0]}", text)


def _limits(kind: str, column: str) -> tuple[Decimal, Decimal]:
    """The range the kind's own checks hold its column to: a set's in rules.HARD_RULES, a session's in rules.NUMBERS."""
    lo, hi = rules.HARD_RULES[column] if kind == "lifts" else rules.NUMBERS[column][:2]
    return Decimal(repr(lo)), Decimal(repr(hi))


def _quantity(kind: str, column: str) -> str:
    """The formatter's quantity the kind's own refusal says its column's range in: a set's as a count
    (rules._set_numbers), a session's as rules.bounded says it."""
    if kind == "lifts":
        return "count"
    return "week_minutes" if column == "minutes" else rules.NUMBER_QUANTITIES[column]


def out_of_range(kind: str, i: Any, sent: str, value: Any, column: str) -> tuple[str, str]:
    """A time or a distance route converted, outside the range of the kind's column, said as sent: (message, fix),
    with the field and the value as sent. The range is said in the unit sent when both its ends come to whole numbers
    in it (a session's 1 to 600 minutes as 60 to 36,000 seconds); else in the column's own unit, named. i is the
    part's index, or an item's place (convert_item): "Lift 2: minutes 70 is outside 1 to 3,600 seconds.", with the
    place in the fix where the kind's own check puts it given a place: after the field for a set, as
    rules._set_numbers does, and after the range for a session, as rules.bounded does."""
    lo, hi = _limits(kind, column)
    back = [_BACK[(sent, column)](bound) for bound in (lo, hi)]
    whole = all(bound == bound.to_integral_value() for bound in back)
    unit, what = UNIT_WORDS[sent if whole else column]
    shown = (rules.span(*back, "count") if whole else rules.span(lo, hi, _quantity(kind, column))) + f" {unit}"
    span = f"{'from' if whole else f'for a {what} of'} {shown}"
    if _named(i):
        fix = (f"Give {sent} on {i.lower()} {span}." if kind == "lifts"
               else f"Give {sent} as a number {span} on {i.lower()}.")
        return f"{i}: {sent} {rules.as_sent(value)} is outside {shown}.", fix
    at, give = ((f"parts[{i}]: {sent}", f"Give {sent} on parts[{i}]") if kind == "lifts"
                else (f"parts[{i}].{sent}", f"Give parts[{i}].{sent} as a number"))
    return (f"{at} {rules.as_sent(value)} is outside {shown}.", f"{give} {span}.")


_RANGE = r"[\d,.]+ to [\d,.]+"


def _of_converted(error: dict, kind: str, converted) -> dict:
    """One refusal, said for a time or a distance route converted when it is the kind's own range refusal of that
    part's column (rules._set_numbers for a set, rules.bounded for a session, after said); else as it came. At an
    item's place (convert_item), the kind's own refusal as worded there: "Lift 2: time_s 4200 is outside 1 to 3,600."
    with "Give time_s on lift 2 from 1 to 3,600, in seconds.", or "Lift 3: minutes 700 is outside 1 to 600." with
    "Give minutes as a number from 1 to 600 on lift 3."."""
    for i, sent, value, column in converted:
        if _named(i):
            place, on = re.escape(i), re.escape(i.lower())
            message = rf"{place}: {column} \S+ is outside {_RANGE}\."
            fix = (rf"Give {column} on {on} from {_RANGE}, in \w+\." if kind == "lifts"
                   else rf"Give {column} as a number from {_RANGE} on {on}\.")
        elif kind == "lifts":
            message = rf"parts\[{i}\]: {column} \S+ is outside {_RANGE}\."
            fix = rf"Give {column} on parts\[{i}\] from {_RANGE}, in \w+\."
        else:
            message = rf"parts\[{i}\]\.{column} \S+ is outside {_RANGE}\."
            fix = rf"Give parts\[{i}\]\.{column} as a number from {_RANGE}\."
        if isinstance(error.get("message"), str) and re.fullmatch(message, error["message"]):
            new_message, new_fix = out_of_range(kind, i, sent, value, column)
            fits = isinstance(error.get("fix"), str) and re.fullmatch(fix, error["fix"])
            return {**error, "message": new_message, **({"fix": new_fix} if fits else {})}
    return error


def _as_converted(out: dict, kind: str, converted) -> dict:
    """A refusal with each range refusal of a converted part said as sent: in errors, and in the joined message and
    fix at the top."""
    listed = isinstance(out.get("errors"), list)
    errors = out["errors"] if listed else [out]
    swaps, said_errors = [], []
    for error in errors:
        new = _of_converted(error, kind, converted) if isinstance(error, dict) else error
        if new is not error:
            swaps += [(error[k], new[k]) for k in ("message", "fix") if isinstance(error.get(k), str)]
        said_errors.append(new)
    top = dict(out)
    for k in ("message", "fix"):
        for old, new in swaps:
            if isinstance(top.get(k), str):
                top[k] = top[k].replace(old, new)
    if listed:
        top["errors"] = said_errors
    return top


def said_as_sent(answer: Any, kind: Any, converted=()) -> Any:
    """A kind's own refusal with every field named as log was sent: its message, its fix, a field when it has one,
    and the same inside errors. The code, the numbers and every other word stay, but for a range refusal of a time or
    a distance route converted (converted, as Routed keeps it), which names the field and the value as sent and the
    range as out_of_range says it. Anything else as it came."""
    if not isinstance(answer, dict) or not isinstance(kind, str) or kind not in FOLDED_KINDS:
        return answer

    def one(error: dict) -> dict:
        return {k: said(v, kind) if k in ("message", "fix", "field") and isinstance(v, str) else v
                for k, v in error.items()}

    out = one(answer)
    if isinstance(out.get("errors"), list):
        out["errors"] = [one(e) if isinstance(e, dict) else e for e in out["errors"]]
    return _as_converted(out, kind, converted) if converted else out


# ---------------------------------------------------------------- an item of another function, in log's forms

def convert_item(kind: str, item: Any, place: str, check: Callable[[dict], tuple[Any, list]]) -> tuple[Any, list]:
    """One item another function holds in a kind's numbers, such as a routine's lift or cardio item
    (routines-and-programs.md, the note of 2026-11-22), in log's forms of a time and a distance (decision 51). kind is
    lifts or cardio; place names the item in every refusal, such as "Lift 2". As route does for a part: two forms of
    one number refused when either is converted, then each form the kind does not keep converted into its column,
    whole seconds for a lift's time (_convert). A refusal there comes back alone, as route's does, and check is not
    run. Else check(row) -> (values, errors) is the kind's own checks over the item, each time and distance in the
    kind's column and every other key as sent, its errors already worded at the place; each of them that is the
    range refusal of a converted number is said as sent (_of_converted). Returns (check's values, or None, and every
    refusal). Never raises on what was sent."""
    item = item if isinstance(item, dict) else {}
    row = {k: v for k, v in item.items() if k not in CONVERTED[kind]}
    converted: list = []
    problems = _convert(kind, place, item, row, converted)
    if problems:
        return None, problems
    values, errors = check(row)
    return values, [_of_converted(e, kind, converted) if isinstance(e, dict) else e for e in errors]

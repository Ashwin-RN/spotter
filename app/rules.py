"""The checks every logged entry passes, whoever sends it: the web form and Claude get the same ones.

Every failure is a plain dict {"error": code, "message": ..., "fix": ...}, never an exception.
The fix says what to send instead, so Claude can correct the call and retry.

  error(code, message, fix, **extra) -> dict
  combine(errors) -> dict | None         several failures as one error, so one retry can fix them all
  quote(value) -> str                    a caller's value as a message repeats it, cut to 80 characters
  text(value, field) -> (str | None, error | None)
        Free text: at most 2,000 characters, no control characters but newlines and tabs.
  to_float(value), to_date(value)        a finite number or a date, else None; never raise. Text is a number
        only in NUMBER_TEXT's one grammar, and a date only as YYYY-MM-DD (ISO_DAY), both ASCII digits
  keep(number, places) -> float          a number at its step, halves away from zero, after its range check
  name_key(text) -> str                  the matcher's key: case, apostrophes, dots, hyphens, plurals and spaces
  words_key(text) -> str                 the same of a person's own words, where 1.5 is not 15
  find_exercise(name, names, logging=False) -> (row name | None, plain word | None, its candidates)
  match_exercise(name, names) -> (canonical name | None, closest names, or a plain word's candidates)
  unknown_exercise(name, names, where="", logging=False) -> dict
        The matcher (contract exercise-list.md, "Matching order"): see the notes above name_key.
  entry_date(value, today, noun) -> (date | None, error | None)
        Blank means today. Never after today (an entry records what has happened), never more
        than two years back.
  changed_date(value, today, noun) -> (date | None, error | None)
        The date an edit gives: entry_date's checks, and a blank is refused.
  check_session(date_value, rows, names, today, pounds=True, reps_only=None, logging=False, last_logged=None,
                no_load=False)
        -> (session_date, sets, error | None)
        A lift session: a valid date; 1 to 60 sets; each set's exercise on the list, and what its lift records
        (contract exercise-list.md R6, measures_of): reps 1 to 100 whole, or time_s 1 to 3,600 whole, or
        distance_m 1 to 5,000 with time_s. Weight 0 to 500 kg; -200 to 0 kg on the two assisted lifts (help);
        none, stored as 0, on a band. sets: [{exercise (canonical), weight_kg, reps, time_s, distance_m}]. Every
        failure at once. Each set sends weight_kg or weight_lb (one_of); pounds=False is the import's: weight_kg
        only, in its words of before units. A range is checked on the number unrounded, then kept at its step.
        reps_only: the import's refusal of a lift that records no reps (R11). logging: log_lifts' plain words and
        their history step over the candidates that fit the set, pick_lift when two or more of those are logged (R3
        to R5, note (i)). no_load: a bodyweight or band lift sent with no weight is 0 kg.
  said_date(value, today), local_instant(text, zone)
        a day said in words (today, yesterday, 3 days ago, a weekday), and a time on the person's clock; else None.
  read_stones(value) -> (pounds, error | None)
        a weight in stones and pounds, such as 12 st 4 lb.
  goal_lift(raw, candidates, last) -> (lift | None, pick_lift | None)
        set_goal's history step for a plain word, over the candidates a lift goal takes (note (bp)).

Units (contract units.md, decision 15). The one table of factors, UNITS, and its helpers, which the import and
logging both use: converted (a number in lb, mi or in, in the stored unit), inward (a stored range in another
unit, each bound moved inward), call_unit (a refusal said in the unit sent) and in_unit (the same, for a log
field such as weight_lb). one_of(row, kg_field, other_field) is the check of a pair: one of the two, never both.

Ranges (contract inputs.md, decision 5): every range is checked on the number as sent, unrounded, and only then
is the number kept at its step, halves away from zero (keep). A lb or mi number is converted unrounded and checked
against the stored range.

"today" is always passed in by the caller: the person's own date, from users.today_for.

A person's own exercises (Stage 9, folded surface only): OWN holds the person whose list was last loaded
(common.exercises with an account, or common.own), their own exercises and their own names for exercises. Every
matcher above reads it: a saved name of theirs first, then one of their own exercises by its exact name (name_key),
then the shared list as before. Only names in the list passed count, so a caller that passes the shared list alone
never reaches one of them. measures_of and the facts below answer an own exercise from its row. With nothing loaded,
or on any other surface, OWN is empty and every answer is as it was.

OFFER (Stage 9, package PX-B): set only by log (lifts and cardio) and import_entries on the folded surface, for the
call's own work (offering). There unknown_exercise's refusal of a name an own exercise could take adds own, the name
as it would be kept, and its fix offers to keep it as the person's own, in agent_text's words, only on their say. Unset
everywhere else, so every other refusal is word for word as before.
"""

import contextlib
import contextvars
from dataclasses import dataclass, field

import difflib
import functools
import math
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, localcontext
from typing import NamedTuple

from app import exercises, formatting

HARD_RULES = {
    "reps": (1, 100),
    "weight_kg": (0, 500),
    "help_kg": (-200, 0),        # the weight on Assisted Pull-Up and Assisted Dip: help, as a minus weight
    "time_s": (1, 3600),         # a hold's or a carry's seconds, whole
    "distance_m": (1, 5000),     # a carry's or a sled's metres, 2 dp
}
# The two lifts whose weight is help (contract exercise-list.md, decision 9), by key.
HELP_LIFTS = ("assisted_pull_up", "assisted_dip")
# What a set of a lift records, by the lift's measures (exercise-list.md R6), in a refusal's words.
RECORDS = {("weight", "reps"): "reps", ("reps",): "reps", ("weight", "time"): "time",
           ("weight", "distance", "time"): "distance and time"}
SET_FIELD_WORDS = {"reps": "reps", "time_s": "time", "distance_m": "distance"}
SESSION_SETS = (1, 60)
BODYWEIGHT_KG = (20, 400)
# A routine (contract routines.md): at most this many live a person, its lifts, each lift's sets, its name's length.
# Its sets in all are SESSION_SETS[1], so a logged routine fits one session.
ROUTINES_MAX = 20
ROUTINE_LIFTS = (1, 20)
ROUTINE_LIFT_SETS = (1, 10)
ROUTINE_NAME_MAX = 64
# A program (contract routines-and-programs.md, decision 18): 1 to 52 weeks in all, and a start at most 52 weeks
# after today. A cap, not a measured number: a year, so a reply's week count stays short, and a start a year out is a
# slip of the year. The one constant serves both bounds; revisited from use.
PROGRAM_WEEKS = (1, 52)

# Measurement kinds: unit, lowest, highest, whole number only. One table, read by logging and editing.
MEASUREMENTS = {
    "waist": ("cm", 30, 300, False),
    "hips": ("cm", 30, 300, False),
    "chest": ("cm", 30, 300, False),
    "arm": ("cm", 10, 100, False),
    "thigh": ("cm", 20, 150, False),
    "steps": ("steps", 0, 200_000, True),
    "sleep_hours": ("h", 0, 24, False),
    "resting_hr": ("bpm", 20, 250, True),
    "water_ml": ("ml", 0, 20_000, True),
}
# The word for each kind, as a person reads it, defined once (measurements.KIND_WORDS reads it). The unit is
# never part of it: it stands beside the figure, so "Water 2,501 ml", never "Water ml 2,501 ml".
KIND_WORDS = {
    "waist": "Waist", "hips": "Hips", "chest": "Chest", "arm": "Arm", "thigh": "Thigh", "steps": "Steps",
    "sleep_hours": "Sleep", "resting_hr": "Resting heart rate", "water_ml": "Water",
}


def link_name(kind: str) -> str:
    """A measurement kind as a link and get_figures name it: resting-heart-rate."""
    return KIND_WORDS[kind].lower().replace(" ", "-")


# Food, cardio and the settings' targets: field -> (lowest, highest, how it is kept). "whole" refuses a
# fraction; "round" keeps a whole number however it was sent; an int keeps that many decimals.
NUMBERS = {
    "kcal": (0, 5_000, "round"),
    "servings": (0.1, 50, 2),
    "grams": (1, 5_000, 2),
    "kcal_per_serving": (0, 5_000, 2),
    "grams_per_serving": (1, 5_000, 2),
    # A food's protein, carbs and fat in grams (contract macros-and-asking.md, decision 3): caps from the kcal caps, at
    # 4 kcal a gram of protein or carbs and 9 of fat, rounded down (5,000 / 4 and 5,000 / 9). Named as caps, revisited
    # from the call log. A saved food's grams a serving take the same caps, as its kcal_per_serving takes kcal's.
    "protein_g": (0, 1_250, 1),
    "carbs_g": (0, 1_250, 1),
    "fat_g": (0, 555, 1),
    "protein_g_per_serving": (0, 1_250, 1),
    "carbs_g_per_serving": (0, 1_250, 1),
    "fat_g_per_serving": (0, 555, 1),
    "minutes": (1, 600, "second"),  # kept_minutes: a time holds its second
    "distance_km": (0.01, 300, 2),
    "incline_pct": (0, 40, 2),
    "speed_kmh": (0.1, 60, 2),
    "avg_hr": (30, 240, "whole"),
    "machine_kcal": (1, 5_000, "whole"),
    "calorie_target_kcal": (800, 10_000, "whole"),
    # The daily targets in grams (macros-and-asking.md, decision 3): caps from the 10,000 kcal target cap at 4 kcal a
    # gram of protein or carbs and 9 of fat, rounded down. Named as caps, revisited from the call log.
    "protein_target_g": (1, 2_500, "whole"),
    "carbs_target_g": (1, 2_500, "whole"),
    "fat_target_g": (1, 1_111, "whole"),
    "target_sessions_per_week": (0, 14, "whole"),
    "target_cardio_minutes_per_week": (0, 3_000, "whole"),
}
# portion: 1 to 64 characters, serving_label's own limit for the same kind of words (macros-and-asking.md).
TEXT_LIMITS = {"description": 200, "serving_label": 64, "name": 128, "portion": 64}
MACROS = ("protein_g", "carbs_g", "fat_g")  # a food entry's three, in grams; null is "not logged", never 0 g
# A saved meal's items: 2 because a meal is several foods, 30 as log_food's own entries a call. Caps, named as caps.
MEAL_ITEMS = (2, 30)
MEALS = ("breakfast", "lunch", "dinner", "snack")
OLDEST_DAYS = 2 * 365 + 1  # entries go back two years at most, either side of a leap day
EARLIEST = date(1900, 1, 1)  # the oldest day an import may carry, so the oldest any entry can have or a read can ask for
GOAL_YEARS = 5             # a goal's target date is at most this many years after today (goal_latest)
TEXT_MAX = 2000            # notes and goal text
# The one grammar of a number sent as text (inputs.md decision 4), ASCII only: outer spaces, at most one sign, digits,
# at most one decimal point, at least one digit. So " 80 ", "+80", "80." and ".5" are numbers; "1_0", "8e1",
# "1,000", other scripts' digits, "nan" and "inf" are not.
NUMBER_TEXT = re.compile(r"\s*[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\s*", re.ASCII)
# A date sent as text (decision 7): YYYY-MM-DD in ASCII digits, nothing else. The pages' addresses read it too.
ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
QUOTE_MAX = 80             # the most of a caller's value an error message repeats
NAME_MAX = 80              # far longer than any exercise name: no closest-name search beyond it
TODAY_NOTE = "Today is the person's own date: their time zone, or UTC until update_settings sets one."
# The quantity (app.formatting) each measurement unit and each NUMBERS field is shown in.
UNIT_QUANTITIES = {"kg": "weigh_in", "cm": "cm", "steps": "steps", "h": "hours", "bpm": "bpm", "ml": "ml"}
NUMBER_QUANTITIES = {
    "kcal": "kcal", "servings": "servings", "grams": "grams", "kcal_per_serving": "kcal_per_serving",
    "grams_per_serving": "grams", "minutes": "session_time", "distance_km": "km", "incline_pct": "incline",
    "speed_kmh": "speed", "avg_hr": "bpm", "machine_kcal": "kcal", "calorie_target_kcal": "kcal",
    "target_sessions_per_week": "count", "target_cardio_minutes_per_week": "week_minutes",
    **dict.fromkeys(("protein_g", "carbs_g", "fat_g", "protein_g_per_serving", "carbs_g_per_serving",
                     "fat_g_per_serving", "protein_target_g", "carbs_target_g", "fat_target_g"), "grams"),
}


# ---------------------------------------------------------------- units: the one table of factors

UNITS = {"weight_unit": {"kg": 1.0, "lb": formatting.LB},
         "distance_unit": {"km": 1.0, "mi": formatting.MI},
         "length_unit": {"cm": 1.0, "in": 2.54}}
UNIT_OF = {factor: unit for table in UNITS.values() for unit, factor in table.items() if factor != 1.0}
UNITS_FIX = "Use kg or lb for weight_unit, km or mi for distance_unit."  # invalid_unit's fix: settings and goals
# A log field sent in lb or mi (decision 4): its stored twin, its factor, and the word for the thing it holds.
OTHER_FIELDS = {"weight_lb": ("weight_kg", formatting.LB, "weight"), "lb": ("kg", formatting.LB, "weight"),
                "distance_mi": ("distance_km", formatting.MI, "distance"),
                "speed_mph": ("speed_kmh", formatting.MI, "speed")}

# Stones: 14 lb each, 6.35029318 kg. st is a weight in stones; st_lb one in stones and pounds as one value, read as its
# pounds first (read_stones). The import takes both as units; what an assistant says is read by app/reading.py.
STONE = 6.35029318
STONE_UNITS = {"st": STONE, "st_lb": formatting.LB}
# Stones, then the pounds beside them: "st" or a space between the two, never one number split at a digit.
STONES_AND_POUNDS = re.compile(r"\s*([0-9]{1,3})(?:\s*st(?:ones?)?(?:\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*(?:lbs?|pounds?)?)?"
                               r"|\s+([0-9]{1,2}(?:\.[0-9]+)?)\s*(?:lbs?|pounds?)?)\s*", re.IGNORECASE)
WHOLE_STONES = re.compile(r"\s*([0-9]{1,3})(?:\.0*)?\s*")  # a whole number alone: its stones, with no pounds


def converted(value, factor: float):
    """A number in the call's unit, turned into the stored unit. Anything that is not a number, or a
    value already in the stored unit, goes on as sent, so the reused check refuses it in its own words."""
    number = to_float(value)
    if number is None or factor == 1.0:
        return value
    return number * factor


def read_stones(value, where: str = "") -> tuple:
    """The one reader of a weight in stones and pounds (st_lb): (its pounds, a number, exactly; None) when it reads,
    (the value as it came, the refusal) when it does not. A whole number, as a number or as text, is stones. Any other
    number is refused: 12.4 could be 12.4 stones or 12 stones 4 pounds, and 172 lb is no stones. Text holds the stones,
    then st or a space, then pounds under 14 ("12 st 4 lb", "12st4", "12 4"), or stones alone ("12 st"). A blank goes
    back with no refusal, for the field's own check. where names the place, such as "Set 2"."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return value, None
    text = value if isinstance(value, str) else "" if isinstance(value, bool) else as_sent(value)
    whole, both = WHOLE_STONES.fullmatch(text), STONES_AND_POUNDS.fullmatch(text)
    stones, pounds = (whole.group(1), "0") if whole else (both.group(1), both.group(2) or both.group(3) or "0") \
        if both else (None, "0")
    if stones is None or Decimal(pounds) >= 14:
        return value, error("invalid_field", f"{where + ': ' if where else ''}weight '{as_sent(value)}' does "
                            "not read as stones and pounds.",
                            "Write it as 12 st 4 lb, or send weight_unit st for stones with a decimal.")
    total = Decimal(stones) * 14 + Decimal(pounds)
    return (int(total) if total == total.to_integral_value() else float(total)), None


def inward(limits, factor: float, quantity: str) -> tuple[str, str]:
    """A stored range in the call's unit, through the formatter at the quantity's step, each bound moved
    inward: the lower one rounded up, the upper one down. So a number refused for being outside the range is
    never inside the range its message quotes: 44.09 lb is outside 44.1 to 881.84 lb, not 44.09 to 881.85."""
    step = Decimal(repr(formatting.STEP[quantity]))
    shown = []
    for bound, rounding in zip(limits, (ROUND_CEILING, ROUND_FLOOR)):
        with localcontext() as ctx:
            ctx.prec = 50
            steps = (Decimal(repr(float(bound))) / Decimal(repr(factor)) / step).to_integral_value(rounding=rounding)
            shown.append(formatting.show(float(steps * step), quantity, unit=False))
    return shown[0], shown[1]


def call_unit(err: dict, field: str, raw, factor: float, limits, quantity: str, where: str = "",
              fix_tail: str = "", per: str = "", word: str | None = None) -> dict:
    """A refusal of a number sent in the call's unit (lb, mi, in), said in that unit. A range refusal quotes
    the value as sent and the range. Every refusal of the field, "not a number" and "missing" too, gets a
    fix with the range in the call's unit, never the stored unit's. The range through the formatter, each
    bound moved inward (inward). A refusal on a kg, km or cm call goes on as it is. word: the unit as said,
    when it is not the factor's own ("mph" for a speed sent in miles)."""
    if factor == 1.0:
        return err
    unit = word or (UNIT_OF[factor] + (f" {per}" if per else ""))
    lo, hi = inward(limits, factor, quantity)
    at = f"{where}: " if where else ""
    on = f" on {where.lower()}" if where else ""
    low_open = " must be more than " in err["message"]  # a range with its low end left out (in_range, low_open)
    fix = (f"Give {field}{on} more than {lo} and at most {hi} {unit}{fix_tail}." if low_open
           else f"Give {field}{on} from {lo} to {hi} {unit}{fix_tail}.")
    if " is outside " not in err["message"] and not low_open:
        return {**err, "fix": fix}
    after = "" if field == unit else f" {unit}"  # "lb 900 is outside", never "lb 900 lb"
    if low_open:
        return {**err, "message": f"{at}{field} {as_sent(raw)}{after} must be more than {lo} and at most {hi} {unit}.",
                "fix": fix}
    return {**err, "message": f"{at}{field} {as_sent(raw)}{after} is outside {lo} to {hi} {unit}.", "fix": fix}


def _given(value) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip())


def both_sent(kg_field: str, other_field: str, where: str = "") -> dict:
    """invalid_field: a number and its twin in the other unit, both sent (decision 4)."""
    message = (f"{where} has both {kg_field} and {other_field}: send one." if where
               else f"Both {kg_field} and {other_field} were sent: send one.")
    return error("invalid_field", message, f"Send the {OTHER_FIELDS[other_field][2]} in the unit the person said: "
                                           f"{kg_field} or {other_field}.")


def one_of(row: dict, kg_field: str, other_field: str, where: str = "", needed: bool = False,
           missing_fix: str | None = None) -> tuple[str | None, object, dict | None]:
    """The check of a pair (R6): (the field sent, its value in the stored unit, None) or (None, None, error).
    Both sent, neither None nor blank, is invalid_field. Neither, when needed, is missing_field; when not needed,
    (None, None, None). The other field's value goes through converted, unrounded, so the stored unit's own check
    takes it and keeps it at 2 dp; a refusal of it is said in its unit with in_unit."""
    kg_given, other_given = _given(row.get(kg_field)), _given(row.get(other_field))
    if kg_given and other_given:
        return None, None, both_sent(kg_field, other_field, where)
    if other_given:
        return other_field, converted(row[other_field], OTHER_FIELDS[other_field][1]), None
    if kg_given or not needed:
        return (kg_field if kg_given else None), row.get(kg_field), None
    at = f"{where}: " if where else ""
    on = f" on {where.lower()}" if where else ""
    return None, None, error("missing_field", f"{at}{kg_field} or {other_field} is missing.",
                             missing_fix or f"Give {kg_field} or {other_field}{on}.")


def in_unit(err: dict, other_field: str, raw, limits, quantity: str, where: str = "", fix_tail: str = "",
            word: str | None = None) -> dict:
    """A refusal of a number sent in other_field (weight_lb, lb, distance_mi, speed_mph): its twin's name becomes
    the field's, and call_unit says it in the field's unit with the range moved inward."""
    kg_field, factor, _ = OTHER_FIELDS[other_field]
    name = re.compile(rf"(?<![\w.]){re.escape(kg_field)}(?![\w])")
    err = {**err, "message": name.sub(other_field, err["message"]), "fix": name.sub(other_field, err["fix"])}
    return call_unit(err, other_field, raw, factor, limits, quantity, where, fix_tail, word=word)


def span(lo, hi, quantity: str) -> str:
    """A range for a message or a fix, through the formatter: "0 to 5,000", "0.1 to 60"."""
    return f"{formatting.show(lo, quantity, unit=False)} to {formatting.show(hi, quantity, unit=False)}"


def as_sent(value) -> str:
    """A refused number as the caller sent it, for a message: never rounded to a shown step, so
    "not a whole number, not 2.5" and "5000.6 is outside" say what came in. A whole number shows no ".0"
    (inputs.md, owner's question 2): the library hands 0 on as 0.0, and "0" is what was sent."""
    if isinstance(value, float) and math.isfinite(value) and value.is_integer() and abs(value) < 1e16:
        return quote(int(value))
    return quote(value.strip() if isinstance(value, str) else value)


def quote(value) -> str:
    """A caller's value as an error message repeats it: cut to 80 characters, with an ellipsis, and
    always valid UTF-8 (a lone surrogate is shown as its escape, such as \\ud83d), so the reply can
    be encoded."""
    try:
        shown = value if isinstance(value, str) else repr(value)
    except ValueError:  # an int too long to print
        shown = "a number too long to show"
    shown = shown if len(shown) <= QUOTE_MAX else shown[:QUOTE_MAX - 1] + "…"
    return shown.encode("utf-8", "backslashreplace").decode("utf-8")


# A field that holds a person's private words, whole: a note's text, a goal's, a feedback note's. What is refused in it is
# never repeated, only what kind of thing it was. An entry's notes are quoted as any other field is.
PRIVATE_FIELDS = ("text",)
SENT_AS = ((bool, "true or false"), ((int, float), "a number"), (list, "a list"), (dict, "an object"))


def repeated(field: str, value, shown: str) -> str:
    """A refused value as a message repeats it: shown, its quote, but for a private field its kind alone."""
    if field not in PRIVATE_FIELDS:
        return shown
    return next((word for shape, word in SENT_AS if isinstance(value, shape)), "what was sent")


def text(value, field: str, limit: int = TEXT_MAX) -> tuple[str | None, dict | None]:
    """Free text a caller sends, stripped. None and blank give "". Newlines and tabs are kept; any
    other control character is refused (the database cannot store some of them), and so is text
    over `limit` characters."""
    if value is None:
        return "", None
    if not isinstance(value, str):
        return None, error("invalid_field", f"{field} must be text, not {repeated(field, value, quote(value))}.",
                           f"Give {field} as text.")
    value = value.strip()
    if any(unicodedata.category(ch) in ("Cc", "Cs") and ch not in "\n\r\t" for ch in value):
        return None, error("invalid_field", f"{field} holds a control character.",
                           f"Remove control characters from {field}. Newlines and tabs are fine.")
    if len(value) > limit:
        return None, error("invalid_field", f"{field} is {len(value)} characters, and the most is {limit}.",
                           f"Shorten {field} to {limit} characters or fewer.")
    return value, None


def to_float(value) -> float | None:
    """A finite float, or None. Booleans, text outside NUMBER_TEXT ("1_0", "8e1", "٨٠", "nan"), and numbers
    too big for a float are None. -0.0 becomes 0.0."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and not NUMBER_TEXT.fullmatch(value):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed + 0.0 if math.isfinite(parsed) else None


def keep(number: float, places: int) -> float:
    """A number kept at `places` decimals, halves away from zero (2.5 is 3, 0.125 is 0.13), from its shortest
    repr, so 80.125 is the half it reads as. A number too large to hold a fraction is already at its step."""
    if not math.isfinite(number) or abs(number) >= 2 ** 52:
        return number
    step = Decimal(1).scaleb(-places)
    return float(Decimal(repr(float(number))).quantize(step, rounding=ROUND_HALF_UP)) + 0.0


def kept_minutes(minutes: float) -> float:
    """A session's minutes at its whole second: 41:20 sent as 41.33, as 41.333333 or as 2,480 seconds is one time. 4 decimals
    hold a second closely enough for a pace over any distance to come out as it would from the seconds."""
    return keep(keep(minutes * 60, 0) / 60, 4)


def to_date(value) -> date | None:
    """A date from a date, a datetime (its date part) or text that is YYYY-MM-DD (ISO_DAY) and a real day, its
    outer spaces forgiven; else None. 20261116 and 2026-W01-1 are not dates here."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not ISO_DAY.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAYS_AGO = re.compile(r"([0-9]{1,4}) days? ago")
_CLOCK = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}.*")


def said_date(value, today: date) -> date | None:
    """The day a word names, by the person's today: today, yesterday, "3 days ago", or a weekday, the last one before
    today. Case and spaces forgiven, spelling not. None for anything else: today's own weekday, which could be today or
    a week ago, "last Monday", a day to come, and a written date, which to_date reads."""
    if not isinstance(value, str):
        return None
    word = " ".join(value.split()).casefold()
    ago = _DAYS_AGO.fullmatch(word)
    if word in ("today", "yesterday"):
        back = 0 if word == "today" else 1
    elif ago:
        back = int(ago.group(1))
    elif word in WEEKDAYS and WEEKDAYS.index(word) != today.weekday():
        back = (today.weekday() - WEEKDAYS.index(word)) % 7
    else:
        return None
    try:
        return today - timedelta(days=back)
    except OverflowError:
        return None


def local_instant(text: str, zone) -> datetime | None:
    """A date and a time as text, on the clock of zone: its own offset kept when it has one, else the zone's that day.
    None when it is no date and time, or when the zone's clock shows that time twice or never (a clock change)."""
    if not isinstance(text, str) or not _CLOCK.fullmatch(text.strip()):
        return None
    try:
        at = datetime.fromisoformat(text.strip())
        if at.tzinfo is not None:
            return at
        first, second = at.replace(tzinfo=zone, fold=0), at.replace(tzinfo=zone, fold=1)
        return first if first.utcoffset() == second.utcoffset() else None
    except (ValueError, OverflowError):
        return None


def goal_latest(today: date) -> date:
    """The latest target date a goal takes: the same day GOAL_YEARS on, and 28 February for 29 February."""
    year = today.year + GOAL_YEARS
    try:
        return today.replace(year=year)
    except ValueError:  # 29 February, in a year that has none
        return date(year, 2, 28)


def error(code: str, message: str, fix: str, **extra) -> dict:
    return {"error": code, "message": message, "fix": fix, **extra}


def combine(errors: list[dict]) -> dict | None:
    """Several failures as one error dict: the first one's code and extras, every message and fix
    joined, and the full list under "errors", so Claude can fix everything in one retry."""
    if not errors:
        return None
    if len(errors) == 1:
        return {**errors[0], "errors": errors}
    return {**errors[0],
            "message": f"{len(errors)} problems. " + " ".join(e["message"] for e in errors),
            "fix": " ".join(dict.fromkeys(e["fix"] for e in errors)),
            "errors": errors}


def _key(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


# ---------------------------------------------------------------- the matcher (contract exercise-list.md)
#
# One matcher for every name a person or an export sends: a lift, a cardio activity, an alias, a plain word.
# Step 1 is the key (name_key), and "Name (Equipment)" tried with the bracketed word at each place in the name.
# In log_lifts (check_session with logging) a plain word comes next, a default's own name too, then the history
# step over the candidates that fit the set sent (_fits, note (i)): the person's live sets among those pick the lift,
# or two or more of them logged ask (pick_lift, R4); with none logged, the first that fits. A set with exact true skips the word step (R3). Everywhere else the exact name comes first, then an alias,
# then a plain word that is not a name: a read takes every candidate the person logged, a write is refused with the
# candidates (decision 28), but for set_goal, which picks from the person's history over the candidates a lift goal
# takes (goal_lift, note (bp)). A miss is unknown_exercise with up to 3 close names over names and aliases; an alias
# shows its lift's name, never itself. Only the names passed count, so a retired row, or a lift sent where an
# activity is wanted, matches nothing by any route.

_PLURAL_ES = re.compile(r"(ch|sh|ss|x|y)es$")
_BRACKETED = re.compile(r"(.+?)\(([^()]+)\)")  # "Squat (Barbell)": the name, then the bracketed word
CLOSE_SHOWN = 3  # the most close names a refusal gives


def name_key(text) -> str:
    """The matcher's key: casefold; no apostrophes or dots; "&" as "and"; hyphens and slashes as spaces; on a word of
    more than 4 letters a final "ies" as "y" (carries, flies), else a plural "es" after ch, sh, ss, x or y off it; else
    a final s (not ss) off a word of 3 letters or more; then no spaces. "Farmer's Carries" and "farmers carry" are one
    key (contract exercise-list.md, the note of 2026-11-19 on "-ies")."""
    t = str(text).casefold().replace("'", "").replace(chr(0x2019), "").replace(".", "").replace("&", " and ")
    words = []
    for w in re.sub(r"[-/]", " ", t).split():
        if len(w) > 4 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 4 and _PLURAL_ES.search(w):
            w = w[:-2]
        elif len(w) > 2 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.append(w)
    return "".join(words)


_BETWEEN_DIGITS = re.compile(r"(?<=[0-9])[.,](?=[0-9])")


def words_key(text) -> str:
    """The one rule of when two of a person's own words are one: a label, what they call an event, a test's name and the way
    it is done. It is the key of a name (name_key), but a point or a comma between two digits counts: 1.5 km is not 15 km,
    and 1,5 is 1.5. Words of marks alone, which have no such key, are themselves: "." and "/" are two."""
    return name_key(_BETWEEN_DIGITS.sub("_", str(text))) or " ".join(str(text).split())


def _places(text: str) -> list[str]:
    """The forms step 1 tries, in order. "Name (Equipment)", as export files write it: the bracketed word at each
    place in the name, before its first word first. Any other text: itself."""
    m = _BRACKETED.fullmatch(text.strip())
    if m is None or not m.group(2).strip() or not m.group(1).split():
        return [text]
    words, inner = m.group(1).split(), m.group(2).strip()
    return [" ".join(words[:i] + [inner] + words[i:]) for i in range(len(words) + 1)]


@dataclass(frozen=True)
class OwnExercise:
    """One of a person's own exercises, as the matcher and the facts read it. records: what a set of an own lift
    records (exercise_v2.RECORDS), None for cardio. linked: the shared exercise's name it is a kind of, or None.
    hidden: retired by its person, never matched, still read. muscles: what was given of what it works, as Works holds it.
    given: who gave them, SAID or ESTIMATE, None when nobody did."""
    id: int
    name: str
    kind: str
    records: str | None
    linked: str | None
    hidden: bool
    muscles: dict[str, float] = field(default_factory=dict)
    given: str | None = None


@dataclass(frozen=True)
class Own:
    """A person's own exercises (by name, hidden ones too) and their own names for exercises (by name_key, each the
    name it stands for, shared or own; words: the same, by the words as the person wrote them). user_id: whose they
    are; None is no one."""
    user_id: int | None = None
    rows: dict = field(default_factory=dict)
    aliases: dict = field(default_factory=dict)
    words: dict = field(default_factory=dict)

    def names(self) -> dict:
        """{name_key: name} of the own exercises a matcher may reach: not hidden."""
        return {name_key(r.name): r.name for r in self.rows.values() if not r.hidden}

    def by_id(self, exercise_id) -> OwnExercise | None:
        return next((r for r in self.rows.values() if r.id == exercise_id), None)


NO_ONE = Own()
OWN: contextvars.ContextVar[Own] = contextvars.ContextVar("own_exercises", default=NO_ONE)
# What a set of an own lift records, in RECORDS' words, as the list's measures (exercise-list.md R6): an own lift of
# time records a weight and a time, as a hold does; of distance and time a weight, a distance and a time, as a carry.
OWN_MEASURES = {"reps": ("weight", "reps"), "time": ("weight", "time"),
                "distance and time": ("weight", "distance", "time")}


@contextlib.contextmanager
def owning(own: Own):
    """OWN as own for the block, then as it was: NO_ONE matches against Spotter's list alone."""
    token = OWN.set(own)
    try:
        yield own
    finally:
        OWN.reset(token)


def own_row(name) -> OwnExercise | None:
    """The person's own exercise of this name (OWN), or None: a shared name, or nothing loaded. An own exercise wins
    over a shared one that later took the same name: the person's list leaves that shared one out until a merge."""
    return OWN.get().rows.get(name) if isinstance(name, str) else None


def linked_lift(name) -> str | None:
    """The shared lift's name for coverage: for an own exercise, the shared one it is a kind of, None when it is
    linked to none; else the name itself. Its category, muscles and region come from that lift; its bests, records
    and goals never do."""
    if not isinstance(name, str):
        return None
    row = own_row(name)
    return row.linked if row is not None else name


SAID, ESTIMATE = "said", "estimate"  # who gave the muscles of an own lift: its person, or their assistant, which worked them out


class Works(NamedTuple):
    """What a lift works. muscles: {a muscle: what a set counts for it}, the main ones first. estimated: an assistant worked them
    out. of: the listed lift they come from, for one of the person's own."""
    muscles: dict[str, float]
    estimated: bool = False
    of: str | None = None


def works(name) -> Works:
    """The one rule of what a lift works: what the person said of their own, else what the listed lift it is a kind of works, else
    what their assistant estimated, else nothing is known. Read when it is asked, and kept on no set, so a correction puts every
    past set right."""
    row, listed = own_row(name), linked_lift(name)
    if row is not None and row.given == SAID:
        return Works(row.muscles)
    if listed in exercises.MUSCLES:
        return Works(exercises.MUSCLES[listed], of=listed if row is not None else None)
    if row is not None and row.given == ESTIMATE:
        return Works(row.muscles, estimated=True)
    return Works({})


def region(name) -> str | None:
    """The part of the body a lift trains: its first main muscle's, but the whole body for a carry or a kind of one."""
    whole = "full_body"
    if exercises.REGIONS.get(linked_lift(name)) == whole:
        return whole
    return next((exercises.REGION_OF[muscle] for muscle in works(name).muscles), None)


def _own_hit(text, names) -> str | None:
    """The person's saved name, then an own exercise's exact name, among names: steps 0 and 1 (OWN)."""
    own = OWN.get()
    if not (own.rows or own.aliases):
        return None
    key = name_key(text)
    held = set(names)
    for hit in (own.aliases.get(key), own.names().get(key)):
        if hit is not None and hit in held:
            return hit
    return None


def _shared(names) -> list:
    """names less the person's own exercises: the shared list a match goes on to, and close names are found in."""
    own = OWN.get().rows
    return [n for n in names if n not in own] if own else list(names)


def _own_among(names) -> tuple[str, ...]:
    """The person's own exercises among names (OWN)."""
    own = OWN.get().rows
    return tuple(n for n in names if n in own) if own else ()


def _split(text) -> list[str]:
    """The words of a name in order, each by its key: "Squat (Barbell)" is squat, barbell, and w/ is with."""
    return [key for word in re.split(r"[ /()-]+", re.sub(r"\bw/", "with ", _key(text))) if (key := name_key(word))]


def _instead(words: list[str], table: dict[tuple, list[str]]) -> list[str]:
    """The words with each run that table holds put as it reads it, the longest run first."""
    out, at, most = [], 0, max(map(len, table))
    while at < len(words):
        for size in range(min(most, len(words) - at), 0, -1):
            if (meant := table.get(tuple(words[at:at + size]))) is not None:
                out += meant
                at += size
                break
        else:
            out.append(words[at])
            at += 1
    return out


def _runs(table: dict[str, str]) -> dict[tuple, list[str]]:
    return {tuple(_split(said)): _split(meant) for said, meant in table.items()}


_SAID_AS, _HEARD_AS = _runs(exercises.SAID_AS), _runs(exercises.HEARD_AS)
MISSPELLED = 0.84  # how alike a word that no listed name holds and one that some do are written, when it is that one misspelled
LEAST_SPELLED = 5  # letters, a shorter word is too near too many others


class _Lookup:
    """The keys of one list of names: each name, each alias of a listed row whose name is there, each plain word
    with its candidates there (the default first), and the texts close names are found among. Beside them each of those
    texts by its words (form), whatever their order, for a name that is written another way."""

    def __init__(self, names: tuple[str, ...]):
        held = set(names)
        self.names = {name_key(n): n for n in names}
        known = {**{a: n for a, n in exercises.ALIASES.items() if n in held}, **{n: n for n in names}}
        self.aliases = {name_key(text): n for text, n in known.items()}
        self.words = {}
        for word, w in exercises.WORDS.items():
            candidates = tuple(c for c in w["candidates"] if c in held)
            if candidates:
                self.words[name_key(word)] = (word, candidates)
        # Close names: every name and alias as written, an alias standing for its row's name (note (a)), and a plain word for
        # the activity it means: a jog is close to a run, not to the rowing its letters are near.
        meant = {**exercises.ALIASES, **exercises.ACTIVITY_WORDS}
        self.close = {**{_key(a): n for a, n in meant.items() if n in held}, **{_key(n): n for n in names}}
        listed = [_split(text) for text in (*known, *(word for word, _ in self.words.values()))]
        table = [run for pair in _SAID_AS.items() for run in pair]
        self.vocabulary = {word for run in (*listed, *table) for word in run}
        self.pairs = {a + b: [a, b] for run in listed for a, b in zip(run, run[1:]) if a + b not in self.vocabulary}
        self.spelled = [word for word in self.vocabulary if len(word) >= LEAST_SPELLED]
        beyond = {self.form(_split(text)) for text, n in (*exercises.ALIASES.items(), *((n, n) for n in exercises.BY_NAME))
                  if n not in held}  # what the rest of the list is called: Rowing Machine is never a Machine Row
        self.by_form = {form: n for form, n in self._forms(known).items() if form not in beyond}
        self.words_by_form = {form: (word, candidates) for word, candidates in self.words.values()
                              if (form := self.form(_split(word))) not in beyond}
        self.texts = [self.form(_split(text)) for text in self.close]  # each of those texts as its words

    def _forms(self, known: dict[str, str]) -> dict[frozenset, str]:
        """{a name's or an alias's words: its lift}, and the same with what the lift is done with said too. Words that two
        lifts share are neither's: "nordic curl (bodyweight)" is a nordic curl, and "plank hold" a plank. One word alone is too
        little to go by, and so is any for an activity: a bike may be one in a gym or one on a road."""
        said, more = {}, {}
        for text, name in known.items():
            if name in exercises.BY_NAME and exercises.BY_NAME[name].kind == "cardio":
                continue
            said.setdefault(self.form(_split(text)), set()).add(name)
            row = exercises.BY_NAME.get(name)
            held = ("hold",) if row is not None and row.measures == ("weight", "time") else ()
            for kit in (*exercises.DONE_WITH.get(row.equipment, ()), *held) if row is not None else ():
                more.setdefault(self.form([*_split(text), *_split(kit)]), set()).add(name)
        return {form: next(iter(meant)) for form, meant in {**more, **said}.items() if len(meant) == 1 < len(form)}

    def _word(self, word: str, spelled: bool = False) -> list[str]:
        """One word as the listed names write it: itself, what it is an ending of (squatted, banded), the two it joins
        (skullcrusher), or, with spelled and when it is long enough to tell, the one it misspells."""
        if _SAID_AS.get((word,)) == []:  # a word that says nothing (holding) is no ending of one that does
            return [word]
        for ending in ("ed", "ing"):
            stem = word.removesuffix(ending)
            if stem != word and len(stem) > 2:
                for whole in (stem, stem + "e", stem[:-1] if stem[-1:] == stem[-2:-1] else stem):
                    if whole in self.vocabulary:
                        return [whole]
        if word in self.vocabulary:
            return [word]
        if word in self.pairs:
            return self.pairs[word]
        near = difflib.get_close_matches(word, self.spelled, n=1, cutoff=MISSPELLED) \
            if spelled and len(word) >= LEAST_SPELLED else []
        return near or [word]

    def _joined(self, words: list[str]) -> list[str]:
        """The words with any two beside each other that a listed name writes as one put as one: body weight, dead lift."""
        out = []
        for word in words:
            if out and out[-1] + word in self.vocabulary:
                out[-1] += word
            else:
                out.append(word)
        return out

    def form(self, words: list[str], spelled: bool = False) -> frozenset[str]:
        """The words a name says, as one set: each as the list writes it, two that are written as one joined, and short forms
        and second names read by exercises.SAID_AS. spelled: a misspelled word read as the listed one, for a question about
        the name and never for an answer to it."""
        joined = self._joined([one for word in self._joined(words) for one in self._word(word, spelled)])
        meant = _instead(joined, _SAID_AS) or joined
        return frozenset(one for word in meant for one in self._word(word))

    def said(self, text, logging: bool) -> tuple[str | None, tuple | None]:
        """(the lift, the plain word) a name says by its words, as written and then as heard; one of the two at most. One word
        alone is never read as another it sounds like: a squad is asked about, and a goblet squad is a squat."""
        words = _split(text)
        for run in (words, _instead(words, _HEARD_AS)) if len(words) > 1 else (words,):
            form = self.form(run)
            hit, word = self.by_form.get(form), self.words_by_form.get(form)
            if word and (logging or not hit):
                return None, word
            if hit:
                return hit, None
        return None, None


@functools.lru_cache(maxsize=64)  # the lists of a kind, and those of the people logging now
def _lookup(names: tuple[str, ...]) -> _Lookup:
    return _Lookup(names)


def find_exercise(name, names: list[str], logging: bool = False) -> tuple[str | None, str | None, tuple[str, ...]]:
    """(the row reached, the plain word reached, that word's candidates among names). One of the first two at most.
    logging (log_lifts without exact): at each place a plain word first, a default's own name too, then a name, then
    an alias. Otherwise a name, an alias, then a plain word. The first place that reaches any of them wins. Text
    that is not a string, or far longer than any name, reaches nothing. Last, the person's own exercises by their words,
    as a listed one is found."""
    if not isinstance(name, str) or not _key(name) or len(_key(name)) > NAME_MAX:
        return None, None, ()
    own = _own_hit(name, names)  # the person's saved name, then an own exercise by its exact name (OWN)
    if own is not None:
        return own, None, ()
    look_names = tuple(_shared(names))
    look = _lookup(look_names)
    for place in _places(name):
        key = name_key(place)
        word = look.words.get(key)
        if logging and word:
            return None, word[0], word[1]
        hit = look.names.get(key) or look.aliases.get(key)
        if hit:
            return _kept_as(hit, look, names), None, ()
        if word:
            return None, word[0], word[1]
    hit, word = _said(name, look_names, logging)
    if hit or word:
        return (_kept_as(hit, look, names), None, ()) if hit else (None, *word)
    return _said(name, _own_among(names), logging)[0], None, ()


def _kept_as(hit: str, look: "_Lookup", names) -> str:
    """The lift a listed one is kept as: the person's own exercise whose name is a name of that lift, made before Spotter
    listed it, until they merge the two, so that one lift's sets never stand in two places; else the listed one."""
    held = set(names)
    return next((name for key, name in OWN.get().names().items() if name in held and look.aliases.get(key) == hit), hit)


@functools.lru_cache(maxsize=2048)
def _said(name: str, names: tuple[str, ...], logging: bool):
    """_Lookup.said, kept for a name sent again."""
    return _lookup(names).said(name, logging)


def _closest(name, names: list[str]) -> list[str]:
    """Up to 3 names close to what was sent: the person's own that it may misspell, then listed ones, over names and aliases,
    each lift once by its name."""
    key = _key(name) if isinstance(name, str) else ""
    if not key or len(key) > NAME_MAX:
        return []
    mine = {_key(n): n for n in _own_among(names)}
    near = [mine[k] for k in difflib.get_close_matches(key, list(mine), n=CLOSE_SHOWN, cutoff=MISSPELLED)]
    return [*near, *_close_to(key, tuple(_shared(names)))][:CLOSE_SHOWN]


@functools.lru_cache(maxsize=1024)
def _close_to(key: str, names: tuple[str, ...]) -> tuple[str, ...]:
    """_closest's search, kept for a name sent again: an import or a session may send one name many times."""
    close = _lookup(names).close
    found = difflib.get_close_matches(key, list(close), n=CLOSE_SHOWN * 4, cutoff=0.5)
    return tuple(dict.fromkeys(close[c] for c in found))[:CLOSE_SHOWN]


def _named_within(name, names: list[str]) -> list[str]:
    """The lift that some of the words sent name, as "paused bench" holds a bench press: by the longest run of them, less
    than all, a plain word's default for a plain word; of two as long the later one, since the lift is said last. [] when
    none does."""
    look, key = _lookup(tuple(_shared(names))), _key(name) if isinstance(name, str) else ""
    words = re.split(r"[ /-]+", key) if len(key) <= NAME_MAX else []
    for size in range(len(words) - 1, 0, -1):
        for start in range(len(words) - size, -1, -1):
            run = name_key(" ".join(words[start:start + size]))
            hit = look.names.get(run) or look.aliases.get(run) or next(iter(look.words.get(run, ("", ()))[1]), None)
            if hit:
                return [hit]
    return []


def either(items) -> str:
    """'A', 'A or B', 'A, B or C'."""
    items = list(items)
    return ", ".join(items[:-1]) + " or " + items[-1] if len(items) > 1 else "".join(items)


def match_exercise(name, names: list[str]) -> tuple[str | None, list[str]]:
    """A name as written, outside log_lifts (find_exercise): (the row's name, []) for a name or an alias, in any case,
    spacing or plural. A plain word that is not a name gives (None, its candidates); any other miss up to three close
    names, and a name far longer than any on the list none, without searching."""
    hit, word, candidates = find_exercise(name, names)
    if hit:
        return hit, []
    if word:
        return None, list(candidates)
    return None, _closest(name, names)


OFFER: contextvars.ContextVar[str | None] = contextvars.ContextVar("own_offer", default=None)
OWN_NAME_MAX = 64  # an own exercise's name: migrations/exercise_v2.NAME_LENGTH


@contextlib.contextmanager
def offering(field_words: str):
    """OFFER as field_words for the block (how the call sends a name to keep, with {name} where the name goes, such as
    "details.own '{name}'"), then as it was."""
    token = OFFER.set(field_words)
    try:
        yield
    finally:
        OFFER.reset(token)


def keepable(name) -> str | None:
    """The name as an own exercise would keep it, its spaces folded, or None when it cannot be one: not text, on more
    than one line, longer than OWN_NAME_MAX, or holding no letter or number."""
    if not isinstance(name, str) or any(ch in name for ch in "\n\r\t"):
        return None
    kept = " ".join(name.split())
    if not 0 < len(kept) <= OWN_NAME_MAX or not name_key(kept) or not any(ch.isalnum() for ch in kept):
        return None
    return kept


# How alike a name of several words and a listed one are written when one is the other misspelled (difflib's ratio). One word
# goes by MISSPELLED: in a short one a single letter wrong is already more than this lets through.
NEARLY = 0.9


def new_name(name, names: list[str], kind: str = "lift") -> str | None:
    """The name as kept when it is of an exercise that is not there yet, so that a call needs no question first, else None. None
    for one of names and a plain word, for less than a name says (bike), for a name misspelled, a listed one or the person's
    own, and for a listed lift with a word of how it was done. For an activity (kind cardio), None for one that holds a listed
    activity, as a morning run does: which one it is decides its calories."""
    kept = keepable(name)
    if kept is None or any(find_exercise(name, names)[:2]) or name_key(name) in map(name_key, exercises.ACTIVITY_WORDS):
        return None
    words = _split(name)
    alike = NEARLY if len(words) > 1 else MISSPELLED
    # Whose words it may be less of: an activity's are an activity's (boxing is no box squat), a lift's may be of either.
    beside = {n for n in names if kind == "lift" or (own_row(n) or exercises.BY_NAME[n]).kind == kind}
    for held in (tuple(_shared(names)), _own_among(names)):
        look, near = _lookup(tuple(n for n in held if n in beside)), _lookup(held)
        said = look.form(words, spelled=True)
        if any(said <= text for text in look.texts) or \
                difflib.get_close_matches(_key(name), [*near.close, *near.words], n=1, cutoff=alike):
            return None
    if kind == "cardio":
        listed = [n for n in _shared(names) if n in beside]
        return None if exercises.ACTIVITY_WORDS.keys() & set(words) or _named_within(name, listed) else kept
    return None if exercises.HOW_WORDS.intersection(words) and _named_within(name, names) else kept


@functools.lru_cache(maxsize=1)
def _muscle_words() -> dict[str, frozenset[str]]:
    """{a word for a part of the body, as a name says it: its muscles}: calf, tricep, back, leg."""
    parts = {**{m: (m,) for m in exercises.MUSCLE_NAMES}, **exercises.AREAS,
             **{word: tuple(m for area in areas for m in exercises.AREAS[area]) for word, areas in exercises.WIDER.items()}}
    return {_instead([key], _HEARD_AS)[0]: frozenset(muscles) for word, muscles in parts.items() if " " not in (key := name_key(word))}


@functools.lru_cache(maxsize=8)
def _ending(names: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """{the last word of a listed lift: every listed lift that ends in it}."""
    ending: dict[str, tuple[str, ...]] = {}
    for name in names:
        last = _split(name)[-1]
        ending[last] = (*ending.get(last, ()), name)
    return ending


def kind_of(name, names: list[str]) -> str | None:
    """The listed lift a new name is a kind of, by its own words, for its muscles alone (linked_lift): the longest run of them
    that ends the name, but for how it was done, and names a lift. An axle deadlift is a deadlift, and a bench hop is no bench
    press. A plain word is its first lift when that is the lift's own name, or all of its lifts work what that one is for (a
    dumbbell press may be of the chest or the shoulders). One word alone counts when its lift works what each listed lift
    ending in it is for, and they are done with more than one kind of equipment: a finger curl is not known to be of the
    biceps, since a leg curl is of the leg, nor a leg swing to be a kettlebell's. None when no lift ends it, when the words
    before hold another, and when one of them is a muscle that lift does not work (calf row)."""
    words, shared = _split(name), _shared(names)
    while words and words[-1] in exercises.HOW_WORDS:
        words = words[:-1]

    def named(run: list[str]) -> tuple[str, ...]:
        hit, _, candidates = find_exercise(" ".join(run), shared, logging=True)
        return (hit,) if hit else candidates
    start = next((n for n in range(1, len(words)) if named(words[n:])), None)
    if start is None or any(named(words[a:b]) for a in range(start) for b in range(a + 1, start + 1)):
        return None
    lift, *others = named(words[start:])
    works, main = set(exercises.MUSCLES.get(lift, {})), exercises.BY_NAME[lift].primary_muscles[0]
    alone = len(words) - start == 1
    alike = _ending(tuple(shared)).get(words[-1], ()) if alone else ()
    if alone and len({exercises.BY_NAME[each].equipment for each in (lift, *alike)}) < 2:
        return None
    if name_key(lift) != name_key(" ".join(words[start:])) and any(main not in exercises.MUSCLES[o] for o in others) or \
            any(exercises.BY_NAME[other].primary_muscles[0] not in works for other in alike):
        return None
    return lift if all(_muscle_words()[w] & works for w in words[:start] if w in _muscle_words()) else None


def _hint(close: list[str]) -> str:
    return f"Closest names: {', '.join(close)}." if close else "No close name found."


def unknown_exercise(name, names: list[str], where: str = "", logging: bool = False) -> dict:
    """The refusal of a name that reaches no one row. A plain word: it names more than one lift, ask which (decision
    28). Any other: not clear yet, with the close names, and never that Spotter lacks it (2026-12-28); in log_lifts (logging) the fix asks the person or a
    search, elsewhere it asks for a listed name. With OFFER set and the person's own list loaded (OWN), a name an own
    exercise could take is offered as one, only on the person's say (agent_text.OWN_OFFER). A lift said to log takes
    details of its own: the one that some of its words name comes first there, and where the other words go is said."""
    _, word, candidates = find_exercise(name, names)
    if word:
        return error("unknown_exercise", f"{where}'{quote(name)}' names more than one lift.",
                     f"Ask the person which: {either(candidates)}.", closest=list(candidates))
    close = _closest(name, names)
    hint = _hint(close)
    asks = f"{where}'{quote(name)}' is not clear yet."
    kept = keepable(name) if OFFER.get() is not None and OWN.get().user_id is not None else None
    if kept is not None:
        from app import agent_text  # the folded surface's words: OFFER is set only there
        if logging and OFFER.get() == agent_text.OWN_LOG_FIELD:
            close = list(dict.fromkeys([*_named_within(name, names), *close]))
            hint = f"{_hint(close)} {agent_text.HOW_DONE}"
        return error("unknown_exercise", asks,
                     agent_text.OWN_OFFER.format(hint=hint, name=kept, field=OFFER.get().format(name=kept)),
                     closest=close, own=kept)
    fix = "Ask the person which lift it is, or search list_exercises." if logging else \
        "Use a name exactly as list_exercises gives it."
    return error(
        "unknown_exercise",
        asks,
        f"{hint} {fix}",
        closest=close,
    )


def number(value, kind, field: str, where: str = "") -> tuple[float | int | None, dict | None]:
    """A finite number (kind float, kept at 2 dp, halves away from zero) or a whole one (kind int), else an error.
    `where` names the place, such as "Set 3", in the message and the fix. It checks no range: a caller with one
    checks it on to_float(value), unrounded, as check_session does."""
    at_m = f"{where}: " if where else ""
    at_f = f" on {where.lower()}" if where else ""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, error("missing_field", f"{at_m}{field} is missing.", f"Give {field}{at_f}.")
    parsed = to_float(value)
    if parsed is None:
        return None, error("not_a_number", f"{at_m}{field} '{quote(value)}' is not a number.",
                           f"Give {field}{at_f} as a number.")
    if kind is int:
        if parsed != int(parsed):
            return None, error("not_a_whole_number", f"{at_m}{field} must be a whole number.",
                               f"Give {field}{at_f} as a whole number.")
        return int(parsed), None
    return keep(parsed, 2), None


def _kind_key(name: str) -> str:
    return " ".join(name.replace("_", " ").split()).casefold()


def match_kind(name) -> tuple[str | None, dict | None]:
    """A measurement kind from what the caller sent: case, spaces and underscores forgiven
    ("Waist", "resting hr"), meaning not. Otherwise invalid_kind, with the list and the closest."""
    by_key = {_kind_key(k): k for k in MEASUREMENTS}
    key = _kind_key(name) if isinstance(name, str) else ""
    if key in by_key:
        return by_key[key], None
    close = difflib.get_close_matches(key, list(by_key), n=3, cutoff=0.6) if 0 < len(key) <= NAME_MAX else []
    kinds = ", ".join(MEASUREMENTS)
    hint = f" Closest: {', '.join(by_key[c] for c in close)}." if close else ""
    return None, error("invalid_kind", f"'{quote(name)}' is not a kind of measurement.",
                       f"Use one of: {kinds}.{hint}", closest=[by_key[c] for c in close])


def measurement_value(kind: str, value) -> tuple[float | int | None, dict | None]:
    """A value for this kind: in its range, a whole number where the kind counts, else 2 dp."""
    unit, lo, hi, whole = MEASUREMENTS[kind]
    in_unit = "" if unit == kind else f" in {unit}"
    limits = span(lo, hi, UNIT_QUANTITIES[unit])
    fix = f"Give {KIND_WORDS[kind].lower()}{in_unit}, {limits}" + (", a whole number." if whole else ".")
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, error("missing_field", "value is missing.", fix)
    number = to_float(value)
    if number is None:
        return None, error("invalid_field", f"value '{quote(value)}' is not a number.", fix)
    if whole and number != int(number):
        return None, error("invalid_field", f"{kind} must be a whole number, not {as_sent(value)}.", fix)
    if not lo <= number <= hi:
        return None, error("invalid_field", f"{kind} {as_sent(value)} {unit} is outside {limits}.", fix)
    return (int(number) if whole else keep(number, 2)), None


def bounded(field: str, value, where: str = "") -> tuple[float | int | None, dict | None]:
    """A number for one of the NUMBERS fields: in its range and kept its way, else an error.
    `where` names the place, such as "Entry 2", in the message."""
    lo, hi, how = NUMBERS[field]
    at = f"{where}: " if where else ""
    # A range of minutes reads as whole minutes ("1 to 600"), not as a session's m:ss.
    limits = span(lo, hi, "week_minutes" if field == "minutes" else NUMBER_QUANTITIES[field])
    on = f" on {where.lower()}" if where else ""
    if how == "round":  # any number is taken, and kept whole: the fix says both (inputs.md decision 14)
        fix = f"Give {field} as a number from {limits}{on}: it is kept as a whole number."
    else:
        fix = f"Give {field} as {'a whole number' if how == 'whole' else 'a number'} from {limits}{on}."
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, error("missing_field", f"{at}{field} is missing.", fix)
    number = to_float(value)
    if number is None:
        return None, error("invalid_field", f"{at}{field} '{quote(value)}' is not a number.", fix)
    if how == "whole" and number != int(number):
        return None, error("invalid_field", f"{at}{field} must be a whole number, not {as_sent(value)}.", fix)
    if not lo <= number <= hi:  # the number as sent, unrounded: 5000.4 kcal is outside, never kept as 5000
        return None, error("invalid_field", f"{at}{field} {as_sent(value)} is outside {limits}.", fix)
    if how == "second":
        return kept_minutes(number), None
    return (int(keep(number, 0)) if how in ("whole", "round") else keep(number, how)), None


# Letters that draw nothing: the Hangul fillers and the blank Braille pattern.
BLANK_LETTERS = frozenset(map(chr, (0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800)))


def visible(value: str) -> bool:
    """True when the text holds a character a person can see: not only spaces, format characters (Cf) such as a
    zero-width space or a word joiner, marks with nothing to sit on (Mn, Me) and BLANK_LETTERS."""
    return any(not ch.isspace() and ch not in BLANK_LETTERS and unicodedata.category(ch) not in ("Cf", "Mn", "Me")
               for ch in value)


def required_text(value, field: str, where: str = "", limit: int | None = None) -> tuple[str | None, dict | None]:
    """Free text that must be there: 1 to `limit` characters (left out: TEXT_LIMITS[field]), through text(). Text of
    only invisible characters (visible) is missing."""
    at = f"{where}: " if where else ""
    most = TEXT_LIMITS[field] if limit is None else limit
    kept, err = text(value, field, most)
    if err:
        return None, {**err, "message": at + err["message"]}
    if not visible(kept):  # nothing, or only invisible characters such as a zero-width space (owner's question 3)
        return None, error("missing_field", f"{at}{field} is missing.", f"Give {field}, 1 to {most} characters.")
    return kept, None


def portion(value, where: str = "") -> tuple[str | None, dict | None]:
    """A food entry's portion, as a log and an edit both read it (logic-audit.md, R6): nothing, a blank or only
    invisible characters is no portion, (None, None); anything else is required_text's own answer, a refusal such
    as too long included. On an edit no portion clears it."""
    kept, err = required_text(value, "portion", where)
    if err and err["error"] == "missing_field":
        return None, None
    return kept, err


NOT_LOGGED = "Nothing was logged."  # ends a fix, of a call of one


def portion_missing(where: str) -> dict:
    """An estimate sent with no portion (macros-and-asking.md, decision 6): nothing is written, and the fix asks the
    person once. where names the entry, such as "Entry 2"."""
    return error("missing_field", f"{where}: portion is missing for an estimate.",
                 f"Ask the person once how much they had, then send it as portion in {where.lower()}, in their words. "
                 + NOT_LOGGED)


def meal_in_a_meal(where: str) -> dict:
    """An item a saved meal does not take: a meal inside a meal (macros-and-asking.md, decision 10)."""
    return error("invalid_field", f"{where} is a saved meal itself.", "Send that meal's foods as items instead.")


def match_meal(name, where: str = "") -> tuple[str | None, dict | None]:
    """A meal slot: case and spaces forgiven (" Lunch "), meaning not."""
    key = " ".join(name.split()).casefold() if isinstance(name, str) else ""
    if key in MEALS:
        return key, None
    at = f"{where}: " if where else ""
    return None, error("invalid_field", f"{at}meal '{quote(name)}' is not a meal.",
                       f"Use one of: {', '.join(MEALS)}, or leave meal out and the person's clock picks it.")


def entry_date(value, today: date, noun: str = "entries") -> tuple[date | None, dict | None]:
    """The date an entry happened on. Blank means today. Never after today, and never more than
    two years (OLDEST_DAYS) before it."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return today, None
    parsed = to_date(value)
    if parsed is None:
        return None, error("invalid_date", f"date '{quote(value)}' is not a date.",
                           "Give the date as YYYY-MM-DD, or leave it out for today.")
    if parsed > today:
        return None, error("date_in_future", f"date {parsed.isoformat()} is after today ({today.isoformat()}).",
                           f"Log only {noun} that have happened: use today or an earlier date. {TODAY_NOTE}")
    if parsed < today - timedelta(days=OLDEST_DAYS):
        return None, error("date_too_old", f"date {parsed.isoformat()} is more than 2 years ago.",
                           f"Log {noun} from the last 2 years only. Check the year.")
    return parsed, None


def changed_date(value, today: date, noun: str = "entries") -> tuple[date | None, dict | None]:
    """The date an edit moves an entry to, whatever its kind. An edit that names a date has to give one: a log with
    none means today, but the entry already has its day, so a blank here is refused and never moves it."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, error("invalid_date", "date is empty.", "Give the date as YYYY-MM-DD.")
    return entry_date(value, today, noun)


def measures_of(name) -> tuple[str, ...]:
    """What a set of this lift records, from the list's own row (app.exercises), or for the person's own lift from its
    row (OWN_MEASURES). A name not on the list, a retired row's among them, records weight and reps, as every lift did
    before."""
    own = own_row(name)
    if own is not None:
        return OWN_MEASURES.get(own.records, ("weight", "reps"))
    row = exercises.BY_NAME.get(name) if isinstance(name, str) else None
    return row.measures if row is not None else ("weight", "reps")


def records(name) -> str:
    """What a set of this lift records, in words: reps, time, or distance and time. These words are keys (NEEDED,
    routines.ASK_FOR) and a refusal's words: they never say a side."""
    return RECORDS.get(measures_of(name), "reps")


A_SIDE = " a side"  # a lift done one side at a time (sides each): its reps, time or distance are one side's


def records_listed(row) -> str | None:
    """What a set of this list row records, as list_exercises gives it: RECORDS' words, with " a side" for a lift done
    one side at a time: "reps a side", "time a side", "distance and time a side". None for a row whose measures RECORDS
    does not hold (cardio). Built on the owner's pending pick A (exercise-list.md, note of 2026-11-19, C4f)."""
    what = RECORDS.get(row.measures)
    return None if what is None else what + (A_SIDE if row.sides == "each" else "")


def takes_help(name) -> bool:
    """Whether this lift's weight is help, a minus weight: Assisted Pull-Up and Assisted Dip (decision 9). Never the
    person's own lift."""
    row = exercises.BY_NAME.get(name) if isinstance(name, str) and own_row(name) is None else None
    return row is not None and row.key in HELP_LIFTS


def takes_lift_goal(name) -> bool:
    """Whether a lift goal (an estimated max) can be set on this lift: it records weight and reps, and its weight is
    no help. A hold, a carry, a sled, a band lift or an assisted lift gives no estimated max (exercise-list.md R10,
    note (bf)). The Goals page offers only these lifts."""
    measures = measures_of(name)
    return "weight" in measures and "reps" in measures and not takes_help(name)


def weight_range(name) -> tuple[float, float]:
    """The weight a set of this lift takes, in kg: -200 to 0 on the two assisted lifts, else 0 to 500 (R6)."""
    return HARD_RULES["help_kg"] if takes_help(name) else HARD_RULES["weight_kg"]


# A lift whose own body or band is the load (exercises.LOAD_TYPES), and a name that says a weight was added.
NO_LOAD_TYPES = ("bodyweight", "band")
_ADDED = re.compile(r"\b(?:weighted|loaded)\b", re.IGNORECASE)


def needs_no_load(name, raw="") -> bool:
    """Whether a set of this lift with no weight sent was done with none added: a bodyweight or a band lift, an own
    exercise by the lift it is a kind of (linked_lift). Never an assisted lift, whose number is the help, nor a lift
    sent as weighted (raw, the name as sent): there a weight was left out. An own hold, stretch or walk (time, or distance and
    time) had none either, when none was said."""
    own = own_row(name)
    if own is not None and own.records not in (None, "reps"):
        return not _ADDED.search(str(raw))
    row = exercises.BY_NAME.get(linked_lift(name))
    return (row is not None and row.load_type in NO_LOAD_TYPES and row.key not in HELP_LIFTS
            and not _ADDED.search(str(raw)))


def _without_band(name) -> str | None:
    """The lift with a weight that a band lift is the same movement as: its family's first, or None when it has none."""
    row = exercises.BY_NAME.get(name)
    first = exercises.FAMILIES[row.family][0] if row is not None and row.family else None
    return first.name if first is not None and "weight" in first.measures and first.load_type != "bodyweight" else None


def _set_weight(row: dict, n: int, where: str, name, band: bool, pounds: bool,
                free: bool = False) -> tuple[float | None, list[dict]]:
    """A set's weight, checked by its lift (R6): (weight in kg, errors). A band set takes none above 0, and none sent
    stores 0; free: so does this one's none (needs_no_load). A minus weight is help on the two assisted lifts only.
    Every other lift takes 0 to 500 kg."""
    sent_in, value, err = (one_of(row, "weight_kg", "weight_lb", where, needed=not (band or free)) if pounds
                           else ("weight_kg", row.get("weight_kg"), None))
    if err:
        return None, [err]
    if sent_in is None:  # a band set with no weight sent, or a free one
        return 0.0, []
    weight, err = number(value, float, "weight_kg", where)
    kg = to_float(value) if err is None else None  # unrounded: -0.01 lb is refused, never 0 kg
    lo, hi = weight_range(name)
    sent = as_sent(row.get("weight_kg"))  # as sent: a huge number stays short (quote cuts it)
    tail = ""
    if err is None and band and kg != 0:  # any weight but 0, a minus one too: a band has none
        # log_lifts takes no weight on a band; the import's weight is required, so it is sent as 0 there.
        fix = (f"Leave the weight out on set {n}: a band set stores 0 kg." if pounds
               else f"Send weight 0 on set {n}: a band set stores 0 kg.")
        beside = _without_band(name)
        if beside:
            fix += f" If a band was added to a weight, log {beside} with that weight, and the band as the set's setup."
        return None, [error("invalid_field", f"{where}: {name} records reps, not weight.", fix)]
    if err is None and takes_help(name):
        tail = ": the help as a minus weight"
        if not lo <= kg <= hi:
            err = error("weight_out_of_range", f"{where}: weight {sent} kg is outside {span(lo, hi, 'weight_kg')} kg.",
                        f"Give weight_kg on set {n} from {span(lo, hi, 'weight_kg')}{tail}.")
    elif err is None and name is not None and kg < 0:
        err = error("weight_out_of_range",
                    f"{where}: a minus weight is help, on Assisted Pull-Up or Assisted Dip only.",
                    f"Give weight_kg on set {n} from {lo} to {hi} (0 for bodyweight).")
    elif err is None and not lo <= kg <= hi:
        err = error("weight_out_of_range", f"{where}: weight {sent} kg is outside {lo} to {hi} kg.",
                    f"Give weight_kg on set {n} from {lo} to {hi} (0 for bodyweight).")
    if err and sent_in == "weight_lb":
        err = in_unit(err, "weight_lb", row["weight_lb"], (lo, hi), "weight_kg", where, tail)
    return (None, [err]) if err else (weight, [])


# A set's reps, time and distance: (kind, the error code of its range, the words after the range in a fix).
SET_NUMBERS = {"reps": (int, "reps_out_of_range", ""), "time_s": (int, "time_out_of_range", ", in seconds"),
               "distance_m": (float, "distance_out_of_range", ", in metres")}
NEEDED = {"reps": "reps", "time": "time_s", "distance and time": "distance_m"}  # the field a set must have


def _set_numbers(row: dict, n: int, where: str, name) -> tuple[dict, list[dict]]:
    """A set's reps, time_s and distance_m, checked by what its lift records (R6): ({field: value or None}, errors).
    A lift of weight and reps, or a band's, needs reps; a hold needs time_s; a carry or a sled needs distance_m and
    takes time_s. A field the lift does not record is invalid_field. A name not matched has its numbers checked for
    their ranges alone, and reps is needed when no time or distance is sent."""
    sent = [f for f in SET_NUMBERS if row.get(f) is not None and not (isinstance(row[f], str) and not row[f].strip())]
    errors = []
    if name is None:
        allowed, needed = set(SET_NUMBERS), (None if sent else "reps")
    else:
        what = records(name)
        measures = measures_of(name)
        allowed = {f for f, word in (("reps", "reps"), ("time_s", "time"), ("distance_m", "distance"))
                   if word in measures}
        needed = NEEDED[what]
        errors = [error("invalid_field", f"{where}: {name} records {what}, not {SET_FIELD_WORDS[f]}.",
                        f"Send {needed} on set {n}.") for f in sent if f not in allowed]
        if errors:
            needed = None  # the fix already says what to send
    out = {}
    for field, (kind, code, tail) in SET_NUMBERS.items():
        out[field] = None
        if field not in allowed or (field not in sent and field != needed):
            continue
        value, err = number(row.get(field), kind, field, where)
        lo, hi = HARD_RULES[field]
        if err is None and not lo <= to_float(row.get(field)) <= hi:  # unrounded, as a weight is
            shown = span(lo, hi, "count")
            err = error(code, f"{where}: {field} {as_sent(row.get(field))} is outside {shown}.",
                        f"Give {field} on set {n} from {shown}{tail}.")
        if err:
            errors.append(err)
        else:
            out[field] = value
    return out, errors


PICK_FIX = "Ask the person which, then send that name with exact true."  # pick_lift's fix (R4)
GOAL_PICK_FIX = "Ask the person which, then send that name."  # set_goal's pick_lift: a name is exact there


def pick_refusal(where: str, raw, logged: list[str], last: dict, fix: str, **extra) -> dict:
    """pick_lift (R4): the word as sent could be each of these logged lifts, each with its last date. where is the
    message's opening, such as "Set 2: ", or "" for none."""
    return error("pick_lift", f"{where}'{quote(raw)}' could be "
                 f"{either(f'{c} (last {last[c].isoformat()})' for c in logged)}.",
                 fix, candidates=[{"name": c, "last": last[c].isoformat()} for c in logged], **extra)


def goal_lift(raw, candidates: tuple[str, ...], last: dict) -> tuple[str | None, dict | None]:
    """set_goal's history step for a plain word (exercise-list.md, note (bp)), as log_lifts' over the candidates a lift
    goal can take (takes_lift_goal): with two or more of them logged, (None, pick_lift with those, field exercise);
    with one logged, that one; with none logged, the first in list order, the default when it takes a goal; with none
    that takes a goal at all, the first candidate, which then gets its own refusal (R10). last is
    {name: date of its latest live session} for the logged candidates."""
    taking = [c for c in candidates if takes_lift_goal(c)]
    logged = [c for c in taking if c in last]
    if len(logged) >= 2:
        return None, pick_refusal("", raw, logged, last, GOAL_PICK_FIX, field="exercise")
    if logged:
        return logged[0], None
    return (taking[0] if taking else candidates[0]), None


def _minus(row: dict) -> bool:
    """Whether the set sends a weight below 0, in kg or lb: help. Read before the weight's own checks, so anything that
    is not a number reads as no minus weight and is refused there in its own words. Never raises."""
    for field in ("weight_kg", "weight_lb"):
        if _given(row.get(field)) and not isinstance(row.get(field), bool):
            weight = to_float(row.get(field))
            return weight is not None and weight < 0
    return False


def _fits(name: str, row: dict) -> bool:
    """Whether a candidate's numbers mean the same as the set as sent (contract exercise-list.md, note (i)): it records
    what was sent (reps, or the time and distance sent); it is no band lift, which only its own name or alias reaches;
    and it takes help if and only if the weight sent is below 0."""
    measures = measures_of(name)
    sent = {f for f in SET_NUMBERS if _given(row.get(f))}
    if "reps" in sent and "reps" not in measures:
        return False
    if ("time_s" in sent and "time" not in measures) or ("distance_m" in sent and "distance" not in measures):
        return False
    if measures == ("reps",):
        return False
    return takes_help(name) == _minus(row)


def _pick(word: str, candidates: tuple[str, ...], last: dict, row: dict) -> tuple[str | None, list[str]]:
    """The history step for a plain word in log_lifts (contract exercise-list.md, "Families and plain words", note
    (i)), over the candidates whose numbers fit the set as sent (_fits): with two or more of them logged, (None, those)
    and the person is asked; with one logged, (that one, []); with none logged, the first that fits in list order;
    with none fitting at all, the first candidate, which then gets its own refusal."""
    fitting = [c for c in candidates if _fits(c, row)]
    logged = [c for c in fitting if c in last]
    if len(logged) >= 2:
        return None, logged
    if logged:
        return logged[0], []
    return (fitting[0] if fitting else candidates[0]), []


def check_session(date_value, rows, names: list[str], today: date, pounds: bool = True,
                  reps_only: tuple[str, str] | None = None, logging: bool = False,
                  last_logged=None, no_load: bool = False) -> tuple[date | None, list[dict], dict | None]:
    """A lift session, checked. Every failure combined (see combine).

    Returns (session date, sets [{exercise, weight_kg, reps, time_s, distance_m}] with canonical names, None) or
    (None, [], error). A blank date means today. What a set takes comes from its lift's measures on the list
    (contract exercise-list.md R6): reps, a time, or a distance and a time; reps 1 to 100. Weight may be 0
    (bodyweight work), and is help, a minus weight, on the two assisted lifts only. Each set sends weight_kg or
    weight_lb, and a weight_lb is kept in kg (R9). pounds=False takes weight_kg alone, in the words it had before:
    the import's. reps_only, (the words after "records time: ", the fix), refuses a set of a lift that records no
    reps once a lift, its own checks left out: the import's sets are sets of reps (R11).

    Names (R5): an edit and the import take a name as written (match_exercise), and a plain word is refused with its
    candidates. logging=True is log_lifts': a set's plain word, a default's own name too, picks its lift from the
    candidates that fit the set (_fits: what it records, no band lift, help if and only if the weight sent is below
    0) and the person's history, unless the set sends exact true (R3). last_logged(names) -> {name: date} reads that
    history once for every candidate the call's words name: the latest live session date of each logged one. A set
    for which two or more fitting candidates are logged is refused as pick_lift, one refusal a word, at the first
    such set, with candidates [{name, last}], and that set's weight and numbers are not checked further (R4). Another
    set of the same word that fits only one logged lift, or none, is picked and checked as usual.

    no_load, asked for by the folded log alone: a lift that needs no added weight, sent with none, is 0 kg
    (needs_no_load). Left out, only a band's is, and every other set needs its weight.
    """
    errors = []
    session_date, err = entry_date(date_value, today, "sessions")
    if err:
        errors.append(err)
    rows = rows if isinstance(rows, list) else []
    lo, hi = SESSION_SETS
    if not lo <= len(rows) <= hi:
        errors.append(error("sets_count_out_of_range", f"The session has {len(rows)} sets. It needs {lo} to {hi}.",
                            f"Send one row per set, {lo} to {hi} rows: exercise, "
                            f"{'weight_kg or weight_lb' if pounds else 'weight_kg'}, reps."))
    rows = [row if isinstance(row, dict) else {} for row in rows[:hi]]
    raws = []  # each set's name as sent, stripped
    for row in rows:
        raw = row.get("exercise")
        raws.append(raw.strip() if isinstance(raw, str) else ("" if raw is None else raw))
    reached = [find_exercise(raw, names, logging=logging and row.get("exact") is not True) if raw else (None, None, ())
               for raw, row in zip(raws, rows)]
    words = {word: candidates for row, (_, word, candidates) in zip(rows, reached)
             if word and logging and row.get("exact") is not True}
    last = {}
    if logging and words and last_logged is not None:
        last = last_logged(sorted({c for candidates in words.values() for c in candidates}))
    sets, refused, asked = [], set(), set()
    for n, (row, raw_name, (name, word, candidates)) in enumerate(zip(rows, raws, reached), start=1):
        where = f"Set {n}"
        if not raw_name:
            errors.append(error("missing_field", f"{where}: exercise is missing.", f"Give an exercise name on set {n}."))
        elif word and logging and row.get("exact") is not True:
            name, logged = _pick(word, candidates, last, row)
            if name is None:
                if word not in asked:
                    asked.add(word)
                    errors.append(pick_refusal(f"{where}: ", raw_name, logged, last, PICK_FIX))
                continue
        elif name is None:
            errors.append(unknown_exercise(raw_name, names, f"{where}: ", logging=logging))
        if reps_only is not None and name is not None and "reps" not in measures_of(name):
            if name not in refused:
                refused.add(name)
                errors.append(error("invalid_field", f"{name} records {records(name)}: {reps_only[0]}", reps_only[1]))
            continue
        weight, found = _set_weight(row, n, where, name, measures_of(name) == ("reps",) if name else False, pounds,
                                    no_load and name is not None and needs_no_load(name, raw_name))
        errors += found
        numbers, found = _set_numbers(row, n, where, name)
        errors += found
        sets.append({"exercise": name, "weight_kg": weight, **numbers})
    if errors:
        return None, [], combine(errors)
    return session_date, sets, None

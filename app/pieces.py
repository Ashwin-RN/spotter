"""The one list the page, its link, the answers and the words an assistant reads are built from, with the reader of an ask,
the reader and writer of a link, and the rule that joins pieces. An ask is 1 to 10 names and a time; the first is its subject.

It is pure: no database, no request, no clock. today is always handed in.

A piece is one source of facts about one thing. Nobody outside the code meets the word. One row in PIECES adds one: its
name is then read, linked, compared and joined with nothing else changed here. What a row does not give is optional: a
second word for it (ALSO), and the groups it holds inside a day (GROUPS). A question asked of one thing, which is neither
another thing nor a group of its days, is one row in ANSWERS, and its reader one in page_reads' readers().

A link's name for a thing is one text, used everywhere in this module and handed to its callers:

    waist   lift:bench-press   lift:own:41   activity:run   activity:outdoor-run   area:thighs   goal:12
    food:2026-12-22            that day's own
    lift:bench-press~sleep     one by another
    food~workouts:day-after    one on the day after another; two-days-after, or next-session for its own next session
    food~sleep:under-6         by a limit the person names: under, over, from (6 or more) or upto (6 or less), in the unit
                               the figure is kept in
    food~on:2026-11-01.2026-11-30   the page's period against other days; ~before, against as long a time just before it
    food~break                 since the record last broke off, against before it
    lift:bench-press~at:120    the days on which it may get to a figure, in the unit it is kept in
    activity:run~at:25-over-5  the days on which it may take 25 minutes over 5 km
    weight~to-2027-03-01       the figure it may get to by a day
    protein~per-kilo           an answer of its own about one thing: a row of ANSWERS adds one
    activity:run~gear          by the words said of its entries (shapes.DETAILS); gear:cardio-812, by those of one entry
    lift:bench-press~first-last:from-100kg   the first and the last time, by a limit with its unit after it
    lift:bench-press~start:over-18:30   one of those by a limit on the clock, ~rest:under-90 on seconds of rest
    -food                      left out

A lift or an activity goes by its key on Spotter's list, which never changes once it is there, or by its id when it is
the person's own; run, walk, cycle and swim are every activity of that category. So a link never holds a word the person
made up: query refuses to write one, and read_link reads none.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from difflib import get_close_matches
from functools import lru_cache, partial
from urllib.parse import unquote

from app import exercises, formatting, links, rules, shapes

PERIODS: dict[str, int | None] = {"1w": 7, "4w": 28, "12w": 84, "1y": 364, "all": None}
MARKS, NAMES_MAX, LINK_MAX, PICKED = 60, 10, 480, 4  # PICKED: the strips a ready page picks
SPAN = "12w"  # the period when none is said and the subject brings none


@dataclass(frozen=True)
class Piece:
    """name: the link's name for it, for good (OLD holds what one was called before). about: person, area, lift, activity,
    goal or day. along: time, body, groups or nothing. source: "where a day's own comes from | where a period's does", none
    for a half it does not have. daily: what a comparison can do with its number a day: level (averaged), amount (added up
    in a day), happens (counted, on the days it is there), or None. edits: the entry kinds changed in it, its main one
    first: what is worked out from sets is changed by lift_session. empty: its sentence when nothing was ever logged.

    What else is true of a thing, each with what holds for one that says nothing of it:
    unit: what its figure of a day is kept in. None: it is only counted, or, a lift's, the record says what it goes by.
    by_unit: whether that unit alone says it, as 80 kg says body weight.
    least: its least change that matters, in its unit; part: the same as a part of its usual figure. With neither it has
    none, and nothing is claimed of it. least_of: the one figure that is of, for a thing that goes by several.
    ahead: the unit of what is given of the days to come: a figure by a day and the days of a figure, or, in min, a time
    over a distance. None: they are not given.
    night: whether a day's figure is of the night before it. plural: whether its name is more than one, so that every verb
    after it is: "steps tend", "carbs leave out". called: its name as a person reads it, where the link's word
    would say what was not measured. silent: what a week holds of what is done, where the week is known and this is
    not."""
    name: str
    about: str
    along: str
    source: str
    daily: str | None
    edits: tuple[str, ...]
    empty: str
    unit: str | None = None
    by_unit: bool = False
    least: float | None = None
    part: float | None = None
    least_of: str | None = None
    ahead: str | None = None
    night: bool = False
    plural: bool = False
    called: str | None = None
    silent: str = "training said with no details"


NO_DAY = "none"  # a source's first half: the piece has no figure of one day
LEVELS = ("cm", "bpm")  # a measurement in one of these is a level; in any other unit it adds up over a day


def _measured(kind: str, **more) -> Piece:
    """A kind of measurement as a piece: what rules.MEASUREMENTS says of it, and more, what only this list does."""
    word, unit = rules.KIND_WORDS[kind].lower(), rules.MEASUREMENTS[kind][0]
    return Piece(rules.link_name(kind), "area" if kind in exercises.TAPE else "person", "time",
                 f"get_log measurements {kind} | get_data measurements {kind}",
                 "level" if unit in LEVELS else "amount", ("measurement",), f"No {word} logged yet.", unit=unit, **more)


# In the order a finished day has them.
PIECES: tuple[Piece, ...] = (
    Piece("food", "person", "time", "get_log food | get_data food kcal", "amount", ("food_entry",), "No food logged yet.",
          unit="kcal", by_unit=True, least=100),
    Piece("protein", "person", "time", "get_log food | get_data food protein_g", "amount", ("food_entry",),
          "No protein logged yet.", unit="g", least=10),
    Piece("carbs", "person", "time", "get_log food | get_data food carbs_g", "amount", ("food_entry",), "No carbs logged yet.",
          unit="g", plural=True),
    Piece("fat", "person", "time", "get_log food | get_data food fat_g", "amount", ("food_entry",), "No fat logged yet.",
          unit="g"),
    Piece("workouts", "person", "time", "get_log sessions | get_data lift_sessions sessions", "happens", ("lift_session",),
          "No workouts logged yet.", plural=True),
    Piece("sets", "person", "time", "none | get_data lift_sets sets", "amount", ("lift_session",), "No sets logged yet.",
          unit="sets", by_unit=True, plural=True),
    Piece("volume", "person", "time", "none | get_data lift_sets volume_kg", "amount", ("lift_session",),
          "No sets with a weight logged yet.", unit="kg", part=0.1),
    Piece("hard-sets", "person", "time", "none | reads_details.near_days", "amount", ("lift_session",),
          "No sets logged yet.", unit="sets", least=2, plural=True, called="sets with 3 or fewer left",
          silent="sets with no reps left said"),  # 3 reps left or fewer, of those it was said for
    Piece("lift", "lift", "time", "get_log sessions | lifts.moved", "level", ("lift_session",), "No sets of it logged yet.",
          part=0.04, least_of="estimated_max", ahead="kg"),
    Piece("cardio", "activity", "time", "get_log cardio | get_data cardio minutes", "amount", ("cardio_entry",),
          "No cardio logged yet.", unit="min", by_unit=True, part=0.1),
    Piece("activity", "activity", "time", "get_log cardio | get_data cardio minutes", "amount", ("cardio_entry",),
          "None of it logged yet.", unit="min", part=0.1, ahead="min"),
    # Worked out from what was said of workouts and cardio entries, so it is changed in those: it has no entry of its own.
    Piece("effort-minutes", "person", "time", "none | reads_labels.load_by_day", "amount", ("lift_session", "cardio_entry"),
          "No effort and length said of a workout yet.", part=0.15, plural=True),
    Piece("climbs", "activity", "time", "get_log climbs | context_activity.climbs_over_time", "happens", ("climb",),
          "No climbs logged yet.", plural=True),
    Piece("weight", "person", "time", "get_log weigh_in, readings, mean_kg | body.current", "level", ("bodyweight",),
          "No weigh-ins logged yet.", unit="kg", by_unit=True, part=0.005, ahead="kg"),
    *(_measured(kind, least=1, ahead="cm") for kind in exercises.TAPE),
    _measured("steps", by_unit=True, least=1000, plural=True),
    _measured("sleep_hours", by_unit=True, least=0.5, night=True),
    _measured("resting_hr", by_unit=True, least=3),
    _measured("water_ml", by_unit=True),
    # The scores, each a row of app/shapes.py, and a test of the person's own, by the id of one of its entries.
    *(Piece(kind.name, "person", "time", "get_log numbers | get_data numbers value", "level", ("number",),
            f"No {kind.label.lower()} scores yet.", unit=f"of {kind.top}", least=1) for kind in shapes.of(shapes.NUMBER) if kind.top),
    Piece("test", "person", "time", "get_log numbers | get_data numbers value", "level", ("number",), "None of it logged yet."),
    Piece("events", "person", "nothing", "get_log events | get_data events", None, ("event",),
          "Nothing said yet of an illness, a trip, a race, a training block or a change in the days."),
    Piece("goal", "goal", "time", "none | goals.goal_numbers", None, (), "No open goals yet."),
    Piece("muscles", "person", "body", "none | get_data lift_sets muscle", None, ("lift_session",),
          "No sets logged yet."),
    Piece("area", "area", "body", "none | areas.areas", None, ("lift_session", "measurement"), "Nothing logged for it yet."),
    Piece("days-said", "person", "nothing", "get_log kind_of_day | get_data days_said", None, ("day",),
          "No days said yet to be a rest day, or any other kind."),
    Piece("notes", "person", "nothing", "memory.own_notes | memory.own_notes", None, (), "No private notes yet."),
)
NAMED = ("lift", "activity", "goal", "area", "test")  # the pieces whose link name says which one

# The ready pages, each with its own period: day has its day, and goals run since each was set.
READY: dict[str, str | None] = {"day": None, "body": "12w", "progress": "12w", "goals": None, "trends": "4w"}
TITLES = {"day": "Today", "body": "Body", "progress": "Every lift", "goals": "Goals",
          "trends": "How you are doing"}
# A read that no piece holds: a ready page's own sentences, which lead it, and a question of the assistant's own.
LEADS = {name: Piece(name, "person", "nothing", "none | none", None, edits, "Nothing logged yet.") for name, edits in {
    "day": ("food_entry", "lift_session", "cardio_entry", "climb", "bodyweight", "measurement"),
    "body": ("measurement", "bodyweight", "lift_session"), "progress": ("lift_session",), "goals": (),
    "trends": ("bodyweight", "food_entry", "lift_session", "cardio_entry")}.items()}
QUESTION = Piece("question", "person", "nothing", "none | get_data", None, (), "Nothing logged that answers this.")

# What Spotter does not hold, each with its sentence. The only list of its kind: a page may say this in fixed words alone.
NOT_KEPT: dict[str, str] = {
    "pain": "Spotter keeps no pain scores.", "soreness": "Spotter keeps no soreness scores.",
    "stress": "Spotter keeps no stress scores.",
    "heart-rate-variability": "Spotter keeps no heart rate variability.",
    "blood-pressure": "Spotter keeps no blood pressure.", "body-fat": "Spotter keeps no body fat figure.",
    "muscle-mass": "Spotter keeps no muscle mass figure.",
    "blood-sugar": "Spotter keeps no blood sugar.", "heart-rate-zones": "Spotter keeps no heart rate zones.",
    "cycling-power": "Spotter keeps no power figure for a ride.", "cadence": "Spotter keeps no cadence.",
    "menstrual-cycle": "Spotter keeps no menstrual cycle.",
    "photos": "Spotter keeps no photos.",
}
NOT_KEPT_ALSO = {"hrv": "heart-rate-variability",
                 "body fat percentage": "body-fat", "bodyfat": "body-fat", "bp": "blood-pressure",
                 "glucose": "blood-sugar", "heart rate zone": "heart-rate-zones", "watts": "cycling-power",
                 "menstruation": "menstrual-cycle", "period": "menstrual-cycle", "progress photos": "photos"}

# What people ask for in words that name nothing here, each with what to do about it: the function that has it, the name to
# send, or that Spotter does not keep it. Only said beside a name that was not read, and never a way to read one.
_ROUTINES = "Routines, the program and what is planned come from get_routines."
ELSEWHERE: dict[str, tuple[str, ...]] = {
    _ROUTINES: ("routine", "program", "programme", "plan", "schedule", "planned"),
    "Saved foods and recipes come from find_food.": ("saved food", "recipe", "favourite food", "favorite food"),
    "The person's targets for a day or a week come from whoami.": (
        "target", "calorie target", "protein target", "macro target", "calorie goal", "protein goal", "macro goal"),
    "Send the lift by name, such as bench: its figure is the estimated max.": (
        "1rm", "one rep max", "max", "estimated max", "e1rm", "strength", "am i getting stronger"),
    "Reps are of one lift: send the lift by name, or get_data with area lift_sets.": ("reps", "rep", "rep range"),
    "Distance, pace and speed are of one activity: send it by name, such as running.": (
        "distance", "pace", "speed", "mileage", "miles", "kilometres", "kilometers", "km"),
    "Calories burned in cardio come from get_data, area cardio.": ("calories burned", "burned", "calorie burn"),
    "What was said of a set, a workout or a climb, such as effort, rest or style, comes from read_log, and so does when it "
    "began.": (
        "effort", "rpe", "rir", "perceived effort", "rest between sets", "rest time", "rest times", "time of day",
        "time of workouts", "elevation", "elevation gain", "hold type", "grip type"),
    "Spotter keeps no recovery score. Send what it can be told by, such as bench by sleep.": (
        "recovery", "readiness", "fatigue"),
    "Spotter keeps no vo2 max.": ("vo2", "vo2 max", "vo2max"),
    "Send food by workouts, or sleep by workouts: the days without training stand beside the others.": (
        "rest day", "off day", "training day", "gym day", "workout day", "non training day"),
    "Units, the time zone and other settings come from whoami.": ("settings", "unit", "time zone", "timezone"),
    "The names of exercises come from list_exercises.": ("exercise", "exercise list", "exercise names"),
    "What is in the record, by kind and from when, comes from what_is_logged.": (
        "my data", "data", "statistics", "stats", "what is logged", "what have i logged"),
    "For what is ahead, send bench to 120 kg, running 5 km in 25 minutes or weight in 8 weeks. What is planned comes from "
    "get_routines, and when a goal may be reached from goals.": (
        "tomorrow", "next week", "next month", "forecast", "prediction"),
    "Send what the question is about in show, and the time in over, such as 4w.": ("recently", "lately", "so far"),
}
# The same for what is read once it is said of one lift (ANSWERS): nothing else has it.
OF_ONE_LIFT: dict[str, tuple[str, ...]] = {
    "The next weight is of one lift: send next weight for bench, with the reps aimed for when they say them.": (
        "next weight",),
    "Left against right is of one lift: send bench left against right.": (
        "left side", "right side", "weaker side", "stronger side", "left", "right"),
}

# A name that was renamed (to its name now) or dropped (None). Every link lives for good, so a row is never taken out, and
# a name is never used again for something else. A key is a piece's or a ready page's name, or one thing's whole name, such
# as lift:old-key, for a lift that leaves the exercise list or takes another key. "measurements" is the word the assistant
# is given for the body, so a link it wrote by hand with that word opens.
OLD: dict[str, str | None] = {"measurements": "body"}

# The grading scales a link may name, as people write them. A scale is the person's own text, so any other has no link.
SCALES = ("V", "Font", "YDS", "French", "UIAA", "Ewbank", "WI", "M")

# ---------------------------------------------------------------- the words

# Other words for a name, by what they mean. A bare word is the narrow thing: "weight" is body weight, "chest" the tape.
ALSO: dict[str, tuple[str, ...]] = {
    "body": ("measurements", "body measurements", "body parts", "tape measurements"),
    "day": ("today",),
    "progress": ("lifts", "every lift", "all lifts"),
    "goals": ("all goals", "every goal"),
    "trends": ("summary", "recap", "overview", "review", "everything", "whole picture", "on track"),
    "food": ("calories", "calorie", "kcal", "meals", "eating", "nutrition", "diet", "food entries"),
    "cardio": ("cardio entries", "cardio sessions"), "sets": ("lift sets",),
    "carbs": ("carbohydrates",),
    "workouts": ("gym", "training", "lifting", "lift sessions", "gym sessions", "workout sessions"),
    "climbs": ("climbing",),
    "weight": ("body weight", "bodyweight", "weigh in", "weigh ins"),
    "resting-heart-rate": ("heart rate", "pulse", "rhr"),
    "notes": ("private notes",),
    **{kind.name: kind.finds for kind in shapes.of(shapes.NUMBER) if kind.top},
}
# A whole question that means a name. It is read as it is asked and is never what another text is near to: one more word in it
# asks something else, as "how was today" is not of the month.
AS_ASKED: dict[str, tuple[str, ...]] = {
    "trends": ("how am i doing", "how is it going", "how have i been doing", "how was my month", "what changed", "am i on track")}
# A word that folds onto another's: read as written, before the fold. "Weights" are lifted, "weight" is the person's.
AS_WRITTEN = {"weights": "workouts"}
SEVERAL = {"macros": ("protein", "carbs", "fat")}
# A plain word for every activity of one of the list's categories.
CATEGORIES = {"run": ("run", "running", "jog", "jogging", "ran"), "walk": ("walk", "walking", "walked"),
              "cycle": ("cycle", "cycling", "bike", "biking", "bike ride", "bike rides", "ride", "riding", "rode", "ridden"),
              "swim": ("swim", "swam", "swum")}
# Places people name, beside the areas and the 17 muscles.
PLACES = {"quads": "thighs", "hams": "thighs", "abs": "waist", "core": "waist", "calf": "calves", "lower body": "legs"}

# What a comparison can be by, beside a piece with a number a day. A group: what X itself holds inside a day.
FOOD_GROUPS = {"meal": ("meal",), "food": ("food",)}
SET_GROUPS = {"muscle": ("muscle", "muscle group"), "exercise": ("exercise", "lift")}
FOOD_NAMES = tuple(p.name for p in PIECES if "food_entry" in p.edits)
GROUPS: dict[str, dict[str, tuple[str, ...]]] = {
    **dict.fromkeys(FOOD_NAMES, FOOD_GROUPS), **dict.fromkeys(("sets", "volume"), SET_GROUPS),
    "cardio": {"activity": ("activity",)}}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAYS_SAID = (*WEEKDAYS, "weekend")  # weekend: Saturday and Sunday
SIDES: dict[str, tuple[str, ...]] = {
    "weekday": ("weekday", "week day", "day of the week", "day of week"), **{day: (day,) for day in DAYS_SAID},
    "bests": ("bests", "new bests", "personal bests", "records", "pr"), "calories": ("calories", "calorie", "kcal")}

NUMBERS = {"calories": "food"}  # a side's word that is a piece's own number of the day
_NUMBER_OF = {thing: number for number, thing in NUMBERS.items()}  # and the thing's word for it, as a side

SESSIONS = ("lift_session", "cardio_entry", "climb")  # the entries a session is


@dataclass(frozen=True)
class Lag:
    """How long after Y X is looked at, and how that is said. days: how many days after; None: at X's own next session, by all
    the days since the one before it. words: between the two names, "food the day after workouts". asked, before "after", and
    later, by itself: how people say it. by: what the days are counted by. group: a group of days, by what they are with or
    without, and none for one that is without. before: after a figure of Y's own day. settles: what would tell
    the days that nobody spoke for."""
    days: int | None
    words: str
    asked: tuple[str, ...] = ()
    later: tuple[str, ...] = ()
    by: str = ""
    group: str = "{}"
    none: str = "without"
    before: str = ""
    settles: str = "Naming the rest days would settle it."


SAME_DAY = Lag(0, "by")
# By what a side's name ends with. One row adds one.
LAGS: dict[str, Lag] = {
    "day-after": Lag(1, "the day after", ("day",), ("day after", "next day", "following day", "day later"),
                     ", by the day before", "after a day {}", before=" the day before"),
    "two-days-after": Lag(2, "two days after", ("2 days", "two days"),
                          ("two days after", "two days later", "2 days after", "2 days later"),
                          ", by the day two days before", "two days after a day {}", before=" two days before"),
    "next-session": Lag(None, "at the next session after", ("session", "workout", "time"), (),
                        ", by the days since the last one", "{} since the last session", "without any",
                        settles="What was done between two sessions is known only when each day between them is."),
}


# How people speak of a break.
BREAK_SAID = re.compile(r"\b(?:break|layoff|lay off|time off|time away|holidays?|vacation|(?:days?|weeks?|months?) off)$")
# A side that is a limit: a figure of the day under, over, at or over, and at or under a number, in the unit it is kept in.
WAYS = ("under", "over", "from", "upto")
_LIMIT = re.compile(rf"(.+):({'|'.join(WAYS)})-((?:0|[1-9][0-9]{{0,6}})(?:\.[0-9]{{0,3}}[1-9])?)", re.ASCII)
# A side that is a time: other days, as long a time just before the page's, or before the record last broke off.
BEFORE, BREAK = "before", "break"
_ON = re.compile(r"on:([0-9-]{10})\.([0-9-]{10})", re.ASCII)  # never a date after a colon: that is a thing's own day


_AHEAD = re.compile(r"at:({0})(?:-over-({0}))?|to-([0-9-]{{10}})".format(r"(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{0,3}[1-9])?"),
                    re.ASCII)


def ahead_to(name: str, by: str) -> tuple[float | None, float | None, date | None] | None:
    """A side that is yet to come, in three: the figure a thing may get to, the distance it is a time over, and the day it
    is asked about. None for a thing whose days to come are not given (Piece.ahead)."""
    found = _AHEAD.fullmatch(by)
    if not found:
        return None
    figure, over, day = found[1] and float(found[1]), found[2] and float(found[2]), found[3] and _iso(found[3])
    unit = piece(name).ahead
    if unit == "min":
        return (figure, over, None) if figure and over else None
    return (figure, None, day) if unit and over is None and (figure or day) else None


def limit(by: str) -> tuple[str, str, str] | None:
    """A side that is a limit, in three: what it is of, a word of WAYS and the number. None for any other."""
    found = _LIMIT.fullmatch(by)
    return (found[1], found[2], found[3]) if found else None


def days_against(by: str) -> tuple[date, date] | None:
    """The first and last day of a side that is other days, or None."""
    found = _ON.fullmatch(by)
    ends = (_iso(found[1]), _iso(found[2])) if found else (None, None)
    return ends if None not in ends and ends[0] <= ends[1] else None


def unit_of(name: str) -> str | None:
    """The unit a thing's figure of a day is kept in (Piece.unit), by its link name."""
    held = figure_of(name)
    return held and held.unit


def after(by: str) -> tuple[str, Lag]:
    """A side's name in two: what it is of, and the Lag its last word is, SAME_DAY when that is none of LAGS."""
    held, _, word = by.rpartition(":")
    return (held, LAGS[word]) if held and word in LAGS else (by, SAME_DAY)


def in_sessions(thing: Piece) -> bool:
    """Whether a thing is what a workout holds: lifting, cardio, climbs."""
    return bool(thing.edits) and thing.edits[0] in SESSIONS


def narrower(name: str) -> bool:
    """Whether a thing, by its link name, is of less than a whole workout, so that one with no details may have held some of
    it. New bests are, which no piece has (figure_of)."""
    thing = figure_of(name) or LEADS.get(name)
    return name == "bests" if thing is None else thing.name != "workouts" and in_sessions(thing)


def done(thing: Piece) -> bool:
    """Whether a thing is what is done on some days. A time with none of it is a 0, not a gap, when somebody spoke for that
    time. How well a lift goes is none of it: that is a level."""
    return thing.daily in ("amount", "happens") and in_sessions(thing)


def grows(thing: Piece) -> bool:
    """Whether a thing's figure of today is no whole day's yet: what adds up through a day. What is done is whole when it is
    logged, and so is the night before."""
    return thing.daily == "amount" and not done(thing) and not thing.night


def _key(text: str) -> str:
    """A word as every list here is read: rules.name_key, with _ as a space. Case, spaces, hyphens and plurals fold."""
    return rules.name_key(text.replace("_", " ").strip(" ?!"))


@dataclass(frozen=True)
class _Words:
    pieces: dict[str, Piece]
    meant: dict[str, tuple[str, ...]]  # a word's key: the names it means
    rows: tuple[Piece, ...]            # what they were built from


@lru_cache(maxsize=4)
def _built(rows: tuple[Piece, ...]) -> _Words:
    held = {p.name: p for p in rows}
    meant: dict[str, tuple[str, ...]] = {}

    def say(word: str, *names: str) -> None:
        if meant.setdefault(_key(word), names) != names:
            raise RuntimeError(f"{word!r} would mean both {meant[_key(word)]} and {names}.")

    for name in (*(n for n in held if n not in NAMED), *READY):
        say(name, name)
    for kind in rules.KIND_WORDS:
        say(kind, rules.link_name(kind))
    for name, words in (*ALSO.items(), *AS_ASKED.items()):
        for word in words:
            say(word, name)
    for word, names in SEVERAL.items():
        say(word, *names)
    for category, words in CATEGORIES.items():
        for word in words:
            say(word, f"activity:{category}")
    tapes = {_key(t) for t in exercises.TAPE}
    places = {**{a: a for a in (*exercises.AREAS, *exercises.WIDER)}, **{t: a for t, a in exercises.TAPE.items()},
              **{m: a for a, muscles in exercises.AREAS.items() for m in muscles}, **PLACES}
    for word, area in places.items():
        say(f"{word} area", f"area:{area}")
        if _key(word) not in tapes:  # a place with a tape of its name is the tape, unless "area" is said
            say(word, f"area:{area}")
    return _Words(held, meant, rows)


_last: list[_Words] = []


def _words() -> _Words:
    """The words of PIECES. Asked for every figure of every day, so PIECES is told by being the same list: to look it up by
    what it holds reads every row of it each time."""
    if not _last or _last[0].rows is not PIECES:
        _last[:] = [_built(PIECES)]
    return _last[0]


def piece(name: str) -> Piece:
    """The piece of a thing by its link name, with or without which one it is (test:3), a ready page's lead or QUESTION.
    KeyError for any other name."""
    name = name.partition(":")[0]
    return _words().pieces.get(name) or {**LEADS, QUESTION.name: QUESTION}[name]


def called(name: str) -> str:
    """The name of a thing as a person reads it: the link's word for it, or what its row has in place of that."""
    held = _words().pieces.get(name)
    return held and held.called or name.replace("-", " ")


# ---------------------------------------------------------------- one name

@dataclass(frozen=True)
class Want:
    """One name of an ask. name: a piece's or a ready page's. which: for lift and activity a key with hyphens or own:<id>,
    or an activity's category; for area an area, or a word of exercises.WIDER, which is all its areas together; for goal its
    id; else None. by: the other side of a comparison (grouping says what kind). day: that day's own, whatever the ask's
    time. out: left out of what a ready page picks, never of what is asked by name. told: what was said with the name that an
    ask holds once for all of it, the grading scale of climbs, or CLOSED of goals. Only as a name is read: named takes it off."""
    name: str
    which: str | None
    by: str | None
    day: date | None
    out: bool
    told: str | None = None


CLOSED = "closed"


@dataclass(frozen=True)
class Timed:
    """A name of show with the time app.times read in it, as days and never as words again. words: the two together, for a
    miss and for the names near it. text: the name without it. One of: against, the first and last of the days it is set
    against, or BEFORE; to, a day to come; on, one day it is asked of. shared: the time was said for every name of the call, so
    one that says a time of its own, or what it is set beside, keeps that."""
    words: str
    text: str
    against: tuple[date, date] | str | None = None
    to: date | None = None
    on: date | None = None
    shared: bool = False


@dataclass(frozen=True)
class Ask:
    """What a page is about. wants: in order, the first gives the title. questions: get_data's own fields, each a dict
    get_data takes once every "own:<id>" under a filter is put back as that exercise's name; one whose from_date and to_date
    are missing takes the ask's time. on: the first and last of certain days, today's when a ready day has none. over: how
    far back, up to today, None for the subject's own (period). less: words of NOT_KEPT. dropped: the link held something
    that could not be read. unset: each thing that is read and is not set against the second time said for it, as a miss has
    it (named): for the answer's note, and no part of what the ask is. timed: whether a time was said, which over does not tell
    once it is the subject's own (_settled). No part of what the ask is either."""
    wants: tuple[Want, ...]
    questions: tuple[dict, ...]
    on: tuple[date, date] | None
    over: str | date | None
    less: tuple[str, ...]
    closed: bool
    scale: str | None
    dropped: bool
    unset: tuple[dict, ...] = field(default=(), compare=False)
    timed: bool = field(default=False, compare=False)


ALONE = "The answer is without that time: ask for it in a call of its own."


def side_of(against: tuple[date, date] | str) -> str:
    """Days a thing is set against, or BEFORE, as a side (Want.by)."""
    return BEFORE if against == BEFORE else "on:{}.{}".format(*against)


def set_against(name: str, against: tuple[date, date] | str) -> str:
    """The same in words, after the name of the thing."""
    return f"{name} against the time before" if against == BEFORE else "{} against {} to {}".format(name, *against)


class NoLink(ValueError):
    """No link can say this ask in full: the answer has none, and its note says so."""


_OWN = re.compile(r"own:([1-9][0-9]{0,9})", re.ASCII)
_ID = re.compile(r"[1-9][0-9]{0,9}", re.ASCII)
ID_MAX = 2_147_483_647  # what an id's column holds


def _id(text: str) -> bool:
    return bool(_ID.fullmatch(text)) and int(text) <= ID_MAX


def exercise(name: str) -> str | None:
    """The link's name for a lift or an activity of Spotter's list, by its name as the list has it, or None: one of the
    person's own goes as lift:own:<id> or activity:own:<id>."""
    row = exercises.BY_NAME.get(name)
    return None if row is None else f"{'lift' if row.kind == 'lift' else 'activity'}:{row.key.replace('_', '-')}"


def _is(name: str, which: str | None) -> bool:
    """Whether a name and its which are one thing Spotter can name."""
    if name not in NAMED:
        return which is None and (name in READY or name in _words().pieces)
    if which is None or name not in _words().pieces:
        return False
    if name in ("goal", "test"):
        return _id(which)
    if name == "area":
        return which in exercises.AREAS or which in exercises.WIDER
    own = _OWN.fullmatch(which)
    if own:
        return _id(own[1])
    row = exercises.BY_KEY.get(which.replace("-", "_")) if "_" not in which else None
    return (row is not None and (row.kind == "lift") == (name == "lift")) or (name == "activity" and which in CATEGORIES)


def _now(name: str) -> str | None:
    """A thing's name as it is now: itself, or what OLD says it became, through every rename. None: dropped."""
    seen = set()
    while name in OLD:
        if name in seen:
            return None
        seen.add(name)
        name = OLD[name]
        if name is None:
            return None
    return name


def _held_day(day: date, today: date | None) -> bool:
    """Whether an entry can have this day, and so whether it can be asked for: from the oldest an import may carry to the
    person's today. today None: not known yet."""
    return rules.EARLIEST <= day and (today is None or day <= today)


def _iso(text: str) -> date | None:
    """A date written YYYY-MM-DD and in no other way, and one an entry can have, or None: the one reader of a date in a
    link or a name."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text, re.ASCII):
        return None
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None
    return day if _held_day(day, None) else None


def _has_day(name: str) -> bool:
    return name == "day" or name in _words().pieces and piece(name).source.split(" | ")[0] != NO_DAY


def figure_of(name: str) -> Piece | None:
    """The piece a link name's figure of a day comes from: calories is food's. None: no piece has it, as with new bests."""
    return _words().pieces.get(NUMBERS.get(name, name).partition(":")[0])


def _daily(name: str) -> str | None:
    return piece(name).daily if name in _words().pieces else None


@lru_cache(maxsize=1)
def _tape_areas() -> dict[str, str]:
    """The piece of each tape measurement, with the area it is of."""
    return {rules.link_name(kind): area for kind, area in exercises.TAPE.items()}


def _trained(name: str) -> bool:
    """Whether a thing is trained: a lift, an activity, a place on the body, or what happens on a day of it."""
    if name in READY:
        return False
    held = piece(name)
    return held.about in ("lift", "activity", "area") or held.along == "body" or held.daily == "happens"


def done_on_a_day(name: str) -> bool:
    """Whether a thing, by its link name, is something the person does on some days and not on others: a lift, an activity,
    workouts, cardio or climbs."""
    held = _words().pieces.get(name.partition(":")[0])
    return held is not None and held.daily is not None and (held.about in ("lift", "activity") or held.daily == "happens")


def other_way(want: Want) -> Want | None:
    """A comparison of a thing done and a number of the day, the other way round, or None for any other: bench by sleep
    says how much was lifted by the night, and sleep by bench how the nights were by the days with it."""
    if want.by is None or grouping(want.name, want.by) == "limit" or answer(want.name, want.by) or (
            want.by in GROUPS.get(want.name, {})) or (
            want.by in SIDES and want.by not in NUMBERS or after(want.by)[1] != SAME_DAY):
        return None
    measure, by = link_name(replace(want, by=None)), NUMBERS.get(want.by, want.by)
    if done_on_a_day(measure) == done_on_a_day(by):
        return None
    return _want(f"{by}~{measure}")


def _by(thing: str, by: str) -> str | None:
    """A side as it is now, or None when the thing cannot be compared by it: no answer of its own is given of that thing, and
    one of the two has no number a day, or the side is the very number that is measured, which would only cut that number in
    two at its own middle. The foods or meals inside what was eaten are a group, and no number."""
    name = thing.partition(":")[0]
    if answer(name, by):
        return by
    if _daily(name) is None:
        return None
    of, lag = after(by)
    if lag != SAME_DAY:  # a weekday and what a thing holds inside a day have no day after
        held = _by(thing, of)
        how = grouping(name, held) if held else None
        fits = how in ("days", "number", "limit") if lag.days else how == "days" and in_sessions(piece(name))
        return held + by.removeprefix(of) if fits else None
    if by in GROUPS.get(name, {}):
        return by
    cut = limit(by)
    if cut:  # of what was eaten, it is the number and never the foods
        held = _by(thing, _NUMBER_OF.get(cut[0], cut[0]))
        return f"{held}:{cut[1]}-{cut[2]}" if held and unit_of(held) else None
    by = _now(by) or ""
    if (NUMBERS.get(by) or by) == thing:
        return None
    other, _, which = by.partition(":")
    return by if by in SIDES or (_is(other, which or None) and _daily(other)) else None


def _want(text: str, today: date | None = None) -> Want | None:
    """The one reader of a link's name for a thing, for the link and for a name sent as show alike. None: not one."""
    out = text.startswith("-")
    left, *sides = text[1:].split("~") if out else text.split("~")
    parts = left.split(":")
    day = _iso(parts[-1]) if len(parts) > 1 else None
    if day is not None:
        parts = parts[:-1]
    thing = _now(":".join(parts))  # one thing's old name, then its kind's
    if thing is None or len(sides) > 1:
        return None
    name, colon, which = thing.partition(":")
    name = _now(name)
    if name is None or (colon and not which):
        return None
    if out:  # a page's pieces alone, and with no which every one of that kind
        fits = name in _words().pieces and (not which or _is(name, which)) and not sides and day is None
        return Want(name, which or None, None, None, True) if fits else None
    if not _is(name, which or None):
        return None
    if day is not None and (sides or not _has_day(name) or (today is not None and day > today)):
        return None
    by = _by(name + (f":{which}" if which else ""), sides[0]) if sides else None
    if sides and (by is None or today is not None and (days_against(by) or (today, today))[1] > today):
        return None
    return Want(name, which or None, by, day, False)


def link_name(want: Want) -> str:
    """A want as a link writes it. NoLink for one that would not be read back as itself: a word the person made up, or a
    thing with no which."""
    text = ("-" if want.out else "") + want.name + (f":{want.which}" if want.which is not None else "") + (
        f":{want.day.isoformat()}" if want.day else "") + (f"~{want.by}" if want.by is not None else "")
    if _want(text) != replace(want, told=None):
        raise NoLink("A link holds Spotter's own names, days and ids alone.")
    return text


# How a comparison tells the days apart: the first row that fits a thing's name and a side. An answer of its own (ANSWERS)
# comes before them all.
GROUPINGS: tuple[tuple[str, Callable[[str, str], object]], ...] = (
    # X itself holds it inside a day (GROUPS): each totalled over the period, with its share
    ("group", lambda name, by: by in GROUPS.get(name, {})),
    ("limit", lambda name, by: limit(by)),                 # two sides, at a number the person named
    ("weekday", lambda name, by: by == "weekday"),         # one group each
    ("those days", lambda name, by: by in DAYS_SAID),      # a weekday's name or weekend: those days against every other
    ("number", lambda name, by: by in NUMBERS),            # calories is food's number of the day, always
    # it happens on some days (bests, workouts, cardio, an activity, a lift, climbs): with it against without
    ("days", lambda name, by: by == "bests" or done_on_a_day(by)),
    ("number", lambda name, by: True),                     # two sides, at the person's own middle value
)


def grouping(name: str, by: str) -> str:
    """What kind of side it is: the name of a row of ANSWERS, or of GROUPINGS. A side some time after goes by what it is
    of."""
    by, _ = after(by)
    row = answer(name, by)
    return row.name if row else next(kind for kind, fits in GROUPINGS if fits(name, by))


# ---------------------------------------------------------------- an answer of its own

@dataclass(frozen=True)
class Answer:
    """A side that is neither another thing nor a group of a thing's days, but a question asked of that one thing.

    name: grouping's word for it, by which page_reads picks its reader (readers). Rows may share one.
    fits: whether a side, as a link writes it, is this one, asked of the thing with that name.
    words: its name where no source gave one, {} being the thing's.
    asked: how people say it, each a pattern of a whole text. The group "of" is the thing it is asked of.
    side: that side for what was said (the match, the _Reader, which has the person's own, and the name of the thing's piece), or the
    side itself. None: what was said lacks what needs asks for.
    of: the thing it is asked of when none is said, or those it is, for what was said.
    needs: what to send in place of a text that lacks something.
    over: how far back it looks when no time is said, or, of one that is own, whatever is said. None: as its thing does.
    own: whether its rule alone says how far back it looks, so that no time that is asked for changes it."""
    name: str
    fits: Callable[[str, str], object]
    words: str
    asked: tuple[re.Pattern, ...] = ()
    side: str | Callable[[re.Match, "_Reader", str], str | None] | None = None
    of: str | Callable[[re.Match, "_Reader"], list[str]] | None = None
    needs: str = ""
    over: str | None = None
    own: bool = False


def _phrases(*patterns: str) -> tuple[re.Pattern, ...]:
    """Patterns of a text as _folded leaves it. OF stands for the thing, MY for "my" or "the", KILO for a unit of body
    weight, N for a number, SPELL and OTHER for the names of what was going on, and VS for how two are set against each
    other."""
    held = {"SPELL": r"(?:(?:my|the|that|this|a|being|having|i was|i had) )*(?P<spell>.+?)",
            "OTHER": r"(?:(?:my|the|that|this|a) )*(?P<other>.+?)",
            "VS": r"(?:against|vs\.?|versus|and|beside|next to|compared (?:to|with))",
            "OF": r"(?:my |the )?(?P<of>.+?)", "MY": r"(?:my |the )?", "KILO": r"(?:kg|kilo|kilogram|lb|pound)",
            "N": r"(?P<n>[0-9]+(?:\.[0-9]+)?|half an?|half|an?|one|two|three|four)"}
    words = re.compile(rf"\b(?:{'|'.join(held)})\b")
    return tuple(re.compile(words.sub(lambda found: held[found[0]], text), re.ASCII) for text in patterns)


_PARTS = {"half": 0.5, "half a": 0.5, "half an": 0.5, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4}
_DAYS_OF = {"day": 1, "week": 7, "month": 28}
_LONG_RUNS = {"half marathon": 21.1, "marathon": 42.2}  # km
_NUMBER = r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]?[1-9])?"  # as _kept writes one, under 1,000
_RATE = re.compile(rf"rate:-?(?!0$){_NUMBER}", re.ASCII)
_RACE = re.compile(rf"race:(?!0$){_NUMBER}", re.ASCII)
TO_EAT = "to-eat"
_MEALS = ("breakfast", "lunch", "dinner", "snack")
_BODY_WEIGHT = r"(?:body ?weight|weight|size)"


def _rate_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """Half a kilo a week to lose, as kg a week under 0."""
    if found["n"] is None:
        return None
    kept, times = _UNITS[found["unit"]] if found["unit"] else ("kg", formatting.LB if reader.pounds else 1)
    kg = _kept(_PARTS.get(found["n"]) or float(found["n"]), times)
    by = f"rate:{'-' if found['way'] in ('lose', 'drop', 'cut') else ''}{kg}"
    return by if _RATE.fullmatch(by) else None


def _race_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    if found["long"]:
        return f"race:{_LONG_RUNS[found['long']]}"
    if found["n"] is None:
        return None
    by = f"race:{_kept(float(found['n']), formatting.MI if found['unit'].startswith('mi') else 1)}"
    return by if _RACE.fullmatch(by) else None


SPELL = "spell:"  # before a word that is asked of the record as what was going on, and not as a lift or an activity
EVERY = "every:"  # before one that is asked of it as a kind of thing that was going on, each time there was one
_REF = r"[a-z]+-[a-z0-9-]+"  # spells.Spell.ref
_AROUND = re.compile(rf"(around|each):({_REF})(?::([1-9][0-9]{{0,2}})d)?|(beside):({_REF}(?:\.{_REF}){{1,2}})|"
                     r"(off)(?::([1-9][0-9]{0,2})d)?|(level|quiet)", re.ASCII)


@dataclass(frozen=True)
class AroundSide:
    reader: str
    refs: tuple[str, ...]  # of the spells it is about
    days: int | None


def around_side(by: str) -> AroundSide | None:
    """A side that is about what was going on (services/reads_around.py), as a link writes it: around:event-41:14d,
    each:event-41, each:event-race for every one of a kind, beside:program-2026-01-05.event-41, off:14d, level, quiet."""
    found = _AROUND.fullmatch(by)
    if not found:
        return None
    refs, length = found[2] or found[5] or "", found[3] or found[7]
    return AroundSide(found[1] or found[4] or found[6] or found[8], tuple(filter(None, refs.split("."))), length and int(length))


def _around_is(name: str, *also: str) -> Callable[[str, str], object]:
    """also: the ready pages it can be asked of too."""
    return lambda thing, by: (side := around_side(by)) and side.reader == name and (_daily(thing) or thing in also)


def _length_said(found: re.Match) -> str:
    """:14d, for 14 days or 2 weeks."""
    n = found.groupdict().get("n")
    return f":{round((_PARTS.get(n) or float(n)) * _DAYS_OF[found['span']])}d" if n else ""


def _around_said(answer: str) -> Callable[[re.Match, "_Reader", str], str | None]:
    def said(found: re.Match, reader: "_Reader", name: str) -> str | None:
        refs = (reader.spells(found["spell"], EVERY) if answer == "each" else []) or reader.spells(found["spell"])
        return f"{answer}:{refs[0]}{_length_said(found)}" if refs else None
    return said


def _beside_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """Two that are named, or the latest two of one name."""
    refs, other = reader.spells(found["spell"]), found.groupdict().get("other")
    refs = [some[0] for some in (refs, reader.spells(other)) if some] if other else refs[:2]
    return f"beside:{'.'.join(refs)}" if len(refs) == 2 else None


_RUN = r"(?:(?P<n>[0-9]+(?:\.[0-9]+)?) ?(?P<unit>km|kms|k|mi|miles?)|(?P<long>half marathon|marathon))"
_NO_RUN = r"(?P<n>(?!))?(?P<unit>(?!))?(?P<long>(?!))?"  # the groups of _RUN, with nothing in them
_A_WEEK = r"(?:N ?(?P<unit>kg|kgs|kilos?|lbs?|pounds?)?(?: of)?(?: (?:body ?)?weight)? (?:a|per|each|every) week)"

_SPAN = r"N (?P<span>day|week|month)s?"
_MOVING = r"(?:moving|moved|going up|coming down|going down|improving|improved)"
_NEAR_ONE = r"(?:around|before,? during,? and after|before and after|since|after|before|during)"
_IN_ONE = r"OF,? (?:(?:in|on|during|by|over|for|before),? |(?=(?:this|that|the|my) ))SPELL"
_LEVEL = rf"(?:level|flat|stuck|the same|stall(?:ed|ing)?|plateau(?:ed|ing)?|stopped {_MOVING})"
_STUCK = r"(?:stuck|stall(?:s|ed|ing)?|plateau(?:s|ed|ing)?)"
_BESTS = r"(?:(?:the|my|any|new|all[- ]time|lifetime|personal) )*(?:bests?|pbs?|prs?|records?)"
_NO_SPELL = "No event, program or target goes by that name in the record. To set one thing by another, send bench by sleep."

# ---------------------------------------------------------------- by the words of an entry, and when it was done

LABEL = "label:"  # before a label's name and a word said of it, asked of the record as an entry that has that word
LABEL_ALSO = {"gear": ("shoe", "bike"), "route": ("course", "loop")}  # other words for a label
_MEASURED = (r"(?:(?:how (?:many|much|far|often|long)|kms?|kilomet(?:re|er)s|miles|mileage|distance|times?|minutes|hours)"
             r"(?: |$))+")
# What was done with it: an activity is what the question is of, and any other word says nothing of it.
_DONE = r"(?:(?:do|did|have) i )?(?:(?:is|are|go|gone|been|do|done|put|use|used|wear|worn|had) |(?P<of>[a-z]+) )?"
_MOST = r"(?:the )?(?:most|least|furthest|farthest|longest|shortest)"
_ON_IT = "(?:in|on|with|per|for|along|at|by)"
_AND_LOST = r"(?:[:,]? (?:won|wins|lost|losses|drew|draws|and|or),?)*"
LABEL_ASKED = {  # and other ways to ask by one
    "gear": (r"(?:my |which )?shoes",),
    "match": (r"(?:my )?(?:match(?:es)?|games?|record|results?) (?:against|versus|vs\.?) (?P<word>.+?)" + _AND_LOST,
              r"how often (?:do|did|have) i (?:beat|beaten|lose to|lost to) (?P<word>.+)"),
    "result": (r"match(?:es)? (?:i )?(?:won|lost)" + _AND_LOST, r"(?:my )?wins and losses")}


def entry_of(name: str) -> str | None:
    """What one entry of a thing is, as shapes.LEVELS names it: a set, a workout, a cardio entry, a climb. None for a thing
    that is none of these."""
    held = _words().pieces.get(name)
    if held is None or not held.daily or not in_sessions(held) or len(held.edits) > 1 or held.name == "volume":
        return None
    return "set" if held.edits[0] == "lift_session" and held.name != "workouts" else held.edits[0]


def label_ref(level: str) -> str:
    """What stands before the id of an entry whose words are meant: cardio-812. "" for a set, which has no id that lasts."""
    return "" if level == "set" else level.partition("_")[0]


def label_word(row: shapes.Detail) -> str:
    """What a label is of an entry, from how it is said that nobody gave it: gear, route, and the name of a climb."""
    return row.missing.removeprefix("no ").removesuffix(" said")


def _by_label(row: shapes.Detail) -> Answer:
    """The answer by the words of one label, made from its row, so that one more kind of label is asked for by its name."""
    noun = rf"(?P<noun>{'|'.join(dict.fromkeys((row.name, label_word(row), *LABEL_ALSO.get(row.name, ()))))})(?:e?s)?"
    asked = [rf"OF,? by (?:my |the |which )?{noun}"]
    if row.name not in shapes.LEVELS and not row.states:  # "climb" by itself is the entries, and "result" could be of any
        asked += [rf"(?:my |which )?(?P<noun>{row.name})(?:e?s)?",
                  rf"{_MEASURED}{_DONE}{_ON_IT} (?:each (?:pair of )?|my |the |which )?(?:(?P<word>.+?) )?{noun}",
                  rf"OF {_MEASURED}by (?:my |the |which )?{noun}",
                  rf"(?:which|what)(?: of my)? {noun} {_DONE}{_MOST}(?: {_MEASURED})?(?: ?{_ON_IT})?",
                  rf"(?:(?:which|what|my|the) )?{noun} (?:with|has|have|had) {_MOST} {_MEASURED}(?: ?on (?:it|them))?",
                  rf"(?:my |the )?(?:most|least) (?:used|worn|(?P<of>[a-z]+)) {noun}",
                  rf"{_MEASURED}{_DONE}{_ON_IT} (?:my |the )?(?P<alone>.+)"]  # when the record has that word

    def fits(name: str, by: str) -> bool:
        level, (label, colon, ref) = entry_of(name), by.partition(":")
        entry, _, number = ref.rpartition("-")
        return label == row.name and level in row.of and (
            not colon or bool(entry) and entry == label_ref(level) and _id(number))

    def with_it(found: re.Match, reader: "_Reader") -> dict[str, str]:
        """{an entry's level: the latest of them with the word that was said, or, with none, with any word of the label}. A
        word said alone, with nothing that names the label, is of it only when the record has it."""
        said = found.groupdict()
        word, noun_, alone = (said.get(name) for name in ("word", "noun", "alone"))
        texts = (f":{alone}",) if alone else (
            *(f":{text}" for text in (word and noun_ and f"{word} {noun_}", word) if text), "")
        for text in texts:
            refs = reader.looked(f"{LABEL}{row.name}{text}") if len(text) <= shapes.WORD_MAX + 1 else ()
            held = {level: ref if text else row.name for ref in refs for level in row.of
                    if ref.startswith(f"{row.name}:{label_ref(level)}-")}
            if held:
                return held
        return {}

    def side(found: re.Match, reader: "_Reader", name: str) -> str | None:
        return with_it(found, reader).get(entry_of(name), None if found.groupdict().get("alone") else row.name)

    def of(found: re.Match, reader: "_Reader") -> list[str]:
        """The things whose entries have it, or, when none has, the one whose entries would."""
        levels = with_it(found, reader)
        return [next(p.name for p in PIECES if entry_of(p.name) == level) for level in reversed(row.of) if level in (
            levels or (() if found.groupdict().get("alone") else row.of[-1:]))]
    return Answer("by-label", fits, f"{{}} by {label_word(row)}", _phrases(*asked, *LABEL_ASKED.get(row.name, ())), side, of,
                  over="all")


FIRST_LAST = "first-last"
ENTRY_UNITS = {"set": ("kg", "reps"), "cardio_entry": ("km", "min", "h")}  # what an entry is asked by; else a day's figure
_FIRST = re.compile(rf"{FIRST_LAST}(?::({'|'.join(WAYS)})-((?:0|[1-9][0-9]{{0,6}})(?:\.[0-9]{{0,3}}[1-9])?)([a-z]+))?", re.ASCII)
_ENTRY_UNITS_SAID = {**dict.fromkeys(("km", "kms", "k", "kilometre", "kilometres", "kilometer", "kilometers"), ("km", 1)),
                     **dict.fromkeys(("mi", "mile", "miles"), ("km", formatting.MI)), **dict.fromkeys(("rep", "reps"), ("reps", 1))}


def first_limit(by: str) -> tuple[str, str, str] | None:
    """The limit of a side that asks for the first and the last time: a word of WAYS, the number and its unit."""
    found = _FIRST.fullmatch(by)
    return found.groups() if found and found[1] else None


def _asked_in(name: str) -> tuple[str, ...]:
    """The units a first time is asked in, the one a number with none is in first. A score's figure is in points."""
    level, unit = entry_of(name), unit_of(name) or ""
    return ENTRY_UNITS.get(level, ()) if level else (unit if unit.isalpha() else "points",)


def _first_fits(name: str, by: str) -> bool:
    cut = first_limit(by)
    return bool(_FIRST.fullmatch(by) and _daily(name)) and (cut is None or cut[2] in _asked_in(name))


def _first_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """The first time at 100 kg or more, unless they say under. A number with no unit is in the thing's own, a weight in the
    person's. A k is km for a thing that has a distance, and thousands for any other."""
    said, units = found.groupdict(), _asked_in(name)
    if not said.get("n"):
        return FIRST_LAST
    if not units:
        return None
    far = said["k"] and not said["unit"] and "km" in units
    kept, times = (_ENTRY_UNITS_SAID.get(said["unit"]) or _UNITS.get(said["unit"], (None, 1)) if said["unit"] else
                   ("km", 1) if far else (units[0], formatting.LB if units[0] == "kg" and reader.pounds else 1))
    number = float(said["n"].replace(",", "")) * (1000 if said["k"] and not far else 1)
    by = f"{FIRST_LAST}:{_WAY_OF[said['way']] if said['way'] else 'from'}-{_kept(number, times)}{kept}"
    return by if first_limit(by) else None


_AT = (r"(?:,? (?:at|with|of|for))?(?: (?P<way>under|below|less than|over|above|more than|at least|at most))? "
       r"(?P<n>[0-9][0-9,]*(?:\.[0-9]+)?)(?: ?(?P<k>k)\b)?(?: ?(?P<unit>[a-z]+))?")
_TIME = r"(?:when (?:was|is) )?MY(?:first|last|latest|first and last) (?:time|day) (?:i )?(?:(?:did|do|went|of|for|with) )?"
_SINCE = r"(?:how (?:long|many days) (?:is it |has it been )?|days |time )?since "
_HELD = r"(?:have not|haven'?t|did not|didn'?t|not|never)"  # what has not been done


def _undone(what: str) -> tuple[str, ...]:
    """How people ask what they did longest ago. what: the word for one, without its s."""
    return (rf"{_SINCE}(?:i (?:last )?(?:did|trained) )?(?:each|every) (?:{what})",
            rf"(?:what|which|the)? ?(?:{what})s? (?:that |do |have )?(?:i )?(?:have )?{_HELD} (?:i )?(?:done|do|trained|train|hit)"
            r"(?: (?:in|for) (?:a while|the longest|ages)| lately| recently)?",
            rf"(?:most )?neglected (?:{what})s?")

# ---------------- of what a person said of a set or a workout (services/reads_details.py)

_WAY = rf"(?:{'|'.join(WAYS)})"
_REST = re.compile(rf"rest(?::({_WAY})-(0|[1-9][0-9]{{0,3}}))?", re.ASCII)  # seconds
_START = re.compile(rf"start(?::({_WAY})-(1?[0-9]|2[0-3])(?::(?!00)([0-5][0-9]))?)?", re.ASCII)  # the clock
_LENGTH = re.compile(rf"length(?::((?!0$){_NUMBER}))?", re.ASCII)  # minutes to fill
_NEXT = re.compile(r"next(?::(100|[1-9][0-9]?))?", re.ASCII)  # reps aimed for
_NEAR_FAILURE = re.compile(r"near-failure(?::([a-z]+))?", re.ASCII)  # an area


def _side_is(name: str, side: re.Pattern) -> Callable[[str, str], object]:
    return lambda thing, by: thing == name and side.fullmatch(by)


def rest_side(by: str) -> tuple[str, int] | None:
    """The limit of a side that is the rest before a set, in seconds: a word of WAYS and the number. None: the middle."""
    way, seconds = _REST.fullmatch(by).groups()
    return (way, int(seconds)) if way else None


def start_side(by: str) -> tuple[str, int] | None:
    """The limit of a side that is the clock a workout began at, in minutes since midnight. None: the middle, or none asked."""
    way, hour, minute = _START.fullmatch(by).groups()
    return (way, int(hour) * 60 + int(minute or 0)) if way else None


def length_side(by: str) -> float | None:
    """The minutes of a side that asks how long workouts take, or what fits in so many. None: the first of the two."""
    minutes = _LENGTH.fullmatch(by)[1]
    return float(minutes) if minutes else None


def next_side(by: str) -> int | None:
    """The reps aimed for of a side that is the next weight, None with none said."""
    reps = _NEXT.fullmatch(by)[1]
    return int(reps) if reps else None


def near_side(by: str) -> str | None:
    """The area of a side that is sets by reps left, None for every muscle."""
    return _NEAR_FAILURE.fullmatch(by)[1]


_REST_WORD = r"rest(?:s|ed|ing)?(?: times?)?(?: (?:between|before)(?: (?:the|my|each|a))? (?:sets?|it))?"
_RESTS = {**dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1),
          **dict.fromkeys(("m", "min", "mins", "minute", "minutes"), 60)}


def _rest_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """Rest, or rest under 90 seconds. A number with no unit could be either of two, and a rest day is no rest of a set."""
    said = found["cut"]
    cut = _LIMIT_FIRST.search(said) or _LIMIT_LAST.search(said)
    left = " ".join((said[:cut.start()] + " " + said[cut.end():] if cut else said).split())
    if not re.fullmatch(rf"(?:(?:a|the|my|of|with) )*{_REST_WORD}(?: of)?", left):
        return None
    if cut is None:
        return "rest"
    if _RESTS.get(cut["unit"]) is None or cut["k"]:
        return None
    held = cut.groupdict()
    way = _WAY_OF[held["way"]] if held.get("way") else "from" if held.get("more") else "upto"
    seconds = _kept(float(_NUMBERS.get(cut["n"]) or cut["n"].replace(",", "")), _RESTS[cut["unit"]])
    return by if _REST.fullmatch(by := f"rest:{way}-{seconds}") else None


_CLOCKS = {"under": "under", "before": "under", "earlier than": "under", "over": "over", "after": "over",
           "later than": "over", "from": "from", "at or after": "from", "until": "upto", "at or before": "upto"}
_CLOCK_SAID = (rf"(?P<way>{'|'.join(sorted(_CLOCKS, key=len, reverse=True))}) (?P<hour>[0-9]{{1,2}})(?::(?P<minute>[0-5][0-9]))?"
               r" ?(?P<half>am|pm)?(?: ?(?:h|hours|o'?clock))?")
_BEGAN = r"(?:start(?:s|ed|ing)?(?: times?)?|beg(?:in|ins|an|inning))"
_TRAIN = r"(?:train|work ?out|lift|exercise|go to the gym)"


def _start_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """The start of a workout, over 18, before 10 am, or in the morning, which is before noon."""
    said = found.groupdict()
    if not said.get("way"):
        return "start:under-12" if said.get("morning") else "start"
    hour, minute = int(said["hour"]), said["minute"]
    if said["half"]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + 12 * (said["half"] == "pm")
    by = f"start:{_CLOCKS[said['way']]}-{hour}" + (f":{minute}" if minute and int(minute) else "")
    return by if _START.fullmatch(by) else None


def _length_of(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """How long workouts take, or what fits in 45 minutes."""
    said = found.groupdict()
    if not said.get("n"):
        return "length"
    minutes = _kept(_PARTS.get(said["n"]) or float(said["n"]), 60 if said["unit"].startswith("h") else 1)
    return by if _LENGTH.fullmatch(by := f"length:{minutes}") else None


def _next_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    by = f"next:{int(found['reps'])}" if found["reps"] else "next"
    return by if _NEXT.fullmatch(by) else None


def _near_failure_said(found: re.Match, reader: "_Reader", name: str) -> str | None:
    """Hard sets, of every muscle or of a place on the body: a bare "chest" is the place here, since a tape has no sets."""
    place = found.groupdict().get("place")
    if not place:
        return "near-failure"
    area = next(iter(_words().meant.get(_key(f"{place} area"), ())), "")
    return f"near-failure:{area.removeprefix('area:')}" if area else None


_REPS_AIMED = r"(?: (?:for|at|with|x) (?:[0-9]{1,2} ?(?:x|\u00d7|sets of) ?)?(?P<reps>[0-9]{1,3})(?: reps?)?)?"
_FOR = r"(?:for|on|in|at|with|of)"
_THE_WORKOUT = r"(?:inside|within|during|through|across|in) (?:my |the |a |one )?(?:last |latest )?(?:workout|session)"
_A_WEEK_SAID = r"(?:,? (?:a|per|each|every) week)?"
_HARD = r"(?:hard sets|sets (?:near|close to|taken (?:near|close) to|to(?: or near)?) failure)"
_BY_NOW_SAID = r"(?: (?:in the gym|at the gym))? (?:today|tonight|now|next|this (?:morning|afternoon|evening))"
_BY_NOW = rf"(?:{_BY_NOW_SAID})?"
_A_WORKOUT = r"(?:workout|session|training session|gym session|lifting session|training day|gym day|lift)"
_TRYING = r"(?:\w+ )?(?:closer to failure|near(?:er)? (?:to )?failure|(?:trying|pushing|training|working) harder)"

ANSWERS: tuple[Answer, ...] = (
    # Other days: some that are named, or as long a time just before.
    Answer("times", lambda name, by: by == BEFORE and _daily(name), "{} against the time before"),
    Answer("times", lambda name, by: days_against(by) and _daily(name), "{} against other days"),
    # The figure it may get to, or the day it is asked about. Its pace is worked out from half a year.
    Answer("ahead", ahead_to, "{}, what is ahead", over="26w"),
    # What a figure of the day has been on most days of late.
    Answer("usual-range", lambda name, by: by == "usual-range" and _daily(name) and unit_of(name), "{}, usual range", _phrases(
        r"OF,? (?:usual|normal|typical) (?:range|level|amount)",
        r"MY(?:usual|normal|typical) (?:range|level|amount) (?:of|for|in) OF",
        r"MY(?:usual|normal|typical) OF", r"is OF (?:usual|normal|typical|out of the ordinary)(?: for me)?"), "usual-range",
        over="4w", own=True),
    # What to eat to lose or gain so many kg a week.
    Answer("rate", lambda name, by: name == "food" and _RATE.fullmatch(by), "{} for a change of weight", _phrases(
        r"(?:(?:calories|kcal|food|surplus|deficit|(?:how much|what) (?:to|should i|can i|do i) eat|eat|eating) (?:to|for) )"
        rf"(?P<way>lose|drop|cut|gain|put on|add)(?: (?:body ?)?weight)?(?:(?: at| by)? {_A_WEEK})",
        r"(?:(?:calories|kcal|food|surplus|deficit|(?:how much|what) (?:to|should i|can i|do i) eat|eat|eating) (?:to|for) )"
        r"(?:a )?(?P<way>lose|drop|cut|gain|put on|add|bulk)(?: (?:body ?)?weight)?(?P<n>(?!))?"), _rate_said, "food",
        "Say how fast: calories to lose 0.5 kg a week, or to gain 0.25.", over="3w", own=True),
    # What keeps body weight steady, as a review says it.
    Answer("maintenance", lambda name, by: name == "food" and by == "maintenance", "Maintenance calories", _phrases(
        r"(?:(?:what is|what's) )?MY(?:maintenance(?: (?:calories|kcal|intake|food))?|tdee|bmr)",
        r"(?:calories|kcal|food|(?:how much|what) (?:to|should i|can i|do i) eat|eat|eating) (?:to|for) "
        r"(?:maintain|maintenance|stay (?:the same|steady))(?: (?:my )?(?:body ?)?weight)?"), "maintenance", "food", over="3w",
        own=True),
    # What to eat for the goal they have (services/reads_worked.py): the advice, where food alone is what was eaten.
    Answer(TO_EAT, lambda name, by: name == "food" and by == TO_EAT, "How much to eat", _phrases(
        r"(?:how much|how many (?:calories|kcal)|what) (?:to|(?:should|can|do|must) i) eat(?: (?:a|per|each|every) day| daily| today)?"),
        TO_EAT, "food", over="3w", own=True),
    Answer("weekend-and-week", lambda name, by: name == "food" and by == "weekend-and-week", "{}, weekend against the week",
           _phrases(r"(?:OF,? )??(?:at |on )?(?:the )?weekends? (?:against|vs\.?|versus|and|compared (?:to|with)) (?:the )?"
                    r"(?:week|weekdays?)", r"weekend (?:eating|overeating)"), "weekend-and-week", "food", over="3w", own=True),
    # A figure by body weight: a day's food, a meal's, or a lift.
    Answer("per-kilo", lambda name, by: by == "per-kilo" and (name == "lift" or name in FOOD_NAMES and name != "food") or (
        by.removeprefix("per-kilo:") in _MEALS and name in FOOD_NAMES and name != "food"), "{} by body weight", _phrases(
        rf"OF,? (?:in )?(?:grams? |g )?per KILO(?: of {_BODY_WEIGHT})?(?: (?:at|for|in) (?P<meal>{'|'.join(_MEALS)}))?",
        rf"OF (?:at|for) (?P<meal>{'|'.join(_MEALS)}) per KILO(?: of {_BODY_WEIGHT})?",
        rf"OF,? (?:for|against|relative to|times|as times|as a share of) (?:my )?{_BODY_WEIGHT}(?P<meal>(?!))?",
        rf"OF (?:to )?{_BODY_WEIGHT} ratio(?P<meal>(?!))?"),
        lambda found, reader, name: f"per-kilo:{found['meal']}" if found["meal"] else "per-kilo"),
    Answer("per-beat", lambda name, by: name == "activity" and by == "per-beat", "{}, metres per heartbeat", _phrases(
        r"(?:OF,? )??(?:metres|meters|distance|how far) (?:per|a|each) (?:heart ?)?beat",
        r"(?:metres|meters|distance|how far) (?:per|a|each) (?:heart ?)?beat (?:of|for|on|in) OF",
        r"(?:running|aerobic|run) efficiency"), "per-beat", "activity:run"),
    Answer("race", lambda name, by: name == "activity" and _RACE.fullmatch(by), "{}, race time", _phrases(
        rf"(?:OF,? )??(?:a )?{_RUN} (?:race |finish )?(?:time|prediction)",
        rf"(?:OF,? )??(?:race|finish) time (?:(?:over|for|at|in) )?(?:a )?{_RUN}",
        rf"how fast (?:could|can|would|will) i (?:run|race|do) (?:a )?{_RUN}",
        rf"(?:OF,? )??(?:race|finish|predicted race) (?:time|prediction){_NO_RUN}"), _race_said, "activity:run",
        "Say the distance: race time over 10 km.", over="12w", own=True),
    # What was going on then (services/spells.py), over the whole record, whatever time is said.
    Answer("each", _around_is("each"), "{} around every time it happened", _phrases(
        r"OF,? (?:around|before and after|after|since|over|in|during) (?:every|each|all) (?:one of )?(?:of )?SPELL",
        r"OF,? (?:every|each) time (?:of |i (?:was|had|am|have|go|went|got) )?SPELL"),
        _around_said("each"), needs=_NO_SPELL, over="all", own=True),
    Answer("off", _around_is("off"), "{} around a time off", _phrases(
        rf"what (?:did|does|do) MY(?:{_SPAN} off|time off|break|layoff|lay off) (?:do|change|cost) (?:to|in|for|of) OF",
        rf"(?:how )?(?:did|has|does) MY(?:{_SPAN} off|time off|break|layoff|lay off) (?:change|affect|hit|hurt|help) OF",
        rf"OF,? around MY(?:{_SPAN} off|time off)"), lambda found, reader, name: "off" + _length_said(found), over="all", own=True),
    Answer("quiet", _around_is("quiet"), "{} before the record goes quiet", _phrases(
        r"(?:what happens to |how is )?OF,? before (?:the|my) (?:record|log|logging|training) (?:goes quiet|stops)",
        r"(?:what happens to |how is )?OF,? before i (?:stop|quit|fall off|drop off|go quiet|give up|disappear)"
        r"(?: (?:training|logging|lifting|working out))?"), "quiet", over="all", own=True),
    Answer("level", _around_is("level", "progress"), "{}, since when it is level", _phrases(
        rf"why (?:has|have|is|are|did|does|do) OF {_LEVEL}", rf"why (?:is|are|has|have) OF not (?:be(?:en)? )?{_MOVING}",
        rf"(?:since when|how long) (?:is|has|have|are) OF (?:been )?{_LEVEL}", rf"(?:is|has|have|are) OF {_LEVEL}",
        rf"(?:OF,? )??(?:(?:a|any) )?{_STUCK}", rf"(?:(?:why )?(?:am|have) i )?(?:hit a )?{_STUCK} (?:on|in|at|with|for) OF",
        rf"(?:why )?(?:am|have) i (?:hit a )?{_STUCK}", rf"(?:which|what)(?: lifts?)? (?:is|are|has|have) {_LEVEL}"), "level",
        "progress", over="all"),
    # Each day a lift was better than on every day before it, of one lift or of all.
    Answer("best-list", lambda name, by: by == "best-list" and name in ("lift", "progress"), "{}, new bests", _phrases(
        rf"(?:OF,? )??{_BESTS}", rf"{_BESTS} (?:for|on|in|at|with|of) OF", rf"{_BESTS} OF",
        rf"(?:what is|what's|what are|when was) {_BESTS}(?: (?:for|on|in|at|with|of) OF)?"), "best-list", "progress", over="all"),
    Answer("beside", _around_is("beside"), "{} side by side", _phrases(
        rf"{_IN_ONE} VS (?:in |on |during |before )?(?:the |my )?(?:last|previous)"
        r"(?: one| (?P=spell))?",
        r"SPELL VS (?:the |my )?(?:last|previous)(?: one| (?P=spell))?",
        rf"{_IN_ONE} VS (?:in |on |during |before )?OTHER(?: side by side)?",
        r"OF,? side by side:? SPELL VS OTHER"), _beside_said, needs=_NO_SPELL, over="all", own=True),
    Answer("around", _around_is("around"), "{} around something that happened", _phrases(
        rf"OF,? (?:{_SPAN} )?{_NEAR_ONE} SPELL",
        rf"OF,? {_NEAR_ONE} SPELL,? (?:(?:for|over|within|across|by) )?{_SPAN}(?: (?:on )?(?:each|either|both) (?:sides?|ways?))?",
        r"what (?:did|does|has) SPELL (?:do|done) (?:to|for) OF",
        r"(?:how )?(?:did|has|does) SPELL (?:change|changed|affect|affected|hit|hurt|help|helped) OF"),
        _around_said("around"), needs=_NO_SPELL, over="all", own=True),
    # Since the record last broke off, wherever in it that is, when nothing that was going on goes by that name.
    Answer("break", lambda name, by: by == BREAK and _daily(name), "{} before and after a break", _phrases(
        r"OF,? (?:now |since then )?(?:by|since|after|around|before and after|before or after|from before|before|"
        r"(?:since (?:the|my) \w+ )?(?:vs\.?|versus|against|compared (?:to|with)|than) before) "
        r"(?:(?:the|my|a|last|latest|most recent) )*(?:\w+ )?" + BREAK_SAID.pattern.removeprefix(r"\b")), BREAK, over="all"),
    # What a person said of an entry, and when it was done (services/reads_labels.py; contract figures-phase-2, 2h).
    Answer("load", lambda name, by: name == "workouts" and by == "load", "{}, effort x minutes a week", _phrases(
        r"(?:my )?(?:(?:weekly|total) )?(?:training|workout) load(?:,? (?:a|per|by|each|every) week)?", r"(?:my )?weekly load",
        r"(?:session )?(?:effort|rpe) (?:x|times|by|multiplied by) (?:minutes|duration|length|time)(?:,? (?:a|per|by|each) week)?",
        r"how hard (?:have i been|was i|am i) training(?:,? (?:a|per|by|each) week)?"), "load", "workouts"),
    Answer("grade", lambda name, by: name == "climbs" and by == "grade", "{} by grade", _phrases(
        r"OF,? by grades?", r"(?:my )?(?:climbing )?grades", r"(?:my )?hardest climbs", r"OF,? hardest first",
        r"(?:how many )?(?:tries|attempts) (?:per|for each|for every|a) (?:climb|grade|send)",
        r"(?:my )?(?:flash(?:es|ed)?|first try)(?: climbs)?(?: by grade| rate)?"), "grade", "climbs"),
    Answer("never-done", lambda name, by: name == "climbs" and by == "never-done", "{} tried and never done", _phrases(
        r"(?:my )?(?:open |climbing )?projects", r"(?:my )?unfinished climbs",
        r"(?:my |which )?climbs?(?:,? (?:that )?(?:i )?(?:have )?(?:tried|attempted)(?: (?:and|but))?)? (?:that )?(?:i )?(?:have )?"
        r"(?:never|not) (?:yet )?(?:done|did|sent|finished|completed|topped)(?: yet)?"), "never-done", "climbs", over="all"),
    *(_by_label(row) for row in shapes.DETAILS if row.kept == shapes.LABEL),
    Answer("days-since", lambda name, by: name == "workouts" and by == "days-since", "{}, days since each", _phrases(
        *_undone("lift|exercise|movement"), rf"what (?:have )?(?:i )?{_HELD} (?:i )?(?:done|trained) (?:in a while|lately|for a while)"),
        "days-since", "workouts", over="all", own=True),
    Answer("days-since", lambda name, by: name == "muscles" and by == "days-since", "{}, days since each", _phrases(
        *_undone("muscle|muscle group|body part")), "days-since", "muscles", over="all", own=True),
    Answer("weeks-kept", lambda name, by: by == "weeks-kept" and done_on_a_day(name), "{}, weeks kept up", _phrases(
        r"weeks (?:i )?(?:kept up|keeping up|with|held) OF", r"OF,? (?:weeks )?kept up",
        r"(?:have|did|do|am) i (?:kept|keep|keeping|stuck|stick|sticking) (?:up |to )?(?:with )?OF(?: up)?",
        r"how (?:consistent|regular|steady) (?:am i|have i been|i am) (?:with|at|in|on) OF",
        r"(?:my )?OF (?:consistency|regularity|habit)", r"(?:OF,? )??(?:my )?(?:streak|weeks in a row|consistency)",
        r"how (?:consistent|regular|steady) (?:am i|have i been|i am)"), "weeks-kept", "workouts", over="all", own=True),
    # The words said are of the thing itself, so an ending of the past is taken off: benched, squatted, cycled.
    Answer(FIRST_LAST, _first_fits, "{}, first and last time", _phrases(*(
        text.replace("OF", f"OF(?:{end})") for end in ("", "ed", "ted", "d") for text in (
            rf"{_TIME}OF(?:{_AT})?", rf"when did i (?:first|last) (?:(?:do|go|hit) )?OF(?:{_AT})?",
            rf"{_SINCE}(?:i (?:last )?(?:did |went )?)?MY(?:last )?OF(?:{_AT})?")),
        r"when (?:was|is) MY(?:first|last|latest) OF", rf"(?:when (?:was|is) )?MY(?:first|last|latest) OF{_AT}"),
        _first_said, over="all"),
    # Of what a person said of a set or a workout (services/reads_details.py). One workout, set by set: the latest there is.
    Answer("inside", lambda name, by: name == "lift" and by == "inside", "{}, set by set", _phrases(
        r"OF,? (?:from )?set (?:by|to) set", rf"OF(?: sets)?,? {_THE_WORKOUT}",
        r"(?:inside|within) MY(?:last |latest )?OF (?:workout|session)",
        rf"how (?:much|many reps) do i lose (?:from )?set (?:by|to) set {_FOR} OF"), "inside", over="all", own=True),
    Answer("left-right", lambda name, by: name == "lift" and by == "left-right", "{}, left against right", _phrases(
        r"OF,? left (?:side )?(?:VS|or|to) (?:the |my )?right(?: side)?", r"OF,? right (?:side )?(?:VS|or|to) (?:the |my )?left(?: side)?",
        rf"is MY(?:left|right)(?: \w+)? (?:weaker|stronger) than MY(?:left|right)(?: \w+)? {_FOR} OF",
        rf"is MY(?:weaker|weak) side catching up {_FOR} OF", r"OF,? (?:by|each) side"), "left-right", over="12w", own=True),
    Answer("reps-left", lambda name, by: name == "lift" and by == "reps-left", "{}, stronger or closer to failure", _phrases(
        rf"(?:am i|have i got(?:ten)?|did i get) (?:getting )?stronger,? or (?:am i )?{_TRYING},? {_FOR} OF",
        rf"(?:am i|have i got(?:ten)?|did i get) (?:getting )?stronger {_FOR} OF,? or (?:am i )?{_TRYING}",
        rf"is OF (?:getting |going )?(?:stronger|up),? or (?:am i )?{_TRYING}",
        rf"OF,? stronger,? or (?:am i )?{_TRYING}",
        r"OF,? (?:strength )?(?:VS|by|with) (?:the |my )?reps (?:left|in reserve)(?: counted in)?"), "reps-left"),
    Answer("rest", _side_is("lift", _REST), "{}, reps by rest", _phrases(
        r"OF(?: reps)?,? (?:by|after|with|on) (?P<cut>.*\brest(?:s|ed|ing)?\b.*)"), _rest_said),
    Answer("start", _side_is("lift", _START), "{} by when the workout began", _phrases(
        rf"OF,? (?:by|when i|when it|if i) (?:the |my )?{_BEGAN}(?: (?:at )?{_CLOCK_SAID})?", rf"OF,? {_BEGAN} {_CLOCK_SAID}",
        r"OF,? by (?:the )?(?:time of (?:the )?day|hour)",
        r"(?:do i |am i |is MY)(?:lift |do )?OF (?:better|worse|stronger|weaker|more|less) in the (?P<morning>mornings?)",
        r"(?:do i lift|am i) (?:better|worse|more|less|stronger|weaker) in the (?P<morning>mornings?),? (?:for|on|in|at|with) OF",
        r"OF,? in the (?P<morning>mornings?)"), _start_said),
    Answer("start-hours", lambda name, by: name == "workouts" and by == "start", "{}, by the hour they began", _phrases(
        rf"OF,? by (?:the |my )?(?:{_BEGAN}|hour|time of (?:the )?day)", rf"(?:my )?workout {_BEGAN}",
        rf"(?:at )?(?:what|which) (?:time|hour)(?: of (?:the )?day)? do i (?:usually |mostly |normally )?{_TRAIN}",
        rf"when do i (?:usually|mostly|normally) {_TRAIN}"), "start", "workouts"),
    Answer("length", _side_is("workouts", _LENGTH), "{}, how long they take", _phrases(
        r"(?:the |my )?(?:average |usual )?(?:workout|session) (?:length|duration|time)s?", r"(?:length|duration) of MY(?:workouts|sessions)",
        r"how long (?:do|are) MY(?:workouts|sessions)(?: take| last)?(?: me)?",
        r"how long does (?:a|my) (?:workout|session) (?:usually )?(?:take|last)(?: me)?",
        r"(?:how many sets|what)(?: can i(?: do| fit)?| do i get done| fits?| should i do)? (?:in|with) N ?(?P<unit>minutes?|mins?|hours?|h)"),
        _length_of, "workouts"),
    Answer("near-failure", lambda name, by: name == "sets" and (found := _NEAR_FAILURE.fullmatch(by)) and (
        found[1] is None or _is("area", found[1])), "{} by reps left", _phrases(
        rf"(?:how many )?(?:of )?(?:my )?{_HARD}(?: (?:do|did) i do)?(?: (?:by|per|for each) muscles?(?: groups?)?)?{_A_WEEK_SAID}",
        rf"(?:how many )?(?:my )?{_HARD}(?: (?:do|did) i do)? (?:for|of|on) (?:my |the )?(?P<place>.+?){_A_WEEK_SAID}",
        rf"(?:my )?(?P<place>.+?) {_HARD}{_A_WEEK_SAID}", rf"(?:my )?sets by reps (?:left|in reserve){_A_WEEK_SAID}"),
        _near_failure_said, "sets"),
    # What a rule of training says to lift next. The reps aimed for are said here, or are a routine's.
    Answer("next", _side_is("lift", _NEXT), "{}, next weight", _phrases(
        rf"(?:what is )?MY(?:next|new) weight {_FOR} OF{_REPS_AIMED}", rf"OF,? next weight{_REPS_AIMED}", rf"next OF weight{_REPS_AIMED}",
        rf"what weight (?:is )?next {_FOR} OF{_REPS_AIMED}",
        rf"(?:what|how much|how heavy)(?: weight)? (?:should i|do i|to) (?:lift|do|use) (?:next|next time) {_FOR} OF{_REPS_AIMED}",
        rf"(?:should|can) i (?:add weight|go up|go heavier) {_FOR} OF{_REPS_AIMED}"), _next_said,
        needs="Say the reps as 1 to 100: next weight for bench for 8 reps.", over="all", own=True),
    # What is due today, by the program or by what was done of late (services/due.py). It goes with nothing named.
    Answer("due", lambda name, by: name == "workouts" and by == "due", "What is next", _phrases(
        r"(?:what is |what's |what\u2019s |whats )?(?:due|up next|next)(?: today| for me)?",
        rf"what (?:should|shall|do|can|must|will) i (?:lift|train|hit|work out|work on|do in the gym|do at the gym){_BY_NOW}",
        rf"what should i do{_BY_NOW_SAID}", rf"what am i (?:lifting|training|doing){_BY_NOW_SAID}", rf"what to (?:lift|train){_BY_NOW}",
        rf"(?:what is |what's |what\u2019s |whats )?(?:my |the )?(?:next|today(?:'s|\u2019s|s)) {_A_WORKOUT}(?: today)?",
        rf"(?:what is |what's |what\u2019s |whats )(?:my |the ){_A_WORKOUT}{_BY_NOW_SAID}",
        r"(?:do|should) i (?:lift|train|work out) (?:today|tonight)", r"is (?:today|it) (?:a |my )?(?:rest|training|gym|workout) day(?: today)?"),
        "due", "workouts", over="8w", own=True),
)


def answer(name: str, by: str) -> Answer | None:
    """The answer of its own that a side of a thing is, or None."""
    return next((row for row in ANSWERS if row.fits(name, by)), None)


# ---------------------------------------------------------------- the time

def _over(value, today: date | None) -> tuple[str | date | None, bool]:
    """(the period as a link has it, whether it could be read)."""
    if isinstance(value, date):
        return (value, True) if _held_day(value, today) else (None, False)
    if not isinstance(value, str):
        return None, False
    text = " ".join(value.casefold().split())
    text = re.sub(r"^(since|from|the last|last|the past|past) ", "", text)
    text = {"1 week": "1w", "week": "1w", "1 year": "1y", "year": "1y", "a year": "1y", "all time": "all"}.get(text, text)
    if text in PERIODS:
        return text, True
    weeks = re.fullmatch(r"([1-9][0-9]{0,2}) ?(?:w|wk|wks|week|weeks)", text, re.ASCII)
    if weeks:
        return ("1y" if int(weeks[1]) * 7 == PERIODS["1y"] else f"{weeks[1]}w"), True
    day = _iso(text)
    return _over(day, today) if day else (None, False)


def _own_time(want: Want) -> bool:
    row = answer(want.name, want.by) if want.by else None
    return bool(row and row.own)


def period(ask: Ask) -> str | date | None:
    """How far back everything on the page goes: what was asked, else the subject's own: that of the first name that goes by a
    time, or, where each is an answer that has its own (Answer.own), the first's, whatever was asked. It is a word of
    PERIODS, a number of weeks such as 16w, or a first day. Certain days (ask.on) come before it. None when only the record
    knows: a day first is its day, and what else is on that page takes SPAN; a goal first, or goals, runs since it was
    set."""
    asked = [w for w in ask.wants if not w.out]
    by_time = [w for w in asked if not _own_time(w)]
    if ask.over is not None and (by_time or ask.questions or not asked):
        return ask.over
    if not asked:
        return SPAN
    first = (by_time or asked)[0]
    row = answer(first.name, first.by) if first.by else None
    if row and row.over:
        return row.over
    return None if first.name == "goal" else READY.get(first.name, SPAN)


def days_over(over: str | date, today: date) -> tuple[date | None, date]:
    """The first and last day of a period, the first None for all there is."""
    if isinstance(over, date):
        return min(over, today), today
    days = PERIODS[over] if over in PERIODS else int(over[:-1]) * 7
    return (None if days is None else today - timedelta(days=days - 1)), today


def grain(days: int) -> tuple[str, int]:
    """How a line of so many days is cut, at most MARKS marks: day, week or month, and how many of them a mark. The finest
    that fits. Weeks and months are both cut from the range's own first day, not from a Monday or a 1st."""
    if days < 1:
        raise ValueError("A line has at least one day.")
    if days <= MARKS:
        return "day", 1
    if days <= MARKS * 7:
        return "week", 1
    return "month", -(-days // 1826)  # 60 months in a row are never fewer than 1,826 days


def _settled(ask: Ask, today: date | None = None) -> Ask:
    """The one form an ask has, so that a link and an ask are each other's reverse: a day alone keeps its date in on, and
    the days of a period it is asked over, a period that is the subject's own is left out, and what goes with one page goes
    only with it."""
    ask = replace(ask, timed=ask.timed or ask.over is not None or ask.on is not None)
    asked = [w for w in ask.wants if not w.out]
    if len(asked) == 1 and asked[0].name == "day" and asked[0].day and ask.on is None:
        ask = replace(ask, on=(asked[0].day,) * 2)
        ask = replace(ask, wants=tuple(replace(w, day=None) for w in ask.wants))
    if [w.name for w in asked] == ["day"] and not ask.questions and ask.on is None and ask.over is not None and today:
        first, last = days_over(ask.over, today)
        ask = replace(ask, on=(first or rules.EARLIEST, last))
    if ask.on is not None or ask.over == period(replace(ask, over=None)):
        ask = replace(ask, over=None)
    held = {w.name for w in asked}
    return replace(ask, closed=ask.closed and "goals" in held, scale=ask.scale if "climbs" in held else None)


# ---------------------------------------------------------------- a question of the assistant's own

# The filters whose values are Spotter's own words, with the words; none for true or false. A filter that is not here is by
# text of the person's own, so a question that holds one has an answer and no link.
EXERCISE_FILTERS = ("exercise", "exercises", "activity", "family")
FILTERS: dict[str, tuple[str, ...]] = {
    "meal": tuple(rules.MEALS), "kind": tuple(rules.MEASUREMENTS), "region": exercises.REGION_NAMES,
    "category": (*exercises.CATEGORIES, *exercises.CARDIO_CATEGORIES), "muscle": exercises.MUSCLE_NAMES,
    "estimated": (), "macros_estimated": ()}
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,39}", re.ASCII)
_ORDER = re.compile(r"-?[a-z][a-z0-9_]{0,59}", re.ASCII)
LISTS = {"by": "group_by", "fields": "fields"}  # the link's word for a list of field names
LIMIT_DIGITS = re.compile(r"[1-9][0-9]{0,2}", re.ASCII)


@lru_cache(maxsize=1)
def _spoken() -> tuple[dict[str, str], dict[str, str]]:
    """Every name, alias and plain word of the exercise list: by its key, and by how a link writes it. A name wins."""
    said = [*exercises.WORDS, *exercises.ALIASES, *exercises.BY_NAME]
    return {_key(t): t for t in said}, {links.slug(t): t for t in said}


def _filter_text(name: str, value) -> str:
    """A filter's value as a link writes it, or NoLink."""
    if name in EXERCISE_FILTERS and isinstance(value, str):
        own = _OWN.fullmatch(value)
        if own and _id(own[1]):
            return f"own-{own[1]}"
        known = _spoken()[0].get(_key(value))
        if known:
            return links.slug(known)
    elif name in ("estimated", "macros_estimated") and isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, str):
        known = next((w for w in FILTERS.get(name, ()) if _key(w) == _key(value)), None)
        if known:
            return known.replace("_", "-").replace(" ", "-")
    raise NoLink("A link cannot hold a filter by the person's own words.")


def _filter_value(name: str, text: str):
    """What a link's text for a filter's value stands for, or None."""
    if name in EXERCISE_FILTERS:
        own = _OWN.fullmatch(text.replace("own-", "own:", 1))
        return own[0] if own and _id(own[1]) else _spoken()[1].get(text)
    if name in ("estimated", "macros_estimated"):
        return {"true": True, "false": False}.get(text)
    return next((w for w in FILTERS.get(name, ()) if w.replace("_", "-").replace(" ", "-") == text), None)


def _checked(pattern: re.Pattern, value) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value.strip()):
        raise NoLink("A link cannot hold this question.")
    return value.strip()


def _question_text(sent: dict) -> str:
    """A question as a link writes it, or NoLink:
    lift_sets,by:week,total:sets:sum,only:muscle:chest,from:2026-10-01,to:2026-12-22,order:-sets_sum,limit:20"""
    held = {k: v for k, v in sent.items() if v is not None and v != "" and v != [] and v != {}}
    parts = [_checked(_FIELD, held.pop("area", None))]

    def several(value) -> list:
        return value if isinstance(value, list) else [value]

    for word, field in LISTS.items():
        if field in held:
            parts.append(":".join([word, *(_checked(_FIELD, v) for v in several(held.pop(field)))]))
    for word, field in (("total", "totals"), ("only", "filters")):
        rows = held.pop(field, {})
        if not isinstance(rows, dict):
            raise NoLink("A link cannot hold this question.")
        for name, value in rows.items():
            name = _checked(_FIELD, name)
            values = [_checked(_FIELD, v) if word == "total" else _filter_text(name, v) for v in several(value)]
            parts.append(":".join([word, name, *values]))
    for word, field in (("from", "from_date"), ("to", "to_date")):
        if field in held:
            if _iso(str(held[field])) is None:
                raise NoLink("A link cannot hold this question.")
            parts.append(f"{word}:{held.pop(field)}")
    if "order" in held:
        parts.append("order:" + _checked(_ORDER, held.pop("order")))
    if "limit" in held:
        parts.append("limit:" + _checked(LIMIT_DIGITS, str(held.pop("limit"))))
    if held:  # a cursor is one page of an answer, and any other field is none of get_data's
        raise NoLink("A link cannot hold this question.")
    return ",".join(parts)


def _question(text: str) -> dict | None:
    """_question_text's reverse. None when any part of it cannot be read: a question half read is another question."""
    area, *parts = text.split(",")
    if not _FIELD.fullmatch(area):
        return None
    out: dict = {"area": area}
    for part in parts:
        word, *values = part.split(":")
        if not values or not all(values):
            return None
        if word in LISTS and LISTS[word] not in out and all(_FIELD.fullmatch(v) for v in values):
            out[LISTS[word]] = values
        elif word in ("total", "only") and len(values) > 1 and _FIELD.fullmatch(values[0]):
            name, rest = values[0], values[1:]
            field = {"total": "totals", "only": "filters"}[word]
            read = [v if _FIELD.fullmatch(v) else None for v in rest] if word == "total" else [
                _filter_value(name, v) for v in rest]
            if None in read or name in out.get(field, {}) or (isinstance(read[0], bool) and len(read) > 1):
                return None
            out.setdefault(field, {})[name] = read[0] if isinstance(read[0], bool) else read
        elif len(values) == 1 and word in ("from", "to") and f"{word}_date" not in out and _iso(values[0]):
            out[f"{word}_date"] = values[0]
        elif len(values) == 1 and word == "order" and word not in out and _ORDER.fullmatch(values[0]):
            out[word] = values[0]
        elif len(values) == 1 and word == "limit" and word not in out and LIMIT_DIGITS.fullmatch(values[0]):
            out[word] = int(values[0])
        else:
            return None
    return out


# ================================================================ the link

LINK_KEYS = ("show", "q", "on", "over", "less", "closed", "scale")
SENT_MAX = 8 * LINK_MAX  # past this nothing is read: every mark and every % of the longest link fits well under it
ONE_DAY = "day"


def read_link(query: str, today: date | None) -> Ask | None:
    """The ask a link holds, in its one form. query: the address after its ?, as it came. None, and so the 404, when no name
    in it can be read, its days cannot, or what it says is too long; never today's in their place. A name that cannot be
    read beside others is left out, and dropped says so.

    Anyone can write a link, so: a key it does not know is ignored, which takes every mark (saved, deleted, a zone saved)
    off; a key sent twice with two values is no link; a text that is not Spotter's own form, byte for byte once its percent
    signs are undone, is not read. today None (nobody is signed in yet): a day still to come is not known as one, so read it
    again with today before anything is drawn."""
    if not isinstance(query, str) or len(query) > SENT_MAX:
        return None
    sent: dict[str, str] = {}
    questions: list[str] = []
    for pair in query.removeprefix("?").split("&"):
        key, _, value = pair.partition("=")
        key = unquote(key).lower()
        if key not in LINK_KEYS:
            continue
        # Any mark or letter past ASCII is a ? here, which no name holds: never one that only looks like, or folds to, ours.
        value = unquote(value, errors="replace").encode("ascii", "replace").decode().lower()
        if key == "q":
            questions.append(value)
        elif sent.setdefault(key, value) != value:
            return None

    dropped = False
    wants: list[Want] = []
    if not {"show", "less"} & set(sent) and not questions:
        wants = [Want(ONE_DAY, None, None, None, False)]
    asked = [name for name in sent.get("show", "").split(",") if name]
    less = []
    for word in filter(None, sent.get("less", "").split(",")):
        if word in NOT_KEPT:
            less.append(word)
        else:
            asked.append(word)  # Spotter may have learned to keep it since
    dropped |= len(asked) + len(questions) > NAMES_MAX
    asked = asked[:NAMES_MAX]  # the one cut, before anything is asked of the names
    for name in asked:
        want = _want(name, today)
        if want is None:
            dropped = True
        elif want not in wants:
            wants.append(want)
    found = []
    for text in questions[:max(0, NAMES_MAX - len(wants))]:
        question = _question(text)
        if question is None:
            dropped = True
        elif question not in found:
            found.append(question)
    if not (found or less or any(not w.out for w in wants)):
        return None

    on = None
    if "on" in sent:
        days = [_iso(day) for day in sent["on"].split(",")]
        if len(days) > 2 or None in days or days[0] > days[-1] or (today is not None and days[-1] > today):
            return None
        on = (days[0], days[-1])
    scale = next((s for s in SCALES if s.lower() == sent.get("scale")), None)
    dropped |= "scale" in sent and scale is None and any(w.name == "climbs" for w in wants)
    ask = _settled(Ask(tuple(wants), tuple(found), on, _over(sent.get("over"), today)[0], tuple(dict.fromkeys(less)),
                       sent.get("closed") == "1", scale, dropped), today)
    return ask if _fits(_text(ask)) else None


def _fits(text: str) -> bool:
    return len(links.VIEW_PATH) + 1 + len(text) <= LINK_MAX


def _text(ask: Ask) -> str:
    names = [link_name(w) for w in ask.wants]
    if not (names or ask.questions or ask.less):
        raise NoLink("Nothing was asked for.")
    if not set(ask.less) <= set(NOT_KEPT) or ask.scale not in (None, *SCALES):
        raise NoLink("A link holds Spotter's own names, days and ids alone.")
    if not all(_held_day(day, None) for day in (*(ask.on or ()), ask.over) if isinstance(day, date)):
        raise NoLink("A link holds no day before the first an entry can have.")
    out = []
    if names and (names != [ONE_DAY] or ask.questions or ask.less):
        out.append("show=" + ",".join(names))
    out += [f"q={_question_text(q)}" for q in ask.questions]
    if ask.on is not None:
        out.append("on=" + ",".join(dict.fromkeys(day.isoformat() for day in ask.on)))
    if ask.over is not None:
        out.append("over=" + (ask.over.isoformat() if isinstance(ask.over, date) else ask.over))
    if ask.less:
        out.append("less=" + ",".join(ask.less))
    if ask.closed:
        out.append("closed=1")
    if ask.scale is not None:
        out.append(f"scale={ask.scale}")
    return "&".join(out)


def query(ask: Ask) -> str:
    """The one link of an ask, from after its ? on: links.view(query(ask)). "" is today's page. read_link gives the same ask
    back, but for dropped. NoLink when a link cannot say the ask in full: it is past LINK_MAX, or holds a scale or a filter
    that is the person's own text."""
    text = _text(_settled(ask))
    if not _fits(text):
        raise NoLink("The link would be too long.")
    return text


# ================================================================ the reader of an ask

Find = Callable[[str], Iterable[str]]


class FindFailed(Exception):
    """What find raises when the record could not be read, so whether the word names anything is not known."""


_COMMA = re.compile(r"\s*,\s*")
_AND = re.compile(r"\s*(?:,|&|\+|\band\b)\s*")
_SAID_DAY = re.compile(r"(.+?) (?:on )?(today|yesterday|[0-9]{4}-[0-9]{2}-[0-9]{2})", re.ASCII)
_GOAL = re.compile(r"goals? (?:for |of |on )?(.+)|(.+?) goals?")
_OUT = re.compile(r"(?:no|without) (.+)")
_WHOSE = re.compile(r"(?:my|the) (?=.)")  # before a name, they say nothing of which thing it is
_IS_CLOSED = r"(?:closed|hit|dropped|reached|met|done|finished|completed|achieved|past|old)"
_CLOSED_GOALS = re.compile(rf"(?:(?:all|the|my|which) )*(?:{_IS_CLOSED} goals|goals (?:that )?(?:(?:i|were|are) )?(?:have )?{_IS_CLOSED})"
                           rf"(?: (?:and|or) {_IS_CLOSED})?")
# A thing on one grading scale: "V climbs", "climbs by grade on the French scale".
_ON_SCALE = tuple(map(re.compile, (r"(?P<of>.+),? (?:in|on|by|using) (?:the |my )?(?P<scale>.+?)(?: scale| grades?| system)?",
                                   r"(?P<scale>.+?)(?:[- ]scale)? (?P<of>\S+(?: by .+)?)")))
SCALE = "scale:"  # before what may be a grading scale's name: find gives Spotter's own name for it, or the person's
# Words that add nothing after a thing that is measured: "water intake" is water.
ADDS_NOTHING = ("intake", "amount", "level")
# Words that only ask how a thing is going, after its name: "leg measurements" is legs, "bench progress" is bench. The list
# is closed, and none of them names a thing. Each is left out only when the rest is a whole name.
GOING = ("progress", "progression", "trend", "history", "stats", "data", "performance", "measurement")
# The same after a lift alone: its figure is its estimated max.
LIFT_MAX = ("one rep max", "estimated max", "1rm", "e1rm", "max")  # the longer first
TRAINING = "training"  # one more, after a thing that is trained: "weight training" is not body weight
# How people say that two things go together. Only "by" is read; the others say what kind of near name to offer.
_SAYS_BY = re.compile(r"\bby\b")
_AGAINST = re.compile(r"\b(?:by|versus|vs|compared?|against)\b")
# How people ask for a thing some time after another. "The day after a run" is after running.
_THEN = {said: word for word, lag in LAGS.items() for said in lag.asked}
_SAYS_AFTER = re.compile(
    rf",? (?:on |at |in )?(?:the |my )?(?:next )?({'|'.join(_THEN)}) (?:after|following) (?:a |an |the |my )?")
# However else that time is said, for a name that is offered: "squat and run, compare the day after".
_LATER = {said: lag for lag in LAGS.values() for said in lag.later}
_LATER_SAID = re.compile(rf"\b(?:{'|'.join(_LATER)})\b")
# How people name a limit: a word and a number, or a number and a word. "10k steps" is 10,000.
_NUMBERS = {word: n for n, word in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1)}
_FIGURE = rf"(?P<n>[0-9][0-9,]*(?:\.[0-9]+)?|{'|'.join(_NUMBERS)})(?P<k> ?k\b)?(?: ?(?P<unit>[a-z]+))?"
_WAY_SAID = {"under": ("under", "below", "less than", "fewer than", "lower than", "<"),
             "over": ("over", "above", "more than", "higher than", "greater than", "exceeding", ">"),
             "from": ("at least", "no less than", "minimum of", ">="),
             "upto": ("at most", "no more than", "up to", "maximum of", "<=")}
_WAY_OF = {word: way for way, words in _WAY_SAID.items() for word in words}
_LIMIT_FIRST = re.compile(rf"(?<!\w)(?P<way>{'|'.join(sorted(map(re.escape, _WAY_OF), key=len, reverse=True))}) ?{_FIGURE}")
_LIMIT_LAST = re.compile(rf"(?<!\w){_FIGURE}(?: ?(?P<more>\+|plus\b|or (?:more|over|above|higher|longer)\b)|"
                         r" (?P<less>or (?:less|fewer|under|below|lower)\b))")
_BETWEEN_TWO = re.compile(r"\bbetween [0-9]")
# A unit as it is said: the unit a figure is kept in, and how many of that one of it is.
_UNITS = {word: (unit, times) for unit, times, words in (
    ("h", 1, ("h", "hr", "hrs", "hour", "hours")), ("min", 1, ("min", "mins", "minute", "minutes")),
    ("kcal", 1, ("kcal", "kcals", "cal", "cals", "calorie", "calories")), ("g", 1, ("g", "gram", "grams")),
    ("kg", 1, ("kg", "kgs", "kilo", "kilos")), ("kg", formatting.LB, ("lb", "lbs", "pound", "pounds")),
    ("steps", 1, ("steps", "step")), ("ml", 1, ("ml",)), ("ml", 1000, ("l", "litre", "litres", "liter", "liters")),
    ("bpm", 1, ("bpm",)), ("cm", 1, ("cm",)), ("cm", rules.UNITS["length_unit"]["in"], ("inch", "inches")),
    ("sets", 1, ("set", "sets"))) for word in words}
_TIMES = {("min", "h"): 1 / 60, ("h", "min"): 60}
_SIDE_FILLS = re.compile(r"\b(?:days?|nights?|with|of|on|when|where|is|are|was|were|in|at|a|an|the|my|i|had|have|got|ate|eat|eaten|"
                         r"did|do|drank|logged|by|after|it|that|per)\b")
_SLEPT = re.compile(r"\b(?:slept|sleeping|asleep)\b")
_ON_DAYS = re.compile(r",? (?:by|after|on|when|if|with|following|for) ")
# How people ask when a thing gets to a figure, and what it gets to by a day.
_WHEN = re.compile(r"(?:when (?:will|can|do|might) (?:i|my)|how long (?:until|till|before) (?:i|my)|(?:day|date) (?:i|my)) "
                   r"(?:hit |reach |be |get to )?")
_WHAT_THEN = re.compile(r"(?:what|how much|how heavy) (?:will|can|could|might) (?:i|my) ")
_TO_GET_TO = re.compile(r"(.+?) (?:to|hits?|reach(?:es)?|gets? to|be) ([0-9][0-9,]*(?:\.[0-9]+)?) ?([a-z]+)?", re.ASCII)
_FIGURE_LAST = re.compile(r"(.+?) ([0-9][0-9,]*(?:\.[0-9]+)?) ?([a-z]+)?", re.ASCII)
_OVER_A_DISTANCE = re.compile(
    r"(.+?) (?:an? )?([0-9]+(?:\.[0-9]+)?) ?(k|km|kms|kilomet(?:re|er)s?|mi|miles?) (?:in|to|under|in under) "
    r"(?:([0-9]+):([0-5][0-9])|([0-9]+(?:\.[0-9]+)?) ?(?:m|min|mins|minutes?)?)", re.ASCII)
[_SPELL_ALONE] = _phrases("SPELL")
_AHEAD_SAID = re.compile(r".+ ahead to [0-9-]{10}", re.ASCII)  # a Timed's words, with a day or with what is none
_BETWEEN = re.compile(rf"{_AGAINST.pattern}|\b(?:with|to|than)\b|[,.]")
LEFT_OUT = {"goals": "goal", "progress": "workouts"}  # a page's word, as the piece it leaves out of a day
TEXT_MAX = 200  # longer than any two names there are
READ_MAX = 3 * NAMES_MAX  # names looked at in one ask: past NAMES_MAX read, each is a miss
NEAR_MISSES = 3  # the misses of an ask that are given near names: nobody reads 30 lists of them
FALLBACK = ("measurements", "trends", "day")  # what is offered when nothing is near
# How alike a text and a name are spelled, 0 to 1, for the name to be offered. At 0.8 every name of 5 letters or more is
# still found with any one letter lost, added, changed or swapped. Lower, everyday words reach a name that has nothing to do
# with them: "mood" is 0.75 like food, "tomorrow" 0.67 like TRX Row, "how am i doing" 0.6 like One Arm KB Swing.
NEAR_CUTOFF = 0.8
# Words that names hold and that say nothing alone: a text that shares only these with a name is not near it.
SAYS_NOTHING = frozenset((
    "the", "a", "to", "on", "up", "in", "from", "with", "and", "all", "every", "one", "two", "over", "through", "out", "good",
    "morning", "high", "low", "full", "free", "power", "strength", "class", "exercise", "day", "today"))


class _Reader:
    """Reads the names of one ask. Each method gives what a text means: wants, and words of NOT_KEPT; [] when it cannot be
    read whole."""

    def __init__(self, find: Find, today: date, pounds: bool = False):
        self.find, self.today, self.pounds = find, today, pounds
        self.asked: dict[str, tuple[Want, ...]] = {}  # each word is looked up once
        self.going_on: dict[str, tuple[str, ...]] = {}  # and so is each of what was going on
        self.broken: dict[str, FindFailed] = {}  # the words that could not be
        self.failed: FindFailed | None = None  # set by any of them, until it is cleared

    def looked(self, word: str) -> Iterable[str]:
        """find's names for a word. When it fails: none, and failed says so."""
        if word not in self.broken:
            try:
                return self.find(word)
            except FindFailed as error:
                self.broken[word] = error
        self.failed = self.broken[word]
        return ()

    def found(self, word: str) -> list[Want]:
        if len(word) > rules.NAME_MAX and not word.startswith("goal:"):  # longer than any exercise's name
            return []
        if word not in self.asked:
            out = [_want(name) for name in self.looked(word)]
            if word in self.broken:
                return []
            if None in out:
                raise ValueError("find gives names as a link writes them.")
            self.asked[word] = tuple(out[:NAMES_MAX])
        return list(self.asked[word])

    def plain(self, text: str) -> list:
        """One thing said on its own, read as it is said, then without a word that adds nothing, then without those that only
        ask how it is going. A whole name always wins."""
        return self.whole(text) or self.bare(text) or self.going(text)

    def going(self, text: str) -> list:
        """A thing with words of GOING or TRAINING after its name, as the name alone reads. A place with a tape is its area
        when it is trained: a tape has no training. A name as a link writes it takes no word after it."""
        at = next((text.removesuffix(f" {said}") for said in LIFT_MAX if text.endswith(f" {said}")), "")
        if at and ":" not in at and "~" not in at:
            out = self.whole(at)
            return out if all(isinstance(t, Want) and t.name == "lift" for t in out) else []
        rest, _, last = text.rpartition(" ")
        key = _key(last)
        if not rest or ":" in text or "~" in text or key not in {*map(_key, GOING), TRAINING}:
            return []
        out = self.plain(rest)
        if key != TRAINING:
            return out
        out = [replace(t, name="area", which=_tape_areas()[t.name]) if isinstance(t, Want) and t.name in _tape_areas() else t
               for t in out]
        return out if all(isinstance(t, Want) and _trained(t.name) for t in out) else []

    def bare(self, text: str) -> list:
        """A thing that is measured, or a score that is not kept, with a word of ADDS_NOTHING after it."""
        rest, _, last = text.rpartition(" ")
        if not rest or _key(last) not in ADDS_NOTHING:
            return []
        out = self.whole(rest)
        return out if all(isinstance(t, str) or (t.name not in NAMED and _daily(t.name) in ("level", "amount") and not (
            t.by or t.day or t.out)) for t in out) else []

    def whole(self, text: str) -> list:
        """Spotter's own words come before the exercise list: the narrow thing first. "My" or "the" before a name is taken off
        only when the name does not read with it, so The Hundred stays itself."""
        if ":" in text or "~" in text:  # a name as a link writes it
            want = _want(text, self.today)
            return [want] if want else []
        key = _key(text)
        if not key:
            return []
        meant = (AS_WRITTEN[text],) if text in AS_WRITTEN else _words().meant.get(key)
        if meant:
            return [_want(name) for name in meant]
        word = _not_kept().get(key)
        if word:
            return [word]
        if _CLOSED_GOALS.fullmatch(text):
            return [replace(_want("goals"), told=CLOSED)]
        goal = _GOAL.fullmatch(text)
        whose = _WHOSE.match(text)
        return (self.goal(goal[1] or goal[2]) if goal else []) or self.found(text) or (
            self.whole(text[whose.end():]) if whose else [])

    def goal(self, text: str) -> list[Want]:
        """The goals about what the text names, else the one it is the label or the id of."""
        if _id(text):
            return [Want("goal", text, None, None, False)]
        if _GOAL.fullmatch(text):  # a goal is about no goal: only a label holds the word again
            return self.found(f"goal:{text}")
        def about(things: list) -> list[Want]:
            return [g for t in things if isinstance(t, Want) for g in self.found(f"goal:{link_name(t)}")]
        return about(self.whole(text) or self.bare(text)) or self.found(f"goal:{text}") or about(self.going(text))

    def side(self, measure: Want, text: str) -> list[str]:
        """What a measure is compared by: a group it holds itself, a side's own word, then anything with a number a day.
        "day" or "days" after it adds nothing, nor does "my" or "the" before it."""
        thing = link_name(replace(measure, by=None, day=None))
        for said in (text, re.sub(r" days?$", "", text), _WHOSE.sub("", re.sub(r" days?$", "", text), count=1)):
            key = _key(said)
            words = _side_words(PIECES, measure.name)
            if key in words:
                by = words[key]
                return [by] if by and _by(thing, by) else []
            out = []
            if any(isinstance(other, Want) and other.name == "food" for other in self.bare(said)):
                # How much was eaten: the number, never one group a food.
                return ["calories"] if _by(thing, "calories") else []
            for other in self.plain(said):
                if isinstance(other, str):
                    out.append(other)
                elif not (other.by or other.day or other.out):
                    name = link_name(other)
                    if name == thing:  # by itself: refused whole, never without the part that says nothing
                        return []
                    if _by(thing, name):
                        out.append(name)
            if out:
                return out
        cut = self.limit(text)
        return [by] if cut and (by := _by(thing, cut)) else []

    def limit(self, text: str) -> str | None:
        """A limit as a side has it: under 6 hours of sleep is sleep:under-6. What it is of is said, or its unit says it. A
        weight with no unit is in the person's own; no other figure is taken in a unit that was not said and could be two."""
        found = _LIMIT_FIRST.search(text) or _LIMIT_LAST.search(text)
        if not found or _BETWEEN_TWO.search(text):
            return None
        said, held = found["unit"] or "", found.groupdict()
        kept, times = _UNITS.get(said, (None, 1))
        rest = text[:found.start()] + " " + ("" if kept else said) + " " + text[found.end():]
        rest = " ".join(_SIDE_FILLS.sub(" ", _SLEPT.sub("sleep", rest)).split())
        if rest:
            named = self.plain(rest)
            things = [link_name(t) for t in named] if all(
                isinstance(t, Want) and not (t.by or t.day or t.out) for t in named) else []
        else:
            things = [p.name for p in PIECES if p.by_unit and p.unit == kept]
        if len(things) != 1:
            return None
        [thing] = things
        unit = unit_of(thing)
        if unit is None or kept is None and unit == "ml":  # 2 of water: litres or millilitres
            return None
        if kept is None:
            times = formatting.LB if unit == "kg" and self.pounds else 1
        elif kept != unit:
            if (kept, unit) not in _TIMES:
                return None
            times = _TIMES[kept, unit]
        number = float(_NUMBERS.get(found["n"]) or found["n"].replace(",", "")) * (1000 if found["k"] else 1)
        way = _WAY_OF[held["way"]] if held.get("way") else "from" if held.get("more") else "upto"
        cut = f"{thing}:{way}-{_kept(number, times)}"
        return cut if limit(cut) else None

    def limited(self, text: str) -> list:
        """X after nights under 6 hours, on days over 150 g protein, when sleep is under 6 hours."""
        if not (_LIMIT_FIRST.search(text) or _LIMIT_LAST.search(text)):
            return []
        for at in _ON_DAYS.finditer(text):
            cut = self.limit(text[at.end():])
            out = [_by(link_name(m), cut) and replace(m, by=_by(link_name(m), cut)) for m in self.measures(text[:at.start()])
                   ] if cut else []
            if out and all(out):
                return out
        return []

    def measures(self, text: str) -> list[Want]:
        """The things a text names that have a figure a day, or none when any of them has not."""
        out = self.each(text, self.plain)
        return out if all(isinstance(m, Want) and not (m.by or m.day or m.out) and _daily(m.name) for m in out) else []

    def timed(self, sent: Timed) -> list:
        """A name with a time of its own: all it names has that time, or, where that cannot be, the last of them alone."""
        def with_it(text: str) -> list:
            if sent.to:
                return self.gets_to(_WHAT_THEN.sub("", text, count=1), f"to-{sent.to}")
            if sent.on:
                return self.dated(text, sent.on)
            return [replace(m, by=side_of(sent.against)) for m in self.measures(text)] or (
                self.one(text) if sent.shared and not self.plain(text) else [])
        return self.each(_folded(sent.text) or "", self.one, with_it)

    def spells(self, words: str, how: str = SPELL) -> list[str]:
        """What was going on under those words, by the names a link has for it, the latest first. how: SPELL or EVERY."""
        word = how + words
        if word not in self.going_on:
            self.going_on[word] = tuple(self.looked(word)) if len(words) <= rules.NAME_MAX else ()
        return list(self.going_on[word])

    def things(self, row: Answer, found: re.Match) -> list:
        """What an answer is asked of: what the text names, or the one thing it is about when it names none."""
        named = found.groupdict().get("of")
        if named:
            return self.each(named, self.plain)
        return [_want(name) for name in (row.of(found, self) if callable(row.of) else filter(None, [row.of]))]

    def sides(self, row: Answer, found: re.Match) -> list[tuple[object, str | None]]:
        """What an answer is asked of, each with that side of it."""
        return [(t, row.side(found, self, t.name) if callable(row.side) and isinstance(t, Want) else row.side)
                for t in self.things(row, found)]

    def asked_of(self, text: str) -> list:
        """An answer of its own (ANSWERS): of what the text names, or of the one thing it is about when it names none."""
        for row, found in _asked_for(text):
            sides = self.sides(row, found)
            out = [replace(t, by=by) for t, by in sides if by and isinstance(t, Want) and not (t.by or t.day or t.out)
                   and _by(link_name(t), by)]
            if out and len(out) == len(sides):
                return out
        return []

    def to_come(self, text: str) -> list:
        """Bench to 120 kg, when will I weigh 75 kg, and running 5 km in 25 minutes."""
        when = _WHEN.match(text)
        text = text[when.end():] if when else text
        timed = _OVER_A_DISTANCE.fullmatch(text)
        if timed:
            km = _kept(float(timed[2]), formatting.MI if timed[3].startswith("mi") else 1)
            minutes = int(timed[4]) + int(timed[5]) / 60 if timed[4] else float(timed[6])
            return self.gets_to(timed[1], f"at:{_kept(minutes)}-over-{km}")
        found = _TO_GET_TO.fullmatch(text) or (_FIGURE_LAST.fullmatch(text) if when else None)
        if not found:
            return []
        kept, times = _UNITS.get(found[3] or "", (None, 1))
        out = self.gets_to(found[1], "at:1")
        of = out and piece(out[0].name).ahead
        if not out or found[3] and kept != of:
            return []
        if kept is None and self.pounds and of == "kg":
            times = formatting.LB
        return self.gets_to(found[1], f"at:{_kept(float(found[2].replace(',', '')), times)}")

    def gets_to(self, what: str, by: str) -> list:
        """The one thing a text names, with what is ahead of it, or none when it can not be given for that thing."""
        out = [_want("weight")] if what in ("weigh", "be") else self.measures(what)
        return [replace(out[0], by=by)] if len(out) == 1 and ahead_to(out[0].name, by) else []

    def each(self, text: str, read: Callable[[str], list], last: Callable[[str], list] | None = None) -> list:
        """One name, or several joined by a comma, "and" or a plus: whole first, so Clean and Jerk stays one, then by its
        commas, so it does beside another too. [] at the first that cannot be read. last: how what stands at the end is read,
        when that is not as the rest."""
        out = (last or read)(text)
        if out:
            return out
        cut = _COMMA if "," in text else _AND
        parts = [p for p in cut.split(text) if p and p != text]
        for n, part in enumerate(parts, 1):
            found = self.each(part, read, last if n == len(parts) else None)
            if not found:
                return []
            out += found
        return out

    def compared(self, text: str) -> list:
        """X by Y, at the first "by" with both sides readable: a name may hold a "by" of its own."""
        for at in re.finditer(r" by ", text):
            measures, said = self.each(text[:at.start()], self.plain), text[at.end():]
            out = []
            for measure in measures:
                if isinstance(measure, str):  # not kept: said, and the other side is shown
                    other = [w for w in self.each(said, self.plain) if not isinstance(w, Want) or _daily(w.name)]
                    sides = [measure, *other] if other or self.each(said, lambda t: [t] if _side_word(t) else []) else []
                    out.append(sides)
                    continue
                if measure.by or measure.day or measure.out or _daily(measure.name) is None:
                    out.append([])
                    continue
                sides = self.each(said, lambda t, m=measure: self.side(m, t))
                kept = [replace(measure, by=by) for by in sides if by not in NOT_KEPT]
                out.append([*kept, *(by for by in sides if by in NOT_KEPT)] if kept or not sides else [measure, *sides])
            if out and all(out):
                return [w for part in out for w in part]
        return []

    def later(self, text: str) -> list:
        """X the day after Y, two days after Y, or at the next session after Y."""
        for at in _SAYS_AFTER.finditer(text):
            then, out = _THEN[at[1]], []
            for measure in self.each(text[:at.start()], self.plain):
                if not isinstance(measure, Want) or measure.by or measure.day or measure.out or _daily(measure.name) is None:
                    return []
                sides = self.each(text[at.end():], lambda t, m=measure: self.side(m, t))
                kept = [_by(link_name(measure), f"{side}:{then}") for side in sides]
                if not kept or None in kept:
                    return []
                out += [replace(measure, by=by) for by in kept]
            if out:
                return out
        return []

    def one(self, text: str) -> list:
        """Everything one name says, read whole before it is read in parts."""
        whole = self.plain(text)
        if whole:
            return whole
        left = _OUT.fullmatch(text)
        if left:
            names = [replace(w, name=LEFT_OUT.get(w.name, w.name), out=True) for w in self.each(left[1], self.plain)
                     if isinstance(w, Want) and not (w.by or w.day)]
            return names if all(_want("-" + w.name + (f":{w.which}" if w.which else "")) for w in names) else []
        compared = self.compared(text) or self.later(text) or self.limited(text) or self.asked_of(text) or self.to_come(text)
        if compared:
            return compared
        dated = _SAID_DAY.fullmatch(re.sub(r"^(today|yesterday)\W?s (.+)$", r"\2 \1", text))
        if dated:
            return self.dated(dated[1], self.day(dated[2]))
        if text == "yesterday" or _iso(text):
            return self.dated(ONE_DAY, self.day(text))
        return self.on_scale(text)

    def on_scale(self, text: str) -> list:
        """Climbs, or an answer about them, on one grading scale: Spotter's name for it, or the person's own."""
        for found in filter(None, (pattern.fullmatch(text) for pattern in _ON_SCALE)):
            climbs = self.plain(found["of"]) or self.asked_of(found["of"])
            if climbs and all(isinstance(w, Want) and w.name == "climbs" for w in climbs):
                scale = next(iter(self.looked(SCALE + found["scale"])), None)
                if scale:
                    return [replace(w, told=scale) for w in climbs]
        return []

    def day(self, said: str) -> date | None:
        return {"today": self.today, "yesterday": self.today - timedelta(days=1)}.get(said) or _iso(said)

    def dated(self, text: str, day: date | None) -> list:
        wants = self.each(text, self.plain)
        ok = day is not None and day <= self.today and all(
            isinstance(w, Want) and not (w.by or w.day or w.out) and _has_day(w.name) for w in wants)
        return [replace(w, day=day) for w in wants] if ok else []

    def why(self, text: str, sent: Timed | None = None) -> str | None:
        """What to send, or where to ask, for a text that was not read. sent: the time it had. None: Spotter does not know the
        word."""
        said, by, side = f" {text}".partition(" by ")
        said = said.strip()
        if by and not said:
            return f"It needs what is measured before it, such as bench {text}."
        if by and said in {*READY, *OLD, *(word for name in READY for held in (ALSO, AS_ASKED) for word in held.get(name, ()))}:
            return f"A comparison is of one thing with a figure a day: name it in place of {said}, such as bench by {side}."
        if sent and sent.to and self.to_come(sent.text):
            return f"Ask for one of the two: {sent.text}, or the same thing by {sent.to} with no figure."
        if _AHEAD_SAID.fullmatch(text) or _TO_GET_TO.fullmatch(text) or _WHEN.match(text) or _OVER_A_DISTANCE.fullmatch(text):
            return ("What is ahead is given for one lift, body weight, a tape, or a time over a distance: bench to 120 kg, weight "
                    "in 8 weeks, running 5 km in 25 minutes.")
        lacks = next((row.needs for row, found in _asked_for(text)
                      if row.needs and any(by is None for _, by in self.sides(row, found))), None)
        if lacks:
            return lacks
        if any(row.of is None and "of" not in found.groupdict() for row, found in _asked_for(text)):
            return f"It needs what is measured before it, such as bench in {text}."
        if self.spells(_SPELL_ALONE.fullmatch(text)["spell"]):
            return f"It needs what is measured beside it, such as weight around {text}."
        if _BETWEEN_TWO.search(text):
            return "A comparison takes one limit, such as bench by sleep under 6 hours."
        if _LIMIT_FIRST.search(text) or _LIMIT_LAST.search(text):
            return ("A limit splits the days of one thing by another, with its number and unit, such as bench by sleep under 6 "
                    "hours or squat by protein over 150 g.")
        of, _, last = text.rpartition(" ")
        if last in ("sets", "reps", "volume", "tonnage") and any(
                isinstance(t, Want) and t.name == "lift" for t in self.whole(of)):
            return (f"Send {of}: it has its last workouts, set by set. Older ones come from get_data, area lift_sets, with that "
                    "lift as a filter, and date and set_number in fields.")
        return elsewhere(text)

    def nearest(self, text: str) -> tuple[str, ...]:
        """Up to 3 names near one that was not read, each of which can be sent as it is. Only ever offered, never read. A
        text that compares is answered with comparisons: one of its things alone would answer another question."""
        text = text[:rules.NAME_MAX]
        said, by, side = text.partition(" by ")
        if text.startswith("by "):
            text = f"sleep {text}"
        elif by:
            measures = [w for w in self.each(said, self.plain) if isinstance(w, Want) and _daily(w.name)]
            group = next((g for groups in GROUPS.values() for g, words in groups.items() if _key(side) in map(_key, words)), None)
            if group and not (measures and group in GROUPS.get(measures[0].name, {})):
                return tuple(f"{name} by {group}" for name, groups in GROUPS.items() if group in groups)[:rules.CLOSE_SHOWN]
        then = _LATER_SAID.search(text)
        near = self.near_compared(text) if then or _AGAINST.search(text) else ()
        if then:  # squat by running, asked of the day after it
            later = [f"{x} {_LATER[then[0]].words} {y}" for x, by, y in (name.partition(" by ") for name in near) if by]
            near = tuple(name for name in later if self.later(name.casefold())) or near
        return near or _close(text, _near_words(False)) or FALLBACK

    def near_compared(self, text: str) -> tuple[str, ...]:
        """Made of what a text holds. Two things or more set against each other with no "by" are first of all both of them, in
        one text; a side's own word, such as weekdays, or a group, says the days are compared, and so does the word days.
        Then its first thing with a number a day by each other thing or side in it, and by a word spelled nearly as one that
        was not read; with none of these, by weekday. None when it holds nothing."""
        held: list[tuple[str, list]] = []  # each thing or side's word, with what it is read as
        unread: list[tuple[int, str]] = []
        parts = [q for p in _BETWEEN.split(text) if p.strip() for q in (
            [p.strip()] if self.whole(p.strip()) else filter(None, _AND.split(p.strip())))]
        for at, part in enumerate(parts):
            if self.whole(part) or _side_word(part) or _key(part) in _group_words():
                phrases = [part]
            else:
                phrases = [part.rpartition(" ")[0]] if self.bare(part) else _held(part)
            held += [(phrase, self.whole(phrase)) for phrase in phrases]
            if not phrases:
                unread.append((at, part))
        numbers = [(phrase, w) for phrase, read in held for w in read
                   if isinstance(w, Want) and _daily(w.name) and not (w.by or w.day or w.out)]
        first, measure = numbers[0] if numbers else (None, None)
        groups = {_key(w) for g, words in GROUPS.get(measure.name, {}).items() if g not in _words().pieces
                  for w in words} if measure else set()

        both: dict[tuple, str] = {}
        days = any(not read or _key(phrase) in groups or any(isinstance(w, Want) and w.name == ONE_DAY for w in read)
                   for phrase, read in held)
        if not days and not _SAYS_BY.search(text):
            for phrase, read in held:
                both.setdefault(tuple(read), _spoken_as(phrase, read[0]) if len(read) == 1 else phrase)
        out = [", ".join(both.values())] if len(both) > 1 and self.each(", ".join(both.values()).casefold(), self.one) else []
        if measure is None:
            return tuple(out)

        said, sides = _spoken_as(first, measure), []
        if unread and unread[0][0] == 0:  # "slep by run": what was to be measured is the word that was not read
            sides += [f"{near} by {said}" for near in _close(unread[0][1], _near_words(True))]
        for phrase, _ in held:
            for by in self.side(measure, phrase) if phrase != first else ():
                if by in NOT_KEPT:
                    continue
                other = _want(by) if by not in SIDES and by not in GROUPS.get(measure.name, {}) else None
                sides.append(f"{said} by {_spoken_as(phrase, other) if other else by}")
        near_sides = {**{w: words[0] for words in SIDES.values() for w in words}, **_near_words(True)}
        for _, part in unread:
            sides += [f"{said} by {near}" for near in _close(part, near_sides)]
        out += [name for name in dict.fromkeys(sides) if self.compared(name.casefold())]
        return tuple(out or [f"{said} by weekday"])[:rules.CLOSE_SHOWN]


def _asked_for(text: str) -> Iterable[tuple[Answer, re.Match]]:
    """Each row of ANSWERS a text may ask for, with what was said."""
    return ((row, found) for row in ANSWERS for pattern in row.asked if (found := pattern.fullmatch(text)))


def _kept(number: float, times: float = 1) -> str:
    """A number as a link writes it: turned into the unit its thing is kept in and rounded as an entry is, so that what is
    asked for and what was logged in one unit are one figure."""
    return str(rules.keep(float(rules.converted(number, times)), 2)).removesuffix(".0")


@lru_cache(maxsize=1)
def _elsewhere() -> dict[tuple[str, ...], str]:
    return {tuple(_key(w) for w in words.split()): says for says, several in (*ELSEWHERE.items(), *OF_ONE_LIFT.items())
            for words in several}


@lru_cache(maxsize=1)
def _elsewhere_alone() -> frozenset[tuple[str, ...]]:
    """The words of ELSEWHERE alone, each as _elsewhere has it."""
    return frozenset(tuple(_key(w) for w in words.split()) for several in ELSEWHERE.values() for words in several)


def elsewhere(text: str) -> str | None:
    """What to do about a text that names nothing here, by the longest words of ELSEWHERE that it holds."""
    words = [_key(w) for w in re.split(r"[\s_-]+", re.sub(r"[?!.,]", " ", text)) if w]
    held = [(len(said), says) for said, says in _elsewhere().items()
            if any(tuple(words[n:n + len(said)]) == said for n in range(len(words) - len(said) + 1))]
    return max(held, key=lambda h: h[0])[1] if held else None


def _spoken_as(phrase: str, want: Want | str) -> str:
    """A thing as a near name says it: Spotter's own name for it, or, for one of the person's own, their word as sent."""
    if isinstance(want, str) or want.by or want.day or want.out:
        return phrase
    if want.name not in NAMED:
        return want.name.replace("-", " ")
    row = exercises.BY_KEY.get(want.which.replace("-", "_"))
    return row.name if row else CATEGORIES[want.which][:2][-1] if want.which in CATEGORIES else phrase


def _held(text: str) -> list[str]:
    """Spotter's own words that a longer text holds, the longest first at each place: "my sleep on run days" holds sleep and
    run. By its lists alone, as a text of many words would be many searches of the record."""
    words, out, at = text.split(), [], 0
    known = _known(PIECES)
    while at < len(words):
        size = next((n for n in range(min(6, len(words) - at), 0, -1) if _key(" ".join(words[at:at + n])) in known), 0)
        if size:
            out.append(" ".join(words[at:at + size]))
        at += size or 1
    return out


@lru_cache(maxsize=4)
def _known(rows: tuple[Piece, ...]) -> frozenset[str]:
    return frozenset(map(_key, _near_built(rows, False))) | _all_side_words() | _group_words()


@lru_cache(maxsize=256)
def _side_words(rows: tuple[Piece, ...], name: str) -> dict[str, str | None]:
    """What a word after "by" is for a thing, before it is looked for anywhere else: a group the thing holds, or a word of
    SIDES. None: a group it does not hold, so "sleep by meal" is refused, as a night holds no meal. Food is a number too."""
    own, pieces = GROUPS.get(name, {}), {p.name for p in rows}
    others = {_key(w): None for groups in GROUPS.values() for g, words in groups.items() if g not in own and g not in pieces
              for w in words}
    return {**{_key(w): by for by, words in SIDES.items() for w in words},
            **{_key(w): g for g, words in own.items() for w in words}, **others}


@lru_cache(maxsize=1)
def _all_side_words() -> frozenset[str]:
    return frozenset(_key(w) for words in SIDES.values() for w in words)


@lru_cache(maxsize=1)
def _group_words() -> frozenset[str]:
    return frozenset(_key(w) for groups in GROUPS.values() for words in groups.values() for w in words)


def _side_word(text: str) -> bool:
    return _key(text) in _all_side_words()


@lru_cache(maxsize=1)
def _not_kept() -> dict[str, str]:
    return {**{_key(word): word for word in NOT_KEPT}, **{_key(also): word for also, word in NOT_KEPT_ALSO.items()}}


def _near_words(daily: bool) -> dict[str, str]:
    """The words a near name is looked for among, each with what is offered for it; daily: only what a side can be.
    The person's own exercises are among them (rules.OWN)."""
    return {**_near_built(PIECES, daily), **{name.casefold(): name for name in rules.OWN.get().names().values()}}


@lru_cache(maxsize=4)
def _near_built(rows: tuple[Piece, ...], daily: bool) -> dict[str, str]:
    held = {p.name: p for p in rows}
    said = {p.name.replace("-", " "): p.name.replace("-", " ") for p in rows
            if p.name not in NAMED and p.name != "notes" and (p.daily or not daily)}
    if not daily:
        said |= {name: name for name in READY} | {"measurements": "measurements"}
        said |= {f"{area} area": f"{area} area" for area in (*exercises.AREAS, *exercises.WIDER)}
        said |= {place: place for place in (*exercises.AREAS, *exercises.WIDER, *exercises.MUSCLE_NAMES)}
    said |= {word: words[1] if len(words) > 1 else word for words in CATEGORIES.values() for word in words}
    said |= {word: name.replace("-", " ") for name, words in ALSO.items() for word in words
             if not daily or (name in held and held[name].daily)}
    said |= {name.casefold(): name for name in exercises.BY_NAME}
    others = {**{text.casefold(): name for text, name in exercises.ALIASES.items()},
              **{word: row["default"] for word, row in exercises.WORDS.items()}}
    return {**others, **said}


@lru_cache(maxsize=8192)
def _split(text: str) -> frozenset[str]:
    """The words of a text, folded, a hyphen as a space: "Pull-Ups" is pull and up."""
    return frozenset(_key(w) for w in re.split(r"[\s/-]+", text)) - {""}


def _close(text: str, among: dict[str, str]) -> tuple[str, ...]:
    """Up to 3 of among near a text: those spelled nearly the same, then those it holds whole ("my waist"), then those that
    hold all it says ("press")."""
    said = _split(text)
    asked = said - SAYS_NOTHING
    near = get_close_matches(text, list(among), n=4 * rules.CLOSE_SHOWN, cutoff=NEAR_CUTOFF)
    near += sorted((s for s in among if _split(s) <= said and _split(s) - SAYS_NOTHING), key=len, reverse=True)
    near += [s for s in among if asked and asked <= _split(s)]
    return tuple(dict.fromkeys(among[n] for n in near))[:rules.CLOSE_SHOWN]


def named(show, over, on: tuple[date, date] | None, find: Find, *, today: date, pounds: bool = False,
          against: tuple[date, date] | str | None = None) -> tuple[Ask, list[dict]]:
    """The ask in what an assistant sent, in its one form, and what in it could not be read.

    show: 1 to 10 names, the main one first, each a text or an object of get_data's fields; one alone may come outside a
    list, and is one name. One with a time in it comes from app.times as a Timed. A whole sentence is a miss. over: a
    period, as sent. on: the first and last of certain days, in place of over; a first day alone goes as over.

    find(word) gives the person's own things a word names, each as a link writes it: a lift or an activity as get_progress
    finds it (each lift a plain word fits that they logged, or its first with none), one of their own by its id. For
    "goal:<thing>", such as goal:lift:bench-press or goal:weight, their goals about that thing, and for "goal:<words>" the
    goal with that label. Nothing when there is none; never a near one.

    Each miss is {field: "show", "over" or "on", name: what was sent, cut to 80 characters, nearest: names that can be sent
    as they are}. The first NEAR_MISSES names not read have a nearest, the rest an empty one; a period not read has the
    words of PERIODS. why, where there is one, says what to send for it or where to ask. A name that find could not look up
    is a miss with failed True and no nearest; when it was all there was, FindFailed is raised again. A miss is never silent
    and never read as something else. With no wants, questions or
    less in the ask there is nothing to answer: refuse, with the nearest. A miss of "over" or "on" leaves the subject's own
    time, which is not what was asked: say so or refuse.

    against: the second time that the call says for every name, as Timed has it. Each thing that is read and is not set against
    the second time said for it, its own name's or else the call's, is told in Ask.unset."""
    reader = _Reader(find, today, pounds)
    missed: list[dict] = []
    wants: list[Want] = []
    questions: list[dict] = []
    less: list[str] = []
    unset: list[dict] = []
    told: dict[str, set[str | None]] = {}  # what was said with each name of a thing, by the thing (Want.told)

    def miss(field: str, sent, nearest=(), **more) -> None:
        missed.append({"field": field, "name": rules.as_sent(sent), "nearest": list(nearest), **more})

    def words_of(want: Want, text: str) -> str:
        """The person's own words for one thing of a name they sent: the shortest part of it that reads as that thing."""
        parts = [part for part in (text, *_AND.split(text)) if any(
            isinstance(w, Want) and link_name(w) == link_name(want) for w in reader.each(_folded(part) or "", reader.one))]
        return min(parts, key=len, default=text)

    def unread(sent, near: Callable[[], Iterable[str]]) -> None:
        given = sum(bool(m["nearest"]) for m in missed)
        miss("show", sent, near() if given < NEAR_MISSES else ())

    sent_all = _of_the_one(_joined(show if isinstance(show, (list, tuple)) else [show], reader), reader)
    if len(sent_all) > READ_MAX:  # never dropped in silence, and never 1,000 searches for a near name
        miss("show", f"{len(sent_all) - READ_MAX} more names")
    broken = None
    for sent in sent_all[:READ_MAX]:
        reader.failed = None
        timed = sent if isinstance(sent, Timed) else None
        if isinstance(sent, dict):
            question, found = _asked(sent, reader.looked), []
            if reader.failed:
                broken = reader.failed
                miss("show", sent, failed=True)
                continue
            if question == NOTES_ASKED:
                question, found = None, [Want("notes", None, None, None, False)]
            elif question is None:
                unread(sent, lambda: FALLBACK)
                continue
        else:
            sent = timed.words if timed else sent
            text = _folded(sent)
            question, found = None, []
            if text:
                found = reader.timed(timed) if timed else reader.each(text, reader.one)
            if reader.failed:
                broken = reader.failed
                miss("show", sent, failed=True)
                continue
            if not found:
                unread(sent, partial(reader.nearest, text or ""))
                why = reader.why(text[:rules.NAME_MAX], timed) if text else None
                if why:
                    missed[-1]["why"] = why
                continue
        for want in (w for w in found if isinstance(w, Want)):
            told.setdefault(want.name, set()).add(want.told)
        found = [replace(w, told=None) if isinstance(w, Want) else w for w in found]
        room = NAMES_MAX - len(wants) - len(questions)
        new = [w for w in dict.fromkeys(found) if isinstance(w, Want) and w not in wants]
        less += [w for w in found if isinstance(w, str) and w not in less]
        if question is not None and question not in questions:
            questions += [question][:room]
            new = [None]
        else:
            wants += new[:room]
        if len(new) > room:
            miss("show", sent)
        second = timed and timed.against or against
        said = timed.text if timed and timed.against else sent
        left = [words_of(w, said) if w else said for w in new[:room] if second and not (w and (w.out or w.by == side_of(second)))]
        unset += [{"field": "show", "name": set_against(name, second), "nearest": [], "why": ALONE}
                  for name in dict.fromkeys(map(rules.as_sent, left))]
    if not any(not w.out for w in wants) and wants and not questions:  # left out of nothing
        for want in wants:
            unread("no " + (want.which or want.name).replace("-", " "), lambda: (ONE_DAY,))
        wants = []
    if broken and not (wants or questions or less):
        raise broken

    kept_over = None
    if over is not None:
        kept_over, read = _over(over, today)
        if not read or on is not None:
            miss("over", over, PERIODS)
    if on is not None and not (on[0] <= on[1] and all(_held_day(day, today) for day in on)):
        miss("on", " to ".join(day.isoformat() for day in on))
        on = None
    scales = told.get("climbs", set())  # climbs asked for on two scales, or on one and on all, are of every one
    return _settled(Ask(tuple(wants), tuple(questions), on, kept_over, tuple(less), CLOSED in told.get("goals", ()),
                        next(iter(scales)) if len(scales) == 1 else None, False, tuple(unset)), today), missed


def plain(text: str, find: Find, today: date) -> list:
    """What a text names as it stands, with nothing taken off it: one thing by its own name, or an answer of its own about one,
    whose words may hold what is a time elsewhere ("food weekend against the week"). Else nothing."""
    folded, reader = _folded(text), _Reader(find, today)
    return reader.whole(folded) or reader.asked_of(folded) if folded else []


def _folded(sent) -> str | None:
    """A name as sent, its case and spaces folded, or None for one that is no name: not text, or far too long. One with a
    time is its words."""
    sent = sent.words if isinstance(sent, Timed) else sent
    if not isinstance(sent, str) or len(sent) > TEXT_MAX or not sent.isprintable():
        return None
    return " ".join(sent.casefold().split()).strip(" ?!.")


def _joined(show: Iterable, reader: _Reader) -> list:
    """show with each name that begins with "by" put after the one before it: the rest of it, or, after one that has a "by"
    of its own already, the same measure by another. One with nothing before it stays, and is refused."""
    out: list = []
    for sent in show:
        text = _folded(sent)
        before = _folded(out[-1]) if out else None
        if text and before and text.startswith("by "):
            measure = before if " by " not in before or reader.plain(before) else next(
                (before[:at.start()] for at in re.finditer(r" by ", before)
                 if reader.each(before[:at.start()], reader.plain)), before)
            if measure == before:
                out[-1] = f"{measure} {text}"
            else:
                out.append(f"{measure} {text}")
        else:
            out.append(sent)
    return out


def _of_the_one(show: list, reader: _Reader) -> list:
    """show with each question that needs a thing (ANSWERS) and was sent by itself put to the one thing the rest of it names:
    squat, and next weight, as squat and squat next weight. One that would be asked of a thing of its own (Answer.of), as
    plateau is of every lift, names nothing either. With two things named, or none, it stays as it was sent, and so does a
    word that another function has (ELSEWHERE)."""
    if not 1 < len(show) <= READ_MAX:
        return show
    texts = [_folded(sent.text if isinstance(sent, Timed) else sent) or "" for sent in show]
    read = [reader.timed(sent) if isinstance(sent, Timed) else reader.each(text, reader.one) if text else []
            for sent, text in zip(show, texts)]

    def is_named(text: str) -> bool:
        return bool(reader.plain(text)) or not any(
            row.of and not found.groupdict().get("of") for row, found in _asked_for(text))
    alone = [bool(text and wants) and not is_named(text) for text, wants in zip(texts, read)]

    def bare(wants: list) -> tuple[str, ...]:  # the things alone, and none of what is left out
        return tuple(dict.fromkeys(link_name(replace(w, by=None, day=None)) for w in wants if isinstance(w, Want) and not w.out))
    named: dict[tuple[str, ...], str] = {}  # each thing, by what it is read as, with a text that names it
    for text, wants in ((text, wants) for text, wants, by_itself in zip(texts, read, alone) if not by_itself):
        if things := bare(reader.plain(text)):  # one word, of one lift or of several
            named.setdefault(things, text if ":" not in text and "~" not in text else things[0])
        else:
            named.update({(thing,): thing for thing in bare(wants)})
    if len(named) != 1:
        return show
    [(things, thing)] = named.items()

    def put(sent, text: str):
        if not text or tuple(map(_key, text.split())) in _elsewhere_alone():
            return sent
        for said in (f"{thing} {text}", f"{text} for {thing}", f"{text} {thing}"):
            found = reader.asked_of(said)
            if found and {*bare(found)} <= {*things}:
                return replace(sent, words=said, text=said) if isinstance(sent, Timed) else said
        return sent
    return [put(sent, text) if by_itself or not wants else sent for sent, text, wants, by_itself in zip(show, texts, read, alone)]


NOTES_ASKED = {"area": "context"}


def _asked(sent: dict, find: Find) -> dict | None:
    """A question as sent, in the form a link gives back when it can say it, each of the person's own exercises by its id;
    else as it was sent, for get_data to judge. NOTES_ASKED for one about private notes, whatever else it holds: they have
    one door. None: it names no area."""
    area = sent.get("area")
    if not isinstance(area, str) or not area.strip():
        return None
    if _key(area) == _key(NOTES_ASKED["area"]):
        return NOTES_ASKED
    filters = sent.get("filters")
    if isinstance(filters, dict):
        filters = {name: _by_id(value, find) if name in EXERCISE_FILTERS else value for name, value in filters.items()}
    try:
        return _question(_question_text({**sent, "filters": filters}))
    except NoLink:
        return sent


def _by_id(value, find: Find):
    """A filter's exercises, each of the person's own as own:<id>."""
    if isinstance(value, list):
        return [_by_id(v, find) for v in value]
    found = list(find(value)) if isinstance(value, str) and value.strip() else []
    own = found[0].partition(":")[2] if len(found) == 1 else ""
    return own if _OWN.fullmatch(own) else value


# ================================================================ the joining

FAILED = "This could not be read."
NOTHING = "Nothing logged about this yet. Tell your AI and it shows here."
NOT_SHOWN = "Something else was asked for that Spotter does not show."
STATES = ("ready", "empty", "failed")


# Why a mark of a line has no figure, in the words a picture says it in.
NOT_KNOWN = "Not known"  # of what is done on some days: whether any of it was, since nobody spoke for these days
NO_FIGURE = "No figure"  # nothing logged that gives one: the line stops, and starts again at the next figure


@dataclass(frozen=True)
class Read:
    """What one source gave for one thing.

    piece and which are its link name in two (piece_of splits one, read_name joins it): which is None, "bench-press",
    "own:41", "2026-12-22", "bench-press:2026-12-22", or for a comparison "bench-press~sleep" or "~weekday". A ready page's
    own sentences are a Read of LEADS, first; a question's is QUESTION with which "1", "2" and so on, in the ask's order. A
    comparison comes as its own Read, with groups, then a Read of each half with a line.

    says: its sentences, each printed once. For an empty or a failed one left out, compose gives the piece's own. Of an answer
        of its own (ANSWERS) they are the answer alone: at most 3 short sentences, about 200 characters without the title.
    rest: what stands beside an answer: each time by itself, what is left out and why, what else was going on, how it was
        counted. A page has it folded under the picture. An answer in words has it after says.
    aside: what an assistant alone is given of it, such as what changes a goal. No page has it, and it is the first to go,
        after the points of a line, when an answer is too long.
    series: lines, each (label, marks), one line a label: "" for the thing's own, else what the line is, such as a grade or
        plan. A mark is (its first day, number, the number in words), or (its first day, None, NOT_KNOWN or NO_FIGURE), oldest
        first. A day that is not there is no gap. With figures on under 2 days in all, no line is drawn.
    figure: which of its figures its lines and groups are of, for a thing with several, as a lift has (chance.small). None: the
        thing's own.
    groups: bars or muscles, one item each; one with points, (day, number, words) of each of its days, is a row of dots. entries: a day's entries, a lift's last sessions, a question's rows.
    state: ready, empty (never logged) or failed.
    said: the thing's name as the person reads it, never blank. A lift or an activity: its name (Bench Press; a category's
        is Running). An exercise of the person's own: the name they gave it. A goal: the name of what it is about, as that
        thing's own said, never the target. A tape or any other piece: its word (Waist, Food). An area: its name (Thighs). A
        thing on a day: as without the day. A comparison: both, "Bench Press by sleep". A ready page: its word. A
        question: what it asks in a few words (Food by meal).
    of: the link name of the thing it is about when that is another: a goal's lift, activity, tape or weight, always; on
        the page of an area or the body, a tape's, a lift's or a sets line's area. None: itself.
    muscles: its groups are muscles, drawn on the body, though its name does not say so: a question's can be.
    small: the least change of its figures that matters. None: chance.small's for the thing and its figure. 0: it has none."""
    piece: Piece
    which: str | None
    says: tuple[str, ...]
    series: tuple | None
    groups: tuple | None
    entries: tuple | None
    state: str
    said: str
    of: str | None = None
    muscles: bool = False
    small: float | None = None
    figure: str | None = None
    rest: tuple[str, ...] = ()
    aside: tuple[str, ...] = ()


@dataclass(frozen=True)
class Drawing:
    """One thing on the page, in the page's order. id: stable, from the thing's name. heading: the thing's own name, or None
    when the title or the drawing says it. picture: strips, figure, bars, entries, or None for sentences alone. Print says,
    then for each Read of data its says and its part of the picture, then each one's rest, then any entries it holds beside a
    line. compose has put each sentence in one place, so everything found is printed and nothing is printed twice. In strips, Reads with one
    strip_of share a strip, and every other has its own."""
    id: str
    heading: str | None
    says: tuple[str, ...]
    picture: str | None
    data: tuple[Read, ...]
    state: str


def piece_of(name: str) -> tuple[Piece, str | None]:
    """A link's name for a thing as a Read's piece and which."""
    want = _want(name)
    if want is None or want.out:
        raise ValueError(f"{name!r} is no name of a link's.")
    rest = name[len(want.name):]
    return piece(want.name), rest.removeprefix(":") or None


def read_name(read: Read) -> str:
    """The link's name for what a Read is of."""
    if read.which is None:
        return read.piece.name
    return read.piece.name + ("" if read.which.startswith("~") else ":") + read.which


def strip_of(read: Read) -> str:
    """The strip a Read's line is drawn on: a goal's plan is on the line of what it is about; all else has its own scale."""
    return read.of if read.piece.about == "goal" and read.of else read_name(read)


def _day_of(read: Read) -> date | None:
    return _iso(read.which.rpartition(":")[2]) if read.which else None


def _runs(read: Read) -> bool:
    """Whether a Read has a line to draw: figures on at least 2 days. One reading is a sentence."""
    return bool(read.series) and _day_of(read) is None and not read.groups and (
        len({mark[0] for _, marks in read.series for mark in marks if mark[1] is not None}) > 1)


def _picture(read: Read) -> str | None:
    if read.groups:  # the body shades how many sets a muscle has: what is set out by anything else has its rows
        by = (read.which or "").rpartition("~")[2] if "~" in (read.which or "") else None
        return "figure" if read.muscles or by == "muscle" or by is None and read.piece.along == "body" else "bars"
    return "strips" if _runs(read) else "entries" if read.entries else None


def _html_id(name: str) -> str:
    return re.sub(r"[.:~]", "-", name.replace("~", "-by-"))


def _date_words(first: date, last: date) -> str:
    """A day or a range, always with its year: compose is not told today."""
    return formatting.day(first, date.min) if first == last else formatting.days(first, last, date.min)


def _state(reads: list[Read]) -> str:
    held = {r.state for r in reads}
    return "ready" if "ready" in held else "empty" if "empty" in held else "failed"


def _checked_read(read: Read) -> Read:
    if not read.said.strip():
        raise ValueError(f"A Read of {read_name(read)} has no name to show.")
    if read.of is not None and (_want(read.of) is None or read.of.startswith("-")):
        raise ValueError("A Read is about a thing by its link name.")
    if read.state not in STATES:
        raise ValueError(f"A Read's state is one of {', '.join(STATES)}.")
    if read.state != "ready" and not read.says:
        return replace(read, says=(read.piece.empty if read.state == "empty" else FAILED,))
    return read


def _title(ask: Ask, reads: list[Read]) -> str:
    """The first name, with the others after it: "Food, with Back Squat and sleep". Past three others, how many more. Each is
    looked for by its link name, so a Read has the name of what was asked, whatever picture it is drawn as."""
    said = {read_name(r): r for r in reads}
    names: list[str] = []

    def lower(text: str) -> str:
        return text[:1].lower() + text[1:]

    for want in ask.wants:
        if want.out:
            continue
        name, first = link_name(want), not names
        read = said.get(name)
        about = strip_of(read) if read else name
        proper = about.partition("~")[0].startswith(("lift:", "activity:")) and about not in {
            f"activity:{category}" for category in CATEGORIES}
        if want.name == ONE_DAY:
            days = ask.on if want.day is None else (want.day, want.day)
            text, proper = (_date_words(*days), True) if days else (TITLES[ONE_DAY], False)
        elif want.name in READY and want.by is None:
            text = TITLES[want.name]
        else:
            text = read.said if read else _said(want)
        text = text if first or proper else lower(text)
        if text.casefold() not in {n.casefold() for n in names}:
            names.append(text)
    for n, _ in enumerate(ask.questions, 1):
        read = said.get(f"{QUESTION.name}:{n}")
        names.append((read.said if not names else lower(read.said)) if read else "A question" if not names else "a question")
    if not names:
        words = " and ".join(word.replace("-", " ") for word in ask.less)
        return words[:1].upper() + words[1:]
    head, rest = names[0], names[1:]
    if len(rest) > 4:
        rest = [*rest[:3], f"{len(rest) - 3} more"]
    return head + (", with " + ", ".join(rest[:-1]) + (" and " if rest[:-1] else "") + rest[-1] if rest else "")


def _said(want: Want) -> str:
    """A want's own words when no source gave its name."""
    which = want.which or ""
    row = exercises.BY_KEY.get(which.replace("-", "_"))
    if want.name in ("lift", "activity"):
        text = row.name if row else CATEGORIES[which][0].capitalize() if which in CATEGORIES else "An exercise of your own"
    else:
        text = {"goal": "A goal", "area": which.capitalize()}.get(want.name) or want.name.replace("-", " ").capitalize()
    if want.by is None:
        return text
    by, lag = after(want.by)
    row = answer(want.name, by)
    if row:
        return row.words.format(text)
    if limit(by):
        by = limit(by)[0]
    if by in WEEKDAYS:
        return f"{text} by {by.capitalize()}"
    side = _want(by) if ":" in by else None
    return f"{text} {lag.words} {_said(side) if side else by.replace('-', ' ')}"


def compose(ask: Ask, reads: list[Read]) -> tuple[str, str, list[Drawing]]:
    """(title, lead, the drawings) for what the sources gave, in the order they are handed in: the first name's first, and
    for a ready page its LEADS Read, then its pieces in the page's order. The lead is the first Read's sentences.

    The same thing: Reads about one thing (of, else itself) are one drawing, under its name. All of one day's are one.
    The same time: when more than one thing has a line, every line is on one time line, a strip each, where the first of
    them stands. With one, the line is that thing's own drawing.
    Nothing shared: it follows in the order it was handed in.

    A Read handed in twice is drawn once. One the ask leaves out is not drawn, unless it is asked for by name too. What
    Spotter does not keep, and that something could not be read, is said first."""
    reads = [_checked_read(r) for r in reads]
    outs = {link_name(w)[1:] for w in ask.wants if w.out}
    asked = {link_name(w) for w in ask.wants if not w.out}
    held: dict[str, Read] = {}
    for read in reads:
        name = read_name(read)
        of_day = name.rpartition(":")[0] if _day_of(read) else name
        if name in asked or not {name, of_day, read.piece.name} & outs:
            held.setdefault(name, read)
    title = _title(ask, list(held.values()))
    notes = (*(NOT_KEPT[word] for word in ask.less), *((NOT_SHOWN,) if ask.dropped else ()))
    if not held:
        return title, " ".join(notes) or NOTHING, []
    first = next(iter(held))
    lead = " ".join(held[first].says)
    held[first] = replace(held[first], says=())

    def thing(name: str) -> str:
        read = held[name]
        return f"{ONE_DAY}:{_day_of(read)}" if _day_of(read) else read.of or name

    subject = thing(first) if held[first].piece.name not in READY and not _day_of(held[first]) else None
    days = {thing(n) for n in held if _day_of(held[n])}
    if len(days) == 1 and any(w.name == ONE_DAY and not w.out for w in ask.wants[:1]):
        subject = next(iter(days))  # the title is the day
    running = {thing(n) for n in held if _runs(held[n])}
    order = {name: at for at, name in enumerate(held)}
    # Each drawing's Reads: a thing's, one drawing for each kind of picture it has, its bare sentences with the first.
    drawings: dict[tuple[str, str | None], list[str]] = {}
    for name, read in held.items():
        picture = _picture(read)
        if _day_of(read):
            key = (thing(name), "entries")
        elif picture == "strips":
            key = ("", "strips") if len(running) > 1 else (thing(name), "strips")
        else:
            key = (thing(name), picture)
        drawings.setdefault(key, []).append(name)
    for about, picture in [key for key in drawings if key[1] is None]:
        beside = next((key for key in drawings if key[0] == about and key[1]), None)
        if beside:
            drawings[beside] = sorted([*drawings[beside], *drawings.pop((about, None))], key=order.get)

    out: list[tuple[int, Drawing]] = []
    ids: set[str] = set()
    for (about, picture), names in drawings.items():
        if about == "":  # the time line: each thing's lines together, each strip's Reads together
            firsts = {n: min(order[m] for m in names if thing(m) == thing(n)) for n in names}
            strips = {n: min(order[m] for m in names if strip_of(held[m]) == strip_of(held[n])) for n in names}
            names = sorted(names, key=lambda n: (firsts[n], strips[n], order[n]))
            out.append((min(map(order.get, names)), Drawing("time-line", None, (), picture, tuple(held[n] for n in names),
                                                            "ready")))
            continue
        some = [held[n] for n in names]
        says = tuple(s for r in some if _picture(r) is None for s in r.says)
        data = tuple(replace(r, says=()) if _picture(r) is None else r for r in some)
        if picture == "entries" and not any(r.entries for r in some):
            picture = None
        ident = _html_id(about if not about.startswith(f"{ONE_DAY}:") or len(days) > 1 else ONE_DAY)
        ident = ident if ident not in ids else f"{ident}-{picture}"
        heading = None
        if about != subject:
            if about in days:
                heading = _date_words(*(_day_of(some[0]),) * 2)
            elif (_want(about) and piece(_want(about).name).about != "person") and "~" not in about:
                heading = (held.get(about) or some[0]).said
        if says or picture or any(r.says or r.rest for r in data) or _state(some) != "ready":
            ids.add(ident)
            out.append((order[names[0]], Drawing(ident, heading, says, picture, data, _state(some))))
    laid = [drawing for _, drawing in sorted(out, key=lambda row: row[0])]
    return title, lead, ([Drawing("not-kept", None, notes, None, (), "ready")] if notes else []) + laid

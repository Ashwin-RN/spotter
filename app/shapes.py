"""What Spotter keeps of a day that is no lift, food, cardio, weigh-in or measurement: the one list of its kinds
(KINDS). And what a person may say of a set, a workout, a cardio entry or a climb beside its numbers (DETAILS).

A kind is a Kind row of KINDS, and its shape says how it is kept and read:
  day      one answer a person, day and kind, such as rest or missed. Another is refused, and an edit corrects the first.
  event    something with a first day and perhaps a last, such as an illness. Several can stand on a day.
  number   a score, or a test with its unit, such as a stretch reached in cm. Several can stand on a day.
Every reader takes the kinds, their words and their sentences from here: log, edit_entry, guide, get_data, get_figures,
the export, the clean-ups and the pages. So one more kind of a shape that has a kind already is one more row here and
nothing else. What log takes of a shape is in log_shape.SHAPE_DETAILS. Events and numbers are services/happened.py's.

A detail is a Detail row of DETAILS, and so is a kind of label, whose value is the person's own words. app/details.py
checks, keeps, carries and says them by their rows alone. So one more detail, or one more kind of label, is one more row
there and nothing else: no migration, and no list of their names anywhere beside the table.

Pure: no database, no account, and nothing of the app's."""
import re
from dataclasses import dataclass

DAY, EVENT, NUMBER = "day", "event", "number"
SHAPES = (DAY, EVENT, NUMBER)
# One time a thing was taken (app/thing_store.py). It has calls and an area of its own (app/services/taken.py), so it is not in SHAPES.
TALLY = "tally"


@dataclass(frozen=True)
class State:
    """One answer a kind of shape day takes. shown: how an answer, a page and the export's reader say it. when: what the
    person said that means it, for guide. others: other words for it, read as it under this kind alone.

    logged: True when the state says that there is something in the record of the kind's subject, False when it says that
    there is nothing, None when it says neither. clash: the sentence for a day whose record says otherwise. The entry
    is kept as said."""
    word: str
    shown: str
    when: str
    others: tuple[str, ...] = ()
    logged: bool | None = None
    clash: str = ""


@dataclass(frozen=True)
class Kind:
    """name: what the call sends in about. label: its word at the head of a line. meaning: what it is, in one clause.
    finds: the words a person uses that mean it. record: the part of the record its states speak of, food or training
    (day_facts.RECORDS), or None. one_day: an event that is over the day it began. top: what a score is out of, from 0.
    None: a number that is no score has a name and a unit of the person's own (services/happened.py). noun: what an event is
    called in a sentence, where the person gave it no word: around the illness."""
    name: str
    shape: str
    label: str
    meaning: str
    finds: tuple[str, ...] = ()
    states: tuple[State, ...] = ()
    record: str | None = None
    one_day: bool = False
    top: int | None = None
    noun: str = ""


KINDS = (
    Kind("food", DAY, "Food", "how much of the day's food is logged",
         finds=("whole days", "whole food days", "full food days", "part days", "complete days"), record="food", states=(
             State("all", "all food logged", "that is everything I ate today", ("everything", "whole", "full", "complete",
                                                                                 "whole day", "full day"),
                   logged=True, clash="No food is logged that day, so its calories are not known."),
             State("part", "only part of the food logged", "I did not log all of it", (
                 "some", "partial", "partly", "incomplete", "half")),
             State("nothing", "nothing eaten", "I ate nothing, or I fasted", ("none", "fast", "fasted", "fasting"),
                   logged=False, clash="Food is logged that day, so it is not counted as a day of nothing eaten."))),
    Kind("training", DAY, "Training", "rest, a missed workout, or one done with no details",
         finds=("rest day", "rest days", "missed workout", "missed workouts", "missed days", "training days"),
         record="training", states=(
             State("rest", "rest day", "today is a rest day", ("rest day", "off", "day off", "rested"),
                   logged=False, clash="Training is logged that day, so it counts as a training day, not as rest."),
             State("missed", "missed workout", "I skipped the gym, or could not make it", (
                 "miss", "skipped", "skip", "missed workout", "skipped workout"),
                   logged=False, clash="Training is logged that day, so it counts as a training day, not as missed."),
             State("trained", "trained, no details", "I trained, with nothing said of what", (
                 "train", "worked out", "workout")))),
    Kind("ill", EVENT, "Ill", "an illness", finds=("illness", "sickness", "sick days"), noun="illness"),
    Kind("away", EVENT, "Away", "a trip", finds=("trip", "travel", "vacation", "holiday"), noun="trip"),
    Kind("race", EVENT, "Race", "a race, meet, match or show day", finds=("meet", "competition", "show day"),
         one_day=True, noun="race"),
    Kind("block", EVENT, "Block", "a cut, build, peak or deload", finds=("training block",), noun="training block"),
    Kind("routine", EVENT, "Routine", "a change in their days, such as night shifts", finds=("change of routine",), noun="change of routine"),
    Kind("energy", NUMBER, "Energy", "0 to 10", finds=("energy level",), top=10),
    Kind("mood", NUMBER, "Mood", "0 to 10", top=10),
    Kind("hunger", NUMBER, "Hunger", "0 to 10", finds=("appetite",), top=10),
    Kind("sleep-quality", NUMBER, "Sleep quality", "0 to 10", finds=("quality of sleep",), top=10),
    Kind("test", NUMBER, "Test", "what they measure the same way each time, such as grip"),
)
MOMENTS = ("before", "during", "after")  # when in a day a number was taken, beside the training


def key(text) -> str:
    """A word as it is looked up: no case, one space for _, - and brackets. Never the spelling."""
    return " ".join(re.sub(r"[_\-()\[\]{}]", " ", str(text)).casefold().split())


def of(shape: str) -> tuple[Kind, ...]:
    return tuple(kind for kind in KINDS if kind.shape == shape)


def in_use() -> tuple[str, ...]:
    """The shapes that have a kind: what log takes as kind, in SHAPES' order."""
    return tuple(shape for shape in SHAPES if of(shape))


def named(word, shape: str = DAY) -> Kind | None:
    """The kind of a shape a word names, or None."""
    return next((kind for kind in of(shape) if isinstance(word, str) and key(word) == key(kind.name)), None)


def state(kind: "Kind | Detail", word) -> State | None:
    """The state a word says of this kind, or of this detail, by its own word or another for it, or None."""
    said = key(word) if isinstance(word, str) else None
    return next((one for one in kind.states if said in {key(w) for w in (one.word, *one.others)}), None)


def about(word) -> Kind | None:
    """The one kind of day a state's word can only be said of, or None when it could be of several or of none."""
    found = [kind for kind in of(DAY) if state(kind, word) is not None]
    return found[0] if len(found) == 1 else None


def abouts() -> dict[str, str]:
    """{a word: the kind of day it names}, for a reader of a call."""
    return {key(kind.name): kind.name for kind in of(DAY)}


def states() -> dict[str, str]:
    """{a word: the state it says}, for a reader that does not know the kind yet: a word that says two different things
    of two kinds is left out, and is read once the kind is known (state)."""
    held: dict[str, set] = {}
    for kind in of(DAY):
        for one in kind.states:
            for said in (one.word, *one.others):
                held.setdefault(key(said), set()).add(one.word)
    return {said: next(iter(words)) for said, words in held.items() if len(words) == 1}


def shown(name: str, word: str) -> str:
    """How a kept answer is said. One whose kind or word is no longer in the list is said by its word."""
    kind = named(name)
    found = state(kind, word) if kind else None
    return found.shown if found else word


def names(kind: Kind) -> tuple[str, ...]:
    """Every word one of a kind goes by: its name, how it is said, what one is, and what else people call it."""
    return tuple(dict.fromkeys(filter(None, (kind.name, kind.label, kind.noun, *kind.finds))))


def finds() -> tuple[str, ...]:
    """Every word a person may ask for these days by."""
    return tuple(dict.fromkeys(word for kind in of(DAY) for word in kind.finds))


def takes(kind: Kind) -> str:
    words = [one.word for one in kind.states]
    return " or ".join(filter(None, (", ".join(words[:-1]), words[-1])))


# ---------------------------------------------------------------- details and labels

LEVELS = {"set": "a set", "lift_session": "a workout", "cardio_entry": "a cardio entry", "climb": "a climb",
          "goal": "a goal"}  # what a detail can be of: a set, or the public kind of an entry
AMOUNT, FLAG, CHOICE, LABEL = "amount", "flag", "choice", "label"
WORDS, WORD_MAX = 5, 64  # the words a label holds, and the characters of each


@dataclass(frozen=True)
class Way:
    """Another way an amount is said, under a name of its own. What is kept is zero + by x the number said, so its range
    is the detail's own, turned (details.limits). least: where a scale begins to be a count, when that is further in. fix:
    what to do with a number outside the range, when it is more than to send another."""
    name: str
    by: float
    zero: float = 0
    least: float | None = None
    fix: str = ""


@dataclass(frozen=True)
class Detail:
    """name: what the call sends and what is kept. of: the LEVELS it is of. kept: how its value is kept:
      amount   a number from low to high, low itself left out with above. at_most names a field of the entry it cannot
               pass. In steps of step, or with none rounded to places
      flag     true or false
      choice   the word of one of states. A word of nothing says that there is nothing to keep
      label    the person's own words: at most WORDS of at most WORD_MAX characters. With states, only theirs
    label: its word at the head of a line. meaning: what to send, in one clause. missing: how it is said that nobody gave
    it. finds: the other names a person or an assistant uses for it. ways: the other ways an amount is said.

    says: how it is read back, {} standing for its value. says_no: how false is. An amount is read back in the first of
    shows (a unit's word, how many of the kept unit it holds) that gives a whole number, else in the last. miles: the same
    for a person who reads miles. quantity: how its number is rounded (formatting), one over 0 never to 0."""
    name: str
    of: tuple[str, ...]
    kept: str
    label: str
    meaning: str
    missing: str
    says: str = "{}"
    says_no: str = ""
    finds: tuple[str, ...] = ()
    low: float = 0
    high: float = 0
    above: bool = False
    at_most: str = ""
    step: float | None = None
    places: int = 0
    ways: tuple[Way, ...] = ()
    shows: tuple[tuple[str, float], ...] = (("", 1),)
    miles: tuple[tuple[str, float], ...] = ()
    quantity: str = "count_avg"
    states: tuple[State, ...] = ()
    nothing: tuple[str, ...] = ()


DETAILS = (
    Detail("reps_left", ("set",), AMOUNT, "Reps left", "how many more reps they could have done: 0 is to failure",
           "no reps left said", "{} left", finds=("rir", "reps in reserve", "left in the tank", "reps in the tank"),
           high=10, step=0.5, shows=(("reps", 1),), ways=(
               # The scale is made so: 10 is none left, 9 is 1. Under 7 it gives a span and no count.
               Way("rpe", by=-1, zero=10, least=7, fix="Ask how many reps were left, and send reps_left."),)),
    Detail("warm_up", ("set",), FLAG, "Warm-up", "whether the set was a warm-up", "no warm-up said", "warm-up",
           "not a warm-up", finds=("warmup", "warm up set", "warmup set")),
    Detail("side", ("set",), CHOICE, "Side", "the one side it was done on, when it was not both", "no side said",
           states=(State("left", "left", "10 on the left", ("l", "left side")),
                   State("right", "right", "8 on the right", ("r", "right side"))),
           nothing=("both", "both sides")),
    Detail("rest_s", ("set",), AMOUNT, "Rest", "the rest before the set, in seconds", "no rest said", "{} rest",
           finds=("rest", "rest seconds", "rest before"), high=3600, step=1, shows=(("min", 60), ("s", 1))),
    Detail("effort", ("lift_session", "cardio_entry"), AMOUNT, "Effort", "how hard all of it was, 10 the hardest",
           "no effort said", "effort {} of 10", finds=("how hard", "session rpe"), high=10, step=0.5),
    Detail("minutes", ("lift_session",), AMOUNT, "Length", "how long all of it took, in minutes", "no length said",
           finds=("length", "duration", "duration min"), low=1, high=600, places=1, shows=(("min", 1),)),
    Detail("moving_min", ("cardio_entry",), AMOUNT, "Time moving", "the minutes of it spent moving, stops left out",
           "no time moving said", "{} moving", finds=("moving time", "moving minutes"), high=600, above=True,
           at_most="minutes", places=1, shows=(("min", 1),)),
    Detail("climbed_m", ("cardio_entry",), AMOUNT, "Climbing", "the metres climbed", "no climbing said", "{} climbed",
           finds=("elevation", "elevation gain", "elevation gain m", "ascent"), high=20_000, places=2,
           shows=(("m", 1),), miles=(("ft", 0.3048),), quantity="count", ways=(
               Way("climbed_ft", by=0.3048),)),
    Detail("technique", ("set",), LABEL, "Technique", "how the set was done, such as paused or close grip",
           "no technique said"),
    Detail("setup", ("set",), LABEL, "Setup", "how the equipment was set, such as seat 4 or blue band", "no setup said"),
    # The one fact that makes several rows one set (lifting.whole). A superset is two lifts and two sets: a technique.
    Detail("same_set", ("set",), FLAG, "Drop set", "true: the set before it going on, as a drop",
           "no drop or rest-pause said", "the same set going on", "a set of its own",
           finds=("part of the set before", "continues", "goes on")),
    Detail("gear", ("lift_session", "cardio_entry"), LABEL, "Gear", "what they wore, rode or used, such as blue Pegasus",
           "no gear said"),
    Detail("route", ("cardio_entry",), LABEL, "Route", "where it went, such as river loop", "no route said"),
    Detail("match", ("cardio_entry",), LABEL, "Match", "who or what kind of match it was, such as Sam, doubles or league",
           "no match said"),
    Detail("result", ("cardio_entry",), LABEL, "Result", "how the match ended", "no result said", states=(
        State("won", "won", "we won", ("win", "victory")), State("lost", "lost", "I lost", ("loss", "defeat")),
        State("drew", "drew", "it was a draw", ("draw", "drawn", "tie", "tied")))),
    Detail("climb", ("climb",), LABEL, "Climb", "the name of the climb", "no name said"),
    Detail("style", ("climb",), LABEL, "Style", "what kind of climbing it was, such as slab, overhang or crimps",
           "no style said"),
)


def details_of(level: str) -> tuple[Detail, ...]:
    """The details of one of LEVELS, labels among them, in the order they are said."""
    return tuple(row for row in DETAILS if level in row.of)


def detail_names(level: str) -> dict[str, tuple[Detail, Way | None]]:
    """{a name as key() gives it: (the detail it names, the way it is said, or None for its own)}, for a level: each
    detail's own name, its other names and its ways'."""
    return {key(name): (row, way) for row in details_of(level)
            for name, way in (*((name, None) for name in (row.name, *row.finds)), *((way.name, way) for way in row.ways))}

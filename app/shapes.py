"""What Spotter keeps of a day that is no lift, food, cardio, weigh-in or measurement: the one list of its kinds.

A kind is a Kind row of KINDS, and its shape says how it is kept and read:
  day      one answer a person, day and kind, such as rest or missed. A new one takes the place of the old.
  event    something with a day, perhaps an end and a moment, such as an illness. Several can stand on a day.
  number   a value with its unit, such as a stretch reached in cm. Several can stand on a day.
Every reader takes the kinds, their words and their sentences from here: log, edit_entry, guide, get_data, get_figures,
the export, the clean-ups and the pages. So one more kind of a shape that has a kind already is one more row here and
nothing else. The first kind of event or number builds that shape's own fields in log (log_shape.SHAPE_DETAILS).

Pure: no database, no account, and nothing of the app's."""
import re
from dataclasses import dataclass

DAY, EVENT, NUMBER = "day", "event", "number"
SHAPES = (DAY, EVENT, NUMBER)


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
    (day_facts.RECORDS), or None."""
    name: str
    shape: str
    label: str
    meaning: str
    finds: tuple[str, ...] = ()
    states: tuple[State, ...] = ()
    record: str | None = None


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
)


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


def state(kind: Kind, word) -> State | None:
    """The state a word says of this kind, by its own word or another for it, or None."""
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


def finds() -> tuple[str, ...]:
    """Every word a person may ask for these days by."""
    return tuple(dict.fromkeys(word for kind in of(DAY) for word in kind.finds))


def takes(kind: Kind) -> str:
    words = [one.word for one in kind.states]
    return " or ".join(filter(None, (", ".join(words[:-1]), words[-1])))

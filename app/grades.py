"""Which of two climbing grades is harder, inside one scale. Pure: no database, nothing of app.services.

One rule reads every scale; SCALES holds only what differs. A scale is a ladder of numbered steps:
- a number is one step, and a grade with nothing after it stands in the middle of its step;
- letters cut a step into equal parts, and a letter stands in the middle of its part;
- + and - stand a quarter of the step, or of the letter's part, above and below that middle;
- two grades said as one ("V5-6", "5.10a/b") stand halfway between the two.

So a plain grade that its scale splits further stands in the middle of its parts: 5.10 is over 5.10b and under 5.10c,
5.10- is level with 5.10a/b and 5.10+ with 5.10c/d. It says neither the easiest nor the hardest of them.

Two scales are never set against each other: the published tables that turn one into another do not agree. A step is a
place in an order, not an amount: never average steps or draw their distances.
"""

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from functools import total_ordering


@dataclass(frozen=True)
class Scale:
    names: tuple[str, ...]  # as _plain and _scale_name leave them; one may also stand before a grade, as in "Font 6A"
    first: int
    last: int  # a little past the hardest grade there is, so a new one is read and a slip like V55 is not
    letters: str = ""
    before: str = ""  # a pattern for what stands before the number
    words: Mapping[str, int] = field(default_factory=dict)  # steps that are not written in digits


ROMAN = {word: n for n, word in enumerate("i ii iii iv v vi vii viii ix x xi xii xiii".split(), 1)}

SCALES: dict[str, Scale] = {
    "V": Scale(("v", "hueco", "vermin"), -1, 20, words={"b": -1}),
    "Font": Scale(("font", "fontainebleau", "fb"), 1, 9, letters="abc", before="f?"),
    # "10a" is said for 5.10a. A bare 1 to 9 is not read: 1 to 4 are also classes of walking and scrambling.
    "YDS": Scale(("yds", "yosemite", "yosemitedecimal"), 0, 16, letters="abcd", before=r"(?:5\.|(?=1[0-9]))"),
    "French": Scale(("french", "fr"), 1, 9, letters="abc", before="f?"),
    "UIAA": Scale(("uiaa",), 1, 13, words=ROMAN),
    "Ewbank": Scale(("ewbank", "australian"), 1, 45),
}


@total_ordering
@dataclass(frozen=True)
class Place:
    """Where a grade stands. Places of one scale compare (<, >=, max, sorted) and spellings of one grade are equal. To
    compare places of two scales, or one that was not read, is a TypeError."""
    scale: str | None  # Spotter's name for the scale, None when it was not read
    step: Fraction | None  # None when the scale or the grade was not read
    unread: str | None = None  # "scale" or "grade": which one can not be read
    said: tuple[str, str] | None = None  # what was sent, when it was not read, so two unread grades are not one

    def __lt__(self, other):
        if not isinstance(other, Place) or None in (self.step, other.step) or self.scale != other.scale:
            return NotImplemented
        return self.step < other.step


def _plain(text: str) -> str:
    """Small letters, no spaces, one kind of dash and of figure."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())
    return re.sub(r"[\u2010-\u2015\u2212]", "-", text)


def _scale_name(text: str) -> str:
    """The name without what is said around it: "V-Scale", "French grades" and "Y.D.S." are V, French and YDS."""
    return re.sub(r"[-_.]|scale|grades?|grading|system", "", _plain(text))


def _pattern(scale: Scale) -> re.Pattern:
    named = f"(?:{'|'.join(sorted(scale.names, key=len, reverse=True))})?"
    number = "|".join(["[0-9]{1,2}", *sorted(scale.words, key=len, reverse=True)])
    letter = f"[{scale.letters}]" if scale.letters else "(?!)"  # (?!) matches nothing: this scale has no letters
    return re.compile(
        rf"{named}{scale.before}(?P<number>{number})(?P<letter>{letter})?(?P<sign>[+-])?"
        rf"(?:(?:-(?![+-])|/|to)(?=.)(?:{named}{scale.before})?"
        rf"(?P<number2>{number})?(?P<letter2>{letter})?(?P<sign2>[+-])?)?")


PATTERNS = {name: _pattern(scale) for name, scale in SCALES.items()}
NAMED = {said: name for name, scale in SCALES.items() for said in scale.names}


def _step(scale: Scale, number: str, letter: str | None, sign: str | None) -> Fraction | None:
    at = scale.words[number] if number in scale.words else int(number)
    if not scale.first <= at <= scale.last:
        return None
    part = Fraction(1, 2) + {"+": Fraction(1, 4), "-": Fraction(-1, 4), None: 0}[sign]
    return at + ((scale.letters.index(letter) + part) / len(scale.letters) if letter else part)


def place(scale: str, grade: str) -> Place:
    """The grade's place in its own scale, or which of the two can not be read."""
    name = NAMED.get(_scale_name(scale))
    if name is None:
        return Place(None, None, "scale", (scale, grade))
    found = PATTERNS[name].fullmatch(_plain(grade))
    if found is None:
        return Place(name, None, "grade", (scale, grade))
    number, letter, sign, *second = found.groups()
    steps = [_step(SCALES[name], number, letter, sign)]
    if any(second):  # what the second leaves out is the first's: "6a/b" is 6a and 6b, "6c/+" is 6c and 6c+
        steps.append(_step(SCALES[name], second[0] or number, second[1] or (None if second[0] else letter), second[2]))
    if None in steps:
        return Place(name, None, "grade", (scale, grade))
    return Place(name, Fraction(sum(steps), len(steps)))


def in_order(held: Iterable, at: Callable, name: Callable) -> list:
    """The one order of grades: the hardest first, then those that can not be read, by name. at: where one stands, the higher
    the harder, None for one that can not be read. name: its text."""
    by_name = sorted(held, key=lambda one: (name(one).casefold(), name(one)))
    return sorted((one for one in by_name if at(one) is not None), key=at, reverse=True) + [
        one for one in by_name if at(one) is None]


def reached_from(scale: str, grade: str) -> Place:
    """The least place that is a climb of this grade, for a grade to be reached: at it, or past it, is reached. A number with
    nothing after it, in a scale that has letters, is any of its letters, so 5.10a reaches 5.10 and 6a reaches a French 6: it
    is as low as its first letter is ever said. Every other grade is reached at its own place. A sign is no letter: VI- does
    not reach VI."""
    at = place(scale, grade)
    if at.step is None:
        return at
    held = SCALES[at.scale]
    number, *more = PATTERNS[at.scale].fullmatch(_plain(grade)).groups()
    return at if any(more) or not held.letters else Place(at.scale, _step(held, number, held.letters[0], "-"))


def hardest_first(scale: str, grades: Iterable[str]) -> list[str]:
    """The grades of one scale, each as it was written, in that order."""
    return in_order(grades, lambda grade: place(scale, grade).step, str)

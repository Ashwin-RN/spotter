"""A look in a person's own words, such as "like my paper notebook": their assistant writes it as choices with names, and Spotter checks
each one. Pure. app/look.py has the quick choices, such as 1 colour.

NAMES       all that can be chosen, 1 list. The check reads it, and so does whatever tells an assistant what there is. A name is only ever added.
CRITERIA    what a look is held to, by the name that a fault gives.
checked(look) -> (kept, faults)
            kept: the choices, each a number in its range, a word of its list or a colour. Empty when there is a fault.
            faults: all of them at once, each an error as rules.error makes it, with 3 fields beside: field, the part. sent. allowed.
            A fix that names a value reads "Set <part> to <value>.", and that value passes.

Nothing that a look sends is ever copied: a sheet, a page or a picture is written by Spotter, out of what is kept here."""
import json
import re
from typing import NamedTuple

from app import rules

LONGEST = 16_000  # characters of a whole look
AREAS = ("food", "lifts", "body", "cardio")
STANDARD = {"ground": "#07080b", "panel": "#12151d", "ink": "#f3f5f9", "soft": "#b4b9c6", "mine": "#ffc738", "before": "#3270d5", "track": "#23293a",
            "goal": "#f1e8d2"}  # Spotter's own, a colour a job, for each that a look leaves out
LETTERS = ("standard", "serif", "mono", "sans")
PACE = {"quick": .3, "standard": .7, "slow": 1.2}  # seconds

CRITERIA = {
    "structure": "Only the parts and names in the list, each in its kind. No style sheet and no script.",
    "values": "Each value in its range or its list. A colour is #rrggbb.",
    "limits": "16,000 characters at most.",
}


def _shown(value) -> str:
    return rules.quote(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def _fault(criterion: str, part: str, sent, allowed: str, fix: str) -> dict:
    return rules.error(criterion, f"{part}: {_shown(sent)}. Allowed: {allowed}.", fix, field=part, sent=_shown(sent), allowed=allowed)


# ---------------------------------------------------------------- the kinds of choice. near: the nearest value that is allowed, when 1 can be told

class Number(NamedTuple):
    least: float
    most: float

    @property
    def allowed(self) -> str:
        return f"a number from {self.least} to {self.most}"

    def holds(self, value) -> bool:
        return _is_number(value) and self.least <= value <= self.most

    def near(self, value) -> float | None:
        return min(max(value, self.least), self.most) if _is_number(value) and value == value else None  # what is no number at all is unlike itself

    def kept(self, value) -> float:
        return round(float(value), 3)


class Choice(NamedTuple):
    words: tuple

    @property
    def allowed(self) -> str:
        return f"one of: {', '.join(map(_shown, self.words))}"

    def holds(self, value) -> bool:
        return any(type(value) is type(word) and value == word for word in self.words)  # 1 is not true

    def near(self, value) -> None:
        return None

    def kept(self, value):
        return value


class Colour(NamedTuple):
    names: tuple = ()  # the colours of the look that it may be instead

    @property
    def allowed(self) -> str:
        return "#rrggbb" + (f", or one of: {', '.join(self.names)}" if self.names else "")

    def holds(self, value) -> bool:
        return isinstance(value, str) and (value in self.names or bool(re.fullmatch("#[0-9a-fA-F]{6}", value)))

    def near(self, value) -> str | None:
        """The same colour, when it was written the short way or with no #."""
        digits = re.fullmatch("#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", value) if isinstance(value, str) else None
        return digits and "#" + "".join(x * (6 // len(digits[1])) for x in digits[1])

    def kept(self, value) -> str:
        return value.lower()


class Order(NamedTuple):
    words: tuple

    @property
    def allowed(self) -> str:
        return f"a list with some of: {', '.join(self.words)}, each once"

    def holds(self, value) -> bool:
        return isinstance(value, list) and all(one in self.words and value.count(one) == 1 for one in value)

    def near(self, value) -> None:
        return None

    def kept(self, value) -> list:
        return [*value]


class Group(NamedTuple):
    parts: dict
    must: tuple = ()  # what it is nothing without


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# ---------------------------------------------------------------- what can be chosen

PICKED, YES = Colour((*STANDARD, *AREAS)), Choice((True, False))


def _edge(least: float, most: float) -> Group:
    return Group({"width": Number(least, most), "colour": PICKED}, must=("width", "colour"))


def _words(least: float, most: float, **more) -> Group:
    return Group({"size": Number(least, most), "bold": YES, "italic": YES, "capitals": YES, "spacing": Number(0, .2), "colour": PICKED, **more})


SHADOW = Group({"x": Number(0, 6), "y": Number(0, 6), "colour": PICKED}, must=("x", "y", "colour"))
PATTERN = Group({"kind": Choice(("lines", "dots", "grid")), "gap": Number(3, 48), "colour": PICKED}, must=("kind", "gap", "colour"))
NAMES = Group({
    "colours": Group(dict.fromkeys((*STANDARD, *AREAS), Colour())),
    "letters": Choice(LETTERS),
    "order": Order(AREAS),
    "forms": Group({"food": Choice(("bar", "dial", "number")), "line": Choice(("line", "number"))}),
    "style": Group({
        "card": Group({"corners": Number(0, 32), "border": _edge(0, 4), "shadow": SHADOW, "pattern": PATTERN}),
        "name": _words(16, 30), "answer": _words(32, 96, shadow=SHADOW), "compared": _words(14, 24), "next": _words(16, 30),
        "note": _words(14, 20), "label": _words(14, 20),
        "sets": Group({"corners": Number(0, 30), "border": _edge(0, 2)}),
        "todo": Group({"corners": Number(0, 30), "border": _edge(1, 3)}),
        "bar": Group({"corners": Number(0, 17), "border": _edge(0, 4), "height": Number(14, 34), "outline": Number(1, 3)}),
        "line": Group({"width": Number(2, 7), "dots": YES, "point": Number(10, 26)}),
        "row": Group({"colour": PICKED})}),
    "movement": Group({"answer": Choice(("still", "slide", "pop")), "picture": Choice(("still", "draw", "rise")), "pace": Choice(tuple(PACE))}),
})


# ---------------------------------------------------------------- the check

def _read(kind, value, part: str, faults: list):
    """What a part of a look says, by the list. What the list does not have is a fault."""
    if not isinstance(kind, Group):
        if kind.holds(value):
            return kind.kept(value)
        near = kind.near(value)
        fix = f"Leave {part} out, or send what is allowed." if near is None else f"Set {part} to {near}."
        return faults.append(_fault("values", part, value, kind.allowed, fix))
    if not isinstance(value, dict):
        return faults.append(_fault("structure", part, value, f"an object with some of: {', '.join(kind.parts)}", "Give its choices by their names."))
    if strange := ", ".join(rules.quote(name) for name in value if name not in kind.parts):
        faults.append(_fault("structure", part, strange, f"only: {', '.join(kind.parts)}", "Leave out what is not in the list. A look takes no style sheet and no script."))
    if missing := ", ".join(name for name in kind.must if name not in value):
        faults.append(_fault("structure", part, f"no {missing}", f"all of: {', '.join(kind.must)}", f"Add {missing}, or leave {part} out."))
    return {name: _read(kind.parts[name], one, name if part == "own" else f"{part}.{name}", faults) for name, one in value.items() if name in kind.parts}


def _fits(look) -> bool:
    try:
        return len(json.dumps(look, ensure_ascii=False)) <= LONGEST
    except (TypeError, ValueError, RecursionError):  # nothing that came as JSON, a number too long to write, or boxes in boxes without end
        return False


def checked(look) -> tuple[dict, list[dict]]:
    if not _fits(look):
        return {}, [_fault("limits", "own", "too large", "1 object of 16,000 characters at most", "Leave out what the look does not need.")]
    faults: list[dict] = []
    kept = _read(NAMES, look, "own", faults)
    return ({}, faults) if faults else (kept, [])

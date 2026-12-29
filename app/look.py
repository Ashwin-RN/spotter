"""How a person likes the 2 chat cards and the 4 signed-in pages to look (contract own-look.md). The only list of the choices there
is, and the colours that 1 colour makes. Pure: app/services/looks.py reads and keeps them.

Look       a person's choices, each the word it is kept by or the standard one. STANDARD: nobody's choice, today's look.
           asked(data) -> (values, errors): what a call changes, by field, as it is kept, None for the standard choice.
           sent(): what a card is handed beside its figures, {} for the standard look.
of(rows)   the look of what is kept, {field: answer}. A word that is no longer a choice reads as the standard one.
sheet(c)   the colours of a page, made of c, as a sheet read after signed-in.css.
names(c)   the colours a card is drawn in, by their names in its sheet, all of them made of c.

A look says which figures are drawn and how, and works out none."""
import re
from collections.abc import Mapping
from typing import NamedTuple

from app import rules

COUNTED = {"calories": "food", "protein": "protein", "carbs": "carbs", "fat": "fat"}  # what a meal counts: its figure, by the name a limit has for it
ONE_OF = {"chart": ("dial", "bar"), "size": ("full", "short"), "cards": ("always", "questions", "never")}  # the standard one first
FIELDS = ("colour", "hide", "lead", *ONE_OF)
KEPT_AS = "look_"  # before a field's name, in the table of a person's answers
DRAWS = {"always": ("log", "question"), "questions": ("question",), "never": ()}  # the cards that each choice of cards leaves
GROUND = "#07080b"  # what every graph stands on: --ground in the sheets
SEEN, APART, BEFORE = 6.0, 2.93, 4.39  # how far new stands out from the ground at least, how far before stands under new, and at most over the ground: gold on blue


class Look(NamedTuple):
    colour: str | None = None
    hide: tuple[str, ...] = ()
    lead: str = "calories"
    chart: str = "dial"
    size: str = "full"
    cards: str = "always"

    @property
    def standard(self) -> bool:
        return self == STANDARD

    @property
    def order(self) -> tuple[str, ...]:
        """What is counted, what leads first."""
        return tuple(word for word in dict.fromkeys((self.lead, *COUNTED)) if word not in self.hide)

    @property
    def leads(self) -> str:
        return self.order[0]

    @property
    def unsaid(self) -> frozenset[str]:
        """What is left out, by the names a limit has for it."""
        return frozenset(COUNTED[word] for word in self.hide)

    def draws(self, card: str) -> bool:
        """card: log or question."""
        return card in DRAWS[self.cards]

    def sent(self) -> dict:
        return {**({"names": names(self.colour)} if self.colour else {}), **({"chart": self.chart} if self.chart != STANDARD.chart else {})}

    def asked(self, data: Mapping) -> tuple[dict[str, str | None], list[dict]]:
        """hide adds to what is left out and show brings back, since a new chat does not know what was left out before. The last word
        wins between leaving a figure out and letting it lead."""
        errors: list[dict] = []
        read = {field: TAKES[field](field, value, errors) if field in TAKES else errors.append(_no_choice(field)) for field, value in data.items()}
        if errors:
            return {}, errors
        out = {field: value for field, value in read.items() if field not in ("hide", "show")}
        left_out = {*self.hide, *read.get("hide", ())} - {*read.get("show", ()), read.get("lead")}
        if left_out == {*COUNTED}:
            return {}, [_wrong("hide", "would leave a meal with nothing to count", "Leave at least one of them in, or turn cards off with cards: never.")]
        out |= {"hide": left_out} | ({"lead": STANDARD.lead} if out.get("lead", self.lead) in left_out else {})
        kept, now = {field: _kept(field, value) for field, value in out.items()}, self.rows()
        return {field: value for field, value in kept.items() if value != now[field]}, []

    def rows(self) -> dict[str, str | None]:
        """Its choices as they are kept, None for a standard one."""
        return {field: _kept(field, value) for field, value in zip(self._fields, self)}

    def back(self) -> dict[str, None]:
        """What puts every choice back to the standard one."""
        return {field: None for field, value in self.rows().items() if value is not None}

    def with_(self, values: Mapping[str, str | None]) -> "Look":
        return of(self.rows() | dict(values))


STANDARD = Look()


def of(rows: Mapping[str, str | None]) -> Look:
    held = {}
    for field in FIELDS:
        word = rows.get(field)
        if field == "hide":
            some = [x for x in COUNTED if x in (word or "").split()]
            held[field] = tuple(some) if len(some) < len(COUNTED) else ()
        elif word is not None and _is_one(field, word):
            held[field] = word
    return Look(**held)


# ---------------------------------------------------------------- what a call may say

def _is_one(field: str, word: str) -> bool:
    return bool(re.fullmatch("#[0-9a-f]{6}", word)) if field == "colour" else word in (COUNTED if field == "lead" else ONE_OF[field])


def _kept(field: str, value) -> str | None:
    if field == "hide":
        return " ".join(x for x in COUNTED if x in value) or None
    return None if value == getattr(STANDARD, field) else value


def _wrong(field: str, what: str, fix: str) -> dict:
    return rules.error("invalid_field", f"{field} {what}.", fix) | {"field": field}


def _no_choice(field) -> dict:
    return _wrong(rules.quote(field), "is not part of a look", f"Use: {', '.join(TAKES)}.")


def _colour(field: str, value, errors: list) -> str | None:
    word = str(value).strip().casefold() if isinstance(value, str) else ""
    word = f"#{word}" if re.fullmatch("[0-9a-f]{6}", word) else word
    if word != "standard" and not _is_one(field, word):
        errors.append(_wrong(field, f"'{rules.quote(value)}' is no colour", "Give it as #rrggbb, such as #2ec27e for green, or standard."))
    return None if word == "standard" else word


def _some(field: str, value, errors: list) -> tuple[str, ...]:
    said = [value] if isinstance(value, str) else value if isinstance(value, list) else [None]
    words = [x.strip().casefold() if isinstance(x, str) else None for x in said]
    if wrong := [one for one, word in zip(said, words) if word not in COUNTED] or ([value] if not words else []):
        errors.append(_wrong(field, f"'{rules.quote(wrong[0])}' is not something a meal counts", f"Use some of: {', '.join(COUNTED)}."))
        return ()
    return tuple(words)


def _one(field: str, value, errors: list) -> str:
    choices, word = tuple(COUNTED) if field == "lead" else ONE_OF[field], value.strip().casefold() if isinstance(value, str) else None
    if word not in choices:
        errors.append(_wrong(field, f"'{rules.quote(value)}' is not a choice", f"Use one of: {', '.join(choices)}."))
    return word


TAKES = {"colour": _colour, "hide": _some, "show": _some, "lead": _one, **dict.fromkeys(ONE_OF, _one)}


# ---------------------------------------------------------------- 1 colour makes them all

def _light(colour: str) -> list[float]:
    """Its red, green and blue as light, 0 to 1."""
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in parts]


def _bright(light: list[float]) -> float:
    return .2126 * light[0] + .7152 * light[1] + .0722 * light[2]


def contrast(one: str, other: str) -> float:
    low, high = sorted(_bright(_light(x)) + .05 for x in (one, other))
    return high / low


def _at(colour: str, stands: float) -> str:
    """The same hue, as light as it takes to stand out from the ground that much. It goes as strong as the hue can be before it takes
    any white, so a dark green turns bright and not gray."""
    light, want = _light(colour), stands * (_bright(_light(GROUND)) + .05) - .05
    top = max(light)
    full = [x / top for x in light] if top else [1.0] * 3
    if _bright(full) >= want:
        light = [x * want / _bright(full) for x in full]
    else:
        white = (want - _bright(full)) / (1 - _bright(full))
        light = [x + (1 - x) * white for x in full]
    return "#" + "".join(f"{round(255 * (12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055)):02x}" for x in light)


def lifted(colour: str) -> bool:
    """Whether a colour is too dark to be seen on a card, so that a lighter one is drawn."""
    return contrast(colour, GROUND) < SEEN


AREAS = ("--food", "--lifts", "--cardio", "--body")  # a page's colours, 1 an area while nobody chose any
ROOM, PICKED = 11.0, 1.7  # how far an area stands out from the ground at most, and how far what is picked and a new best stand over it


def sheet(colour: str) -> str:
    """A page has no "just logged": every area takes the colour, and what is picked is the same hue, lighter. A colour with no room
    over it is drawn a little darker."""
    stands = min(max(contrast(colour, GROUND), SEEN), ROOM)
    area = colour if contrast(colour, GROUND) == stands else _at(colour, stands)
    return f":root{{--mine:{_at(colour, stands * PICKED)};{';'.join(f'{name}:{area}' for name in AREAS)}}}\n"


def names(colour: str) -> dict[str, str]:
    """--mine: what was just logged. --field and its 2 darker shades: what came before, and the ground a line stands on."""
    mine = _at(colour, SEEN) if lifted(colour) else colour
    before = min(contrast(mine, GROUND) / APART, BEFORE)
    return {"--mine": mine, "--field": _at(mine, before), "--field-2": _at(mine, 1 + (before - 1) * .45), "--field-3": _at(mine, 1 + (before - 1) * .19)}

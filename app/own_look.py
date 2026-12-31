"""A look in a person's own words, such as "like my paper notebook": their assistant writes it as choices with names, and Spotter checks
each one. Pure. app/look.py has the quick choices, such as 1 colour.

NAMES       all that can be chosen, 1 list. The check reads it, and so does whatever tells an assistant what there is. A name is only ever added.
CRITERIA    what a look is held to, by the name that a fault gives.
checked(look) -> (kept, faults)
            kept: the choices, each a number in its range, a word of its list, a colour, or a picture written anew. Empty when there is a fault.
            faults: all of them at once, each an error as rules.error makes it, with 3 fields beside: field, the part. sent. allowed.
            A fix that names a value reads "Set <part> to <value>.". All fixes of one answer, put in together, pass.

Nothing that a look sends is ever copied: a sheet, a page or a picture is written by Spotter, out of what is kept here."""
import copy
import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import NamedTuple

from app import look as quick
from app import rules

RULES = 1  # the number of these rules. It goes up when a look that passed may no longer pass
LONGEST = 16_000  # characters of a whole look
PICTURES, DRAWINGS = 3, 3  # at most
LONG, SHAPES, DEEP = 4_000, 400, 12  # characters of a picture, its shapes, and how far they stand inside each other
AREAS = ("food", "lifts", "body", "cardio")
STANDARD = {"ground": "#07080b", "panel": "#12151d", "ink": "#f3f5f9", "soft": "#b4b9c6", "mine": "#ffc738", "before": "#3270d5", "track": "#23293a",
            "goal": "#f1e8d2"}  # Spotter's own, a colour a job, for each that a look leaves out
LETTERS = ("standard", "serif", "mono", "sans")
PACE = {"quick": .3, "standard": .7, "slow": 1.2}  # seconds
TEXT, LARGE = 4.5, 3  # how far words stand from what is behind them, and the large answer
NEW, SIGN = 3, 2  # how far mine stands from before, so that new is told from old without colour. And what is drawn from what it is drawn on
UNLIKE = .09  # how far apart 2 colours are to the eye (OKLab), where no words stand on them
ROOM = 6.6  # how far mine stands from ground and panel where before has to fit between: SIGN times NEW, and a little over
MENDS = 60  # more than twice the colours that a look can name: the check never runs on, whatever it is sent
DANGER = ("#ff8b9d", "#8f1027")  # Spotter's own colour of an error, whichever of the 2 is seen

CRITERIA = {
    "structure": "Only the parts and names in the list, each in its kind. No style sheet and no script.",
    "values": "Each value in its range or its list. A colour is #rrggbb.",
    "limits": f"16,000 characters, {PICTURES} pictures of 4,000 characters and {SHAPES} shapes, {DRAWINGS} drawings.",
    "pictures": "Plain still SVG shapes: no words, links, scripts, styles or dashes.",
    "places": "A drawing names a picture of the look, 1 drawing a place, and a band or a margin, not both.",
    "words_seen": f"Words stand {TEXT} apart from all they can stand on, the large answer {LARGE}.",
    "graph_apart": f"mine stands {NEW} from before. track is quieter than all that fills a graph, and looks different. So does the frame of a bar.",
    "signs_seen": f"What is drawn stands {SIGN} from ground and panel, so the stripes of over a limit are seen. An error's colour is seen too.",
    "signs_kept": "When a card is drawn: filled is done, an outline is still to do, stripes are over a limit, dashes are a goal, a torn end is a sum that is not whole.",
    "height": "When a card is drawn: at most half as tall again as Spotter's own card in the same forms. A card of up to 400 px is never too tall.",
    "drawn_whole": "When a card is drawn: each word and graph is there, large enough, and nothing stands on it or cuts it.",
    "corners_clear": "When a card is drawn: round its corners the chat itself is seen, light or dark.",
}
AT_THE_DRAW = ("signs_kept", "height", "drawn_whole", "corners_clear")  # asked of a card at rest: nothing moves while it is measured or judged


def _shown(value) -> str:
    return rules.quote(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def _fault(criterion: str, part: str, sent, allowed: str, fix: str) -> dict:
    return rules.error(criterion, f"{part}: {_shown(sent)}. Allowed: {allowed}.", fix, field=part, sent=_shown(sent), allowed=allowed)


# ---------------------------------------------------------------- the kinds of choice. near: the nearest value that is allowed, when 1 can be told

class Number(NamedTuple):
    least: float
    most: float
    places: int = 3  # decimals that are kept

    @property
    def allowed(self) -> str:
        return f"a number from {self.least} to {self.most}"

    def holds(self, value) -> bool:
        return _is_number(value) and self.least <= value <= self.most

    def near(self, value) -> float | None:
        return min(max(value, self.least), self.most) if _is_number(value) and value == value else None  # what is no number at all is unlike itself

    def kept(self, value) -> float:
        return round(float(value), self.places)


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


class Called(NamedTuple):
    """A picture of the look, by its name."""
    allowed: str = "a name of 1 to 16 small letters and digits, a letter first"

    def holds(self, value) -> bool:
        return isinstance(value, str) and bool(re.fullmatch("[a-z][a-z0-9]{0,15}", value))

    def near(self, value) -> None:
        return None

    def kept(self, value) -> str:
        return value


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# ---------------------------------------------------------------- the kinds that hold others, and read what is in them

class Group(NamedTuple):
    parts: dict
    must: tuple = ()  # what it is nothing without

    def read(self, value, part: str, faults: list) -> dict | None:
        if not isinstance(value, dict):
            return faults.append(_fault("structure", part, value, f"an object with some of: {', '.join(self.parts)}", "Give its choices by their names."))
        if strange := ", ".join(rules.quote(name) for name in value if name not in self.parts):
            faults.append(_fault("structure", part, strange, f"only: {', '.join(self.parts)}",
                                 "Leave out what is not in the list. A look takes no style sheet and no script."))
        if missing := ", ".join(name for name in self.must if name not in value):
            faults.append(_fault("structure", part, f"no {missing}", f"all of: {', '.join(self.must)}", f"Add {missing}, or leave {part} out."))
        return {name: _read(self.parts[name], one, name if part == "own" else f"{part}.{name}", faults) for name, one in value.items() if name in self.parts}


class Pictures(NamedTuple):
    most: int

    def read(self, value, part: str, faults: list) -> dict | None:
        if not isinstance(value, dict):
            return faults.append(_fault("structure", part, value, "an object with each picture by its name", "Give each picture a name."))
        if len(value) > self.most:
            return faults.append(_fault("limits", part, f"{len(value)} pictures", f"{self.most} at most", "Leave some out."))
        return {_read(Called(), name, f"{part}.{rules.quote(name)}", faults): _picture(svg, f"{part}.{rules.quote(name)}", faults) for name, svg in value.items()}


class Drawings(NamedTuple):
    """A list of drawings, each a group by the place it stands in. In a fault each goes by its place."""
    places: dict
    most: int

    def read(self, value, part: str, faults: list) -> list | None:
        if not isinstance(value, list):
            return faults.append(_fault("structure", part, value, "a list of drawings", "Give the drawings as a list."))
        if len(value) > self.most:
            return faults.append(_fault("limits", part, f"{len(value)} drawings", f"{self.most} at most", "Leave some out."))
        out = []
        for one in value:
            place = one.get("place") if isinstance(one, dict) else None
            if Choice(tuple(self.places)).holds(place):
                out.append(self.places[place].read(one, f"{part}.{place}", faults))
            else:
                faults.append(_fault("places", part, place or one, f"place is one of: {', '.join(self.places)}", "Put the drawing in one of them, or leave it out."))
        return out


# ---------------------------------------------------------------- what can be chosen

PICKED, YES = Colour((*STANDARD, *AREAS)), Choice((True, False))
WORDS = {"bold": YES, "italic": YES, "capitals": YES, "spacing": Number(0, .2), "colour": PICKED}  # of every kind of words


def _edge(least: float, most: float) -> Group:
    return Group({"width": Number(least, most), "colour": PICKED}, must=("width", "colour"))


def _words(least: float, most: float, **more) -> Group:
    return Group({"size": Number(least, most), **WORDS, **more})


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
    "art": Pictures(PICTURES),
    # A place that Spotter keeps free for it: words give way to a drawing, and are never drawn over. band: across the top. margin: a line down the side.
    # corner: beside a name. runner: on the day's first bar, where the day stands. beats: seconds a turn.
    "drawings": Drawings({
        "band": Group({"place": Choice(("band",)), "art": Called(), "height": Number(40, 120)}, must=("place", "art", "height")),
        "margin": Group({"place": Choice(("margin",)), "colour": PICKED}, must=("place", "colour")),
        "corner": Group({"place": Choice(("corner",)), "art": Called(), "beats": Number(.5, 5)}, must=("place", "art")),
        "runner": Group({"place": Choice(("runner",)), "art": Called(), "frames": Number(1, 4, 0), "beats": Number(.5, 5)}, must=("place", "art"))}, DRAWINGS),
    "movement": Group({"answer": Choice(("still", "slide", "pop")), "picture": Choice(("still", "draw", "rise")), "pace": Choice(tuple(PACE))}),
})


# ---------------------------------------------------------------- the check

def _read(kind, value, part: str, faults: list):
    """What a part of a look says, by the list. What the list does not have is a fault."""
    if hasattr(kind, "read"):
        return kind.read(value, part, faults)
    if kind.holds(value):
        return kind.kept(value)
    near = kind.near(value)
    fix = f"Leave {part} out, or send what is allowed." if near is None else f"Set {part} to {near}."
    return faults.append(_fault("values", part, value, kind.allowed, fix))


def _fits(look) -> bool:
    try:
        return len(json.dumps(look, ensure_ascii=False)) <= LONGEST
    except (TypeError, ValueError, RecursionError):  # nothing that came as JSON, a number too long to write, or boxes in boxes without end
        return False


# ---------------------------------------------------------------- the pictures

N = r"-?(?:[0-9]{1,4}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})(?![0-9])"
STEP = re.compile(rf"([MmLlHhVvCcSsQqTtAaZz]|{N})|[ ,]+")
SHAPE = ("svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "defs", "linearGradient", "radialGradient", "stop")
SVG = "{http://www.w3.org/2000/svg}"


def _like(pattern: str, holds: Callable[[str], bool] = lambda value: True) -> Callable[[str], str | None]:
    """How an attribute is read: its value, or nothing when it may not say that."""
    whole = re.compile(pattern)
    return lambda value: value if whole.fullmatch(value) and holds(value) else None


def _path(value: str) -> str | None:
    """A path, step by step in 1 pass, so that no picture keeps the check busy. What is written is what was read."""
    out, at = [], 0
    while at < len(value):
        step = STEP.match(value, at)
        if not step:
            return None
        out.append(step[1] or " ")
        at = step.end()
    return "".join(out)


SAYS = {
    **dict.fromkeys(("x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "opacity", "fill-opacity", "stroke-opacity", "stop-opacity", "offset"),
                    _like(f"{N}%?")),
    **dict.fromkeys(("fill", "stroke", "stop-color"), _like(r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}|none|url\(#[a-z][a-z0-9]{0,15}\)")),
    "stroke-width": _like(N, lambda value: 0 <= float(value) <= 20), "stroke-linecap": _like("round|butt|square"), "stroke-linejoin": _like("round|miter|bevel"),
    "fill-rule": _like("evenodd|nonzero"), "shape-rendering": _like("crispEdges"),
} | dict(
    d=_path, points=_like(rf"{N}(?:[ ,]+{N})*"), id=_like("[a-z][a-z0-9]{0,15}"), transform=_like(rf"(?:(?:translate|scale|rotate)\({N}(?:[ ,]+{N}){{0,2}}\) ?)+"),
    viewBox=_like(rf"{N}(?:[ ,]+{N}){{3}}", lambda value: all(1 <= float(side) <= 1000 for side in re.split("[ ,]+", value)[2:])),
    gradientUnits=_like("userSpaceOnUse|objectBoundingBox"), preserveAspectRatio=_like("none|xM(?:in|id|ax)YM(?:in|id|ax)(?: (?:meet|slice))?"),
)  # each attribute a shape may have, and how it is read


class Refused(Exception):
    """What of a picture cannot be: what was sent, what is allowed, and the fix."""


def _shape(node, deep: int = 0) -> str:
    """A shape and all in it, written anew: only what is listed is ever written."""
    tag = node.tag.removeprefix(SVG)
    if tag not in SHAPE or node.tag == tag or (tag == "svg") != (deep == 0):
        raise Refused(f"<{tag}>", f"1 svg, and in it only: {', '.join(SHAPE[1:])}", "Leave it out, or draw it with those shapes.")
    if deep > DEEP:
        raise Refused(f"shapes more than {DEEP} deep in each other", f"{DEEP} deep at most", "Take them out of each other.")
    if words := (node.text or "").strip() or (node.tail or "").strip():
        raise Refused(words, "no words and no numbers", "Take the words out.")
    said = {name: SAYS[name](value) if name in SAYS else None for name, value in node.attrib.items()}
    if wrong := next((name for name, value in said.items() if value is None), None):
        raise Refused(f"{wrong}={node.attrib[wrong]}", f"numbers under 10,000, #rrggbb, a stroke of 20 at most, a viewBox of 1 to 1000, and only: {', '.join(SAYS)}",
                      "Write it so, or leave it out.")
    says = "".join(f' {name}="{value}"' for name, value in (({"xmlns": SVG[1:-1]} if deep == 0 else {}) | said).items())
    inside = "".join([_shape(child, deep + 1) for child in node])
    return f"<{tag}{says}>{inside}</{tag}>" if inside else f"<{tag}{says}/>"


def _picture(svg, part: str, faults: list) -> str | None:
    try:
        if not isinstance(svg, str) or re.search("<[^a-z/]|&", svg):
            raise Refused(svg, "1 plain SVG as text, with no comment, no declaration and no &", "Draw it with shapes alone.")
        if len(svg) > LONG:
            raise Refused(f"{len(svg)} characters", "4,000 characters at most", "Draw it simpler.")
        try:
            root = ET.fromstring(svg)
        except (ET.ParseError, ValueError):  # half a letter is no parse error
            raise Refused(svg, "1 whole <svg> with xmlns http://www.w3.org/2000/svg and a viewBox, each value in quotes", "Close every shape and quote.") from None
        if "viewBox" not in root.attrib or sum(1 for _ in root.iter()) > SHAPES:
            raise Refused(svg, f"an <svg> with a viewBox, {SHAPES} shapes at most", "Give it a viewBox, and draw it simpler.")
        return _shape(root)
    except Refused as no:
        return faults.append(_fault("pictures", part, *no.args))


def _placed(look: dict) -> list[dict]:
    """The faults between the drawings of a look: their places, and the pictures they name."""
    drawings, art, faults = look.get("drawings") or [], look.get("art") or {}, []
    for one in drawings:
        if one.get("art") and one["art"] not in art:
            faults.append(_fault("places", f"drawings.{one['place']}.art", one["art"], f"a picture of the look's art: {', '.join(filter(None, art)) or 'it holds none'}",
                                 "Name one of them, or add the picture to art."))
    places = [one["place"] for one in drawings]
    if len({*places}) < len(places) or {"band", "margin"} <= {*places}:
        faults.append(_fault("places", "drawings", ", ".join(places), "1 drawing a place, and a band or a margin, not both", "Leave 1 of them out."))
    return faults


# ---------------------------------------------------------------- what is held between 2 choices

@lru_cache(4096)
def _bright(colour: str) -> float:
    return quick._bright(quick._light(colour)) + .05


def _apart(one: str, other: str) -> float:
    """The same as quick.contrast, and each colour is read once: a shade that passes is looked for among many."""
    one, other = _bright(one), _bright(other)
    return one / other if one > other else other / one


@lru_cache(4096)
def _eye(colour: str) -> tuple:
    """Where a colour stands to the eye (OKLab)."""
    r, g, b = quick._light(colour)
    long, middle, short = (x ** (1 / 3) for x in (.4122214708 * r + .5363325363 * g + .0514459929 * b, .2119034982 * r + .6806995451 * g + .1073969566 * b,
                                                  .0883024619 * r + .2817188376 * g + .6299787005 * b))
    return (.2104542553 * long + .793617785 * middle - .0040720468 * short, 1.9779984951 * long - 2.428592205 * middle + .4505937099 * short,
            .0259040371 * long + .7827717662 * middle - .808675766 * short)


def _mixed(one: str, other: str, share: float) -> str:
    return "#" + bytes(round(x + (y - x) * share) for x, y in zip(bytes.fromhex(one[1:]), bytes.fromhex(other[1:]))).hex()


def _nearest(one: str, holds: Callable, ends: tuple) -> str:
    """The first shade that holds, on the way from a colour to both ends at once."""
    return next((shade for step in range(1, 101) for end in ends if holds(shade := _mixed(one, end, step / 100))), ends[0])


class Need(NamedTuple):
    """1 thing that a colour is held to beside another."""
    criterion: str
    holds: Callable[[str], bool]
    says: Callable[[str], str]  # what is wrong with a colour that does not hold
    allowed: str


def _far(criterion: str, least: float, others: dict) -> list[Need]:
    stands = lambda x, other: math.floor(_apart(x, other) * 100) / 100
    return [Need(criterion, lambda x, other=other: _apart(x, other) >= least,
                 lambda x, name=name, other=other: f"{stands(x, other)} apart from {name} {other}", f"{least} apart or more") for name, other in others.items()]


def _unlike(others: dict) -> list[Need]:
    return [Need("graph_apart", lambda x, other=other: math.dist(_eye(x), _eye(other)) >= UNLIKE, lambda x, name=name, other=other: f"too like {name} {other}",
                 "a colour that looks different") for name, other in others.items()]


def _quieter(others: dict, on: dict) -> list[Need]:
    return [Need("graph_apart", lambda x, other=other: all(_apart(x, behind) < _apart(other, behind) for behind in on.values()),
                 lambda x, name=name, other=other: f"louder than {name} {other}", f"nearer to {' and '.join(on)} than that is") for name, other in others.items()]


def _held(look: dict) -> Iterator[tuple[str, str, list[Need], tuple]]:
    """Each colour that is held to others: its part, the colour, its needs, and the 2 colours a shade that passes lies towards. Each comes after those
    it hangs on: what is behind, then words, then new and before, then the rest."""
    c, style = {**STANDARD, **look.get("colours", {})}, look.get("style", {})
    real = lambda colour: c.get(colour, c["before"]) if colour in PICKED.names else colour
    shades, on = ("#ffffff", "#000000"), {name: c[name] for name in ("ground", "panel")}
    pattern = {"the pattern": real(style["card"]["pattern"]["colour"])} if "pattern" in style.get("card", {}) else {}
    seen = _far("signs_seen", TEXT, {"the colour of an error": max(DANGER, key=lambda shade: _apart(shade, c["ground"]))})
    for name, colour in on.items():
        yield f"colours.{name}", colour, seen, shades
    for colour in pattern.values():
        yield "style.card.pattern.colour", colour, seen, shades

    words, answer = _far("words_seen", TEXT, on | pattern), style.get("answer", {})
    for name in ("ink", "soft", "goal"):
        yield f"colours.{name}", c[name], words, shades
    for part in ("name", "answer", "compared", "next", "note", "label"):
        if "colour" in style.get(part, {}):
            yield f"style.{part}.colour", real(style[part]["colour"]), _far("words_seen", LARGE, on | pattern) if part == "answer" else words, shades
    if (shadow := answer.get("shadow")) and (shadow["x"] or shadow["y"]):
        yield "style.answer.shadow.colour", real(shadow["colour"]), _far("words_seen", LARGE, {"the answer": real(answer.get("colour", "ink"))}), shades

    old = [*_far("signs_seen", SIGN, on), *_far("graph_apart", NEW, {"mine": c["mine"]})]
    room = Need("graph_apart", lambda x: _passes(c["before"], old) or all(_apart(x, behind) >= ROOM for behind in on.values()),
                lambda x: "no room for before between it and the ground", f"{ROOM} apart from ground and panel")
    yield "colours.mine", c["mine"], [*words, room], shades
    yield "colours.before", c["before"], old, (c["ground"], c["mine"])
    areas = {name: c[name] for name in AREAS if name in c}
    for name, colour in areas.items():
        yield f"colours.{name}", colour, _far("signs_seen", SIGN, on), shades
    fills = {"mine": c["mine"], "before": c["before"], **areas}
    yield "colours.track", c["track"], [*_quieter(fills, on), *_unlike(fills)], tuple(on.values())
    if "border" in style.get("todo", {}):
        yield "style.todo.border.colour", real(style["todo"]["border"]["colour"]), _far("signs_seen", LARGE, on), shades
    if (frame := style.get("bar", {}).get("border")) and frame["width"]:
        yield "style.bar.border.colour", real(frame["colour"]), _unlike({**fills, "track": c["track"]}), shades


def _passes(colour: str, needs: list[Need]) -> bool:
    return all(need.holds(colour) for need in needs)


def _group(look: dict, part: str) -> tuple[dict, str]:
    """The group of a look that holds a part, and the part's name in it."""
    *groups, last = part.split(".")
    for group in groups:
        look = look.setdefault(group, {})
    return look, last


def _between(look: dict) -> list[dict]:
    """The faults between 2 choices. Each is put right as it is found, and what comes after it is read against that, so all the fixes together pass."""
    now, found = copy.deepcopy(look), {}
    for _ in range(MENDS):
        wrong = next((one for one in _held(now) if not _passes(one[1], one[2])), None)
        if not wrong:
            break
        part, colour, needs, ends = wrong
        held, name = _group(now, part)
        whose = "" if name in held else "Spotter's own "  # a look that names 1 colour is held to those it leaves out as well
        held[name] = _nearest(colour, lambda shade: _passes(shade, needs), ends)
        need = next(need for need in needs if not need.holds(colour))
        found.setdefault(part, (need.criterion, part, f"{whose}{colour}, {need.says(colour)}", need.allowed))
    return [_fault(*fault, f"Set {part} to {held[name]}.") for part, fault in found.items() for held, name in [_group(now, part)]]


def checked(look) -> tuple[dict, list[dict]]:
    if not _fits(look):
        return {}, [_fault("limits", "own", "too large", "1 object of 16,000 characters at most", "Leave out what the look does not need.")]
    faults: list[dict] = []
    kept = _read(NAMES, look, "own", faults)
    faults += _placed(kept or {})
    faults = faults or _between(kept)
    return ({}, faults) if faults else (kept, [])

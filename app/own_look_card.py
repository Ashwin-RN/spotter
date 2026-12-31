"""What a look in a person's own words (app/own_look.py) comes to on a card. Pure, and nothing a look sends is copied: the rules are Spotter's
own, in own_look_card.css, and a value is a number in its range, a colour as #rrggbb, or a picture as code.

card(look) -> dict      what a card is handed for a look that passed the check, {} for one of no choices.
    layers  [[name, values, rules]], in the order they are laid on: colours, letters, sizes, drawings. The last goes first where a card has
            no room for all of them. values: by name, for app/cards/places.css and for the rules beside them.
    chart   how food is drawn, where the look says so. hides: the rules for a form that is drawn as its number alone.
PARTS       the rules, by the name each has in the sheet.

A part that a look leaves out is in no layer, so places.css has the word there."""
import base64
import re
from pathlib import Path

from app import look as quick
from app import own_look
from app.own_look import PACE, STANDARD

FAMILIES = {"serif": '"Palatino Linotype", Palatino, "Book Antiqua", "Noto Serif", serif', "mono": 'ui-monospace, "Cascadia Mono", Consolas, Menlo, monospace',
            "sans": "system-ui, sans-serif"}  # each is on the device already: a card loads nothing
ON = ("#17130a", "#ffffff")  # the words on a filled set, whichever is read better on it
EDGE = 3.2  # how far the edge of an empty part stands from the ground
CORNERS = 16  # px, a card's own
LASTS = 5  # seconds that a movement that repeats goes on for, and then it stands still
PLACES, SMALL = ("name", "answer", "compared", "next"), ("note", "label")
WORDS = {"bold": {True: "700", False: "400"}, "italic": {True: "italic", False: "normal"}, "capitals": {True: "uppercase", False: "none"}}


def parts_of(sheet: Path) -> dict[str, str]:
    """The rules of a sheet of Spotter's own for looks, by the name in the comment over each. The first comment is about the sheet."""
    said = sheet.read_text(encoding="utf-8").split("\n\n")[1:]
    return {part[1]: part[2].strip() for part in (re.fullmatch(r"/\* ([^.]+?)(?:\. .+?)? \*/\n(.+)", one, re.S) for one in said)}


PARTS = parts_of(Path(__file__).with_name("own_look_card.css"))


def card(look: dict) -> dict:
    colours, style, forms, moves = {**STANDARD, **look.get("colours", {})}, look.get("style", {}), look.get("forms", {}), look.get("movement", {})
    said = lambda part, name: _real(style.get(part, {}).get(name), colours)
    drawings = {one["place"]: one for one in look.get("drawings", [])}
    layers = [_layer("colours", _colours(look, colours) | _edges(said) | _around(said), _edged(said)),
              _layer("letters", {"--letters": FAMILIES.get(look.get("letters"))}, ["letters with tails"] if look.get("letters") in FAMILIES else []),
              _layer("sizes", _sizes(style), _sized(style)),
              _layer("drawings", _drawn(look, drawings, colours, said) | {"--movement-pace": _much(PACE.get(moves.get("pace")), "s")}, _on(drawings, moves))]
    out = {"layers": layers if any(values or rules for _, values, rules in layers) else [], "chart": {"number": "bar"}.get(forms.get("food"), forms.get("food")),
           "hides": "\n".join(PARTS[f"{part} as a number"] for part in ("food", "line") if forms.get(part) == "number")}
    return {name: value for name, value in out.items() if value}


def _layer(name: str, values: dict, parts: list) -> list:
    return [name, {name: value for name, value in values.items() if value is not None}, "\n".join(PARTS[part] for part in parts)]


def _real(value, colours: dict):
    """What a part says, with a colour that goes by its name as the colour. An area that the look names none for is before."""
    if isinstance(value, dict):
        return value | {"colour": _real(value["colour"], colours)}
    return colours.get(value, colours["before"]) if value in own_look.PICKED.names else value


def _much(value: float | None, unit: str = "px") -> str | None:
    return None if value is None else f"{int(value) if value == int(value) else value}{unit}"


# ---------------------------------------------------------------- colours and edges

def _colours(look: dict, colours: dict) -> dict:
    """All of them once 1 is chosen: what is worked out from them hangs on more than 1."""
    if not look.get("colours"):
        return {}
    names = {f"--{name}": colours[name] for name in STANDARD if name != "panel"}
    return names | {"--on-mine": max(ON, key=lambda ink: quick.contrast(ink, colours["mine"])), "--track-edge": _edge_of(colours), "--bubble": colours["panel"]}


def _edge_of(colours: dict) -> str:
    """The first shade from the ground towards the words that is seen on the ground."""
    ground, ink = colours["ground"], colours["ink"]
    return next((shade for step in range(1, 41) if quick.contrast(shade := own_look._mixed(ground, ink, step / 40), ground) >= EDGE), ink)


def _border(edge: dict | None) -> str | None:
    return edge and f"{_much(edge['width'])} solid {edge['colour']}"


def _shadow(shade: dict | None) -> str | None:
    return shade and f"{_much(shade['x'])} {_much(shade['y'])} 0 {shade['colour']}"


def _edges(said) -> dict:
    todo = said("todo", "corners")
    return {"--card-corners": _much(said("card", "corners")), "--card-border": _border(said("card", "border")), "--card-shadow": _shadow(said("card", "shadow")),
            "--set-corners": _much(said("sets", "corners")), "--set-border": _border(said("sets", "border")), "--set-todo-border": _border(said("todo", "border")),
            "--set-todo-corners": _much(said("sets", "corners") if todo is None else todo), "--bar-corners": _much(said("bar", "corners")), "--bar-border": _border(said("bar", "border")),
            "--track-border": _much(said("bar", "outline")), "--row-colour": said("row", "colour"), "--answer-shadow": _shadow(said("answer", "shadow")),
            **{f"--{part}-colour": said(part, "colour") for part in (*PLACES, *SMALL)}}


def _around(said) -> dict:
    """What the parts for a shadow, an edge and a pattern read."""
    shade, frame, pattern = (said("card", "shadow") or {}, said("bar", "border") or {}, said("card", "pattern") or {})
    return {"--shade-right": _much(shade.get("x")), "--shade-under": _much(shade.get("y")), "--bar-edge": _much(frame.get("width")),
            "--pattern-colour": pattern.get("colour"), "--pattern-gap": _much(pattern.get("gap"))}


def _edged(said) -> list[str]:
    has = {"room for a shadow": said("card", "shadow"), "bar with an edge": said("bar", "border"), "sets with an edge": said("sets", "border")}
    pattern = said("card", "pattern")
    return [part for part, is_ in has.items() if is_] + ([f"pattern of {pattern['kind']}"] if pattern else [])


# ---------------------------------------------------------------- sizes

def _sizes(style: dict) -> dict:
    names = {f"--{part}-{name}": WORDS[name][value] for part in (*PLACES, *SMALL) for name, value in style.get(part, {}).items() if name in WORDS}
    names |= {f"--{part}-size": _much(style.get(part, {}).get("size")) for part in (*PLACES, *SMALL)} | {
        f"--{part}-spacing": _much(style.get(part, {}).get("spacing"), "em") for part in (*PLACES, *SMALL)}
    line = style.get("line", {})
    return names | {"--bar-height": _much(style.get("bar", {}).get("height")), "--line-width": _much(line.get("width")), "--point-size": _much(line.get("point"))}


def _sized(style: dict) -> list[str]:
    """The small words have no names in places.css but size and colour, so they take their other choices from a part each."""
    out = [part for part in SMALL if {"size", "spacing", *WORDS} & {*style.get(part, {})}] + (["compared of another size"] if "size" in style.get("compared", {}) else [])
    return out + (["line with no dots"] if style.get("line", {}).get("dots") is False else [])


# ---------------------------------------------------------------- drawings and movement

def _drawn(look: dict, drawings: dict, colours: dict, said) -> dict:
    out: dict = {}
    for place, one in drawings.items():
        if "art" in one:
            out[f"--{place}-art"] = f'url("data:image/svg+xml;base64,{base64.b64encode(look["art"][one["art"]].encode()).decode()}")'
        if "beats" in one:
            out |= {f"--{place}-beats": _much(one["beats"], "s"), f"--{place}-turns": _much(max(1, int(LASTS / one["beats"])), "")}
    if "band" in drawings:
        corners, edge = said("card", "corners"), said("card", "border") or {"width": 0}
        out |= {"--band-height": _much(drawings["band"]["height"]), "--band-corners": _much(max(0, (CORNERS if corners is None else corners) - edge["width"]))}
    if "margin" in drawings:
        out["--margin-colour"] = _real(drawings["margin"]["colour"], colours)
    if "runner" in drawings:
        out["--runner-frames"] = _much(int(drawings["runner"].get("frames", 1)), "")
    return out


def _on(drawings: dict, moves: dict) -> list[str]:
    again = {"corner": "corner that blinks", "runner": "runner that runs"}
    out = (["a drawing"] if drawings else []) + [*drawings]
    out += [part for place, part in again.items() if "beats" in drawings.get(place, {}) and (place == "corner" or drawings[place].get("frames", 1) > 1)]
    return out + [part for part in (f"{what}: {moves.get(what)}" for what in ("answer", "picture")) if part in PARTS]  # an answer that stands still is Spotter's own

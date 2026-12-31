"""What a look in a person's own words (app/own_look.py) comes to on a page of their record. Pure, and nothing a look sends is copied: the
rules are Spotter's own, in own_look_page.css, and a value is a number in its range, a colour as #rrggbb, or a picture by its address.

page(look) -> Page | None    of a look that passed the check. None where it says nothing of a page.
Page        name      the sheet's name in its address (AT, <name>.css). It is made of the sheet, so another look is another address and no
                      page is ever shown in an old one.
            sheet     read after static/site/signed-in.css: values for the names it has, and the parts the look asks for.
            pictures  each as it was written anew by the check, by its name in its address (AT, <name>.svg).
            ground, light   for the head of the page, which a phone reads for the bar over it.
PARTS       the rules, by the name each has in the sheet.

A page is not looked at once it is drawn, as a card is: the check, the sizes here and the tests are all there is. So a page takes less than a
card does: the colours, the letters, the forms, the edges, the words of a name, an answer and a note, the sets, the bars, the lines, a band
and a margin. What a look leaves out is as signed-in.css has it."""
import hashlib
from pathlib import Path
from typing import NamedTuple

from app import look as quick
from app import own_look
from app.own_look import AREAS, DANGER, STANDARD, TEXT, _apart, _mixed
from app.own_look_card import FAMILIES, WORDS, _border, _much, _real, _shadow, parts_of

PARTS = parts_of(Path(__file__).with_name("own_look_page.css"))
AT = "/settings/look/own/"  # where the person alone is given both
ON = ("#000000", "#ffffff")  # the words on a set, small ones too: 1 of the 2 stands 4.5 from any colour
ROOM = 92  # hundredths of its panel that the answer has
WIDE = .64  # em, how wide a letter is at the most, taken over a figure and its unit
ANSWERS, SET, PANEL, BAR = 11, 14, 24, 8  # letters that fit on 1 line, and px: the most a corner of a set, a panel and a bar can take


class Page(NamedTuple):
    name: str
    sheet: str
    pictures: dict[str, str]
    ground: str
    light: bool


def page(look: dict) -> Page | None:
    colours, style, forms = {**STANDARD, **look.get("colours", {})}, look.get("style", {}), look.get("forms", {})
    said = lambda part, name: _real(style.get(part, {}).get(name), colours)
    drawings = {one["place"]: one for one in look.get("drawings", [])}
    pictures = {_name(look["art"][one["art"]]): look["art"][one["art"]] for place, one in drawings.items() if place == "band"}
    values = _colours(look, colours) | _edges(said) | _words(look, style, said) | _drawn(drawings, colours, pictures)
    values = {name: value for name, value in values.items() if value is not None}
    parts = [part for part, asked in _asked(look, style, forms, said, drawings).items() if asked]
    if not values and not parts:
        return None
    sheet = f":root{{{''.join(f'{name}:{value};' for name, value in values.items())}}}\n" + "\n".join(PARTS[part] for part in parts) + "\n"
    return Page(_name(sheet), sheet, pictures, colours["ground"], _light(colours))


def _name(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:20]


def _light(colours: dict) -> bool:
    return quick.contrast(colours["ground"], "#000000") > quick.contrast(colours["ground"], "#ffffff")


def _rem(px: float | None) -> str | None:
    """A size of words follows the size a person set in their browser."""
    return None if px is None else _much(round(px / 16, 4), "rem")


def _asked(look: dict, style: dict, forms: dict, said, drawings: dict) -> dict:
    """Each part of the sheet, in the order it is laid on, and whether the look asks for it."""
    pattern, card, name, answer = said("card", "pattern"), style.get("card", {}), {*style.get("name", {})}, {*style.get("answer", {})}
    return {"colours": look.get("colours"), "letters": look.get("letters") in FAMILIES, "letters with tails": look.get("letters") in FAMILIES,
            "board": {"border", "pattern"} & {*card}, **{f"pattern of {kind}": pattern and pattern["kind"] == kind for kind in ("lines", "dots", "grid")},
            "corners of a panel": "corners" in card, "name": name - {"colour"}, "colour of names": "colour" in name,
            "answer": answer - {"size", "spacing"}, "answer of another width": look.get("letters") in FAMILIES or answer & {"size", "spacing", "bold"},
            "note": {*style.get("note", {})} - {"size"}, "corners of sets": "corners" in style.get("sets", {}), "sets with an edge": "border" in style.get("sets", {}),
            "corners of bars": "corners" in style.get("bar", {}), "width of lines": "width" in style.get("line", {}), "line with no dots": style.get("line", {}).get("dots") is False,
            **{f"{form} as a number": forms.get(form) == "number" for form in ("food", "line")}, "band": "band" in drawings, "margin": "margin" in drawings}


# ---------------------------------------------------------------- the values

def _colours(look: dict, colours: dict) -> dict:
    """All of them once 1 is chosen, as on a card. An area that a look names no colour for is before."""
    if not look.get("colours"):
        return {}
    ground, panel, ink = colours["ground"], colours["panel"], colours["ink"]
    areas = {area: colours.get(area, colours["before"]) for area in AREAS}
    seen = lambda colour, on=(ground, panel): all(_apart(colour, behind) >= TEXT for behind in on)
    lifted = lambda share: next((shade for part in (1, .5, .25) if all(seen(words, [shade := _mixed(panel, ink, share * part)]) for words in (ink, colours["soft"]))), panel)
    return {"color-scheme": "light" if _light(colours) else "dark", "--page": ground, "--panel": panel, "--ink": ink, "--ink-2": colours["soft"],
            "--track": colours["track"], "--mine": colours["mine"], "--goal": colours["goal"], "--danger": max(DANGER, key=lambda shade: _apart(shade, ground)),
            "--line": _mixed(ground, ink, .2), "--rule": _mixed(panel, ink, .14), "--edge": _mixed(ground, ink, .3), "--press": lifted(.08), "--pressed": lifted(.14),
            "--on-lifts": max(ON, key=lambda words: quick.contrast(words, areas["lifts"])),
            **{f"--{area}": colour for area, colour in areas.items()}, **{f"--{area}-name": colour if seen(colour) else ink for area, colour in areas.items()}}


def _edges(said) -> dict:
    most = lambda corners, at_most: None if corners is None else _much(min(corners, at_most))
    pattern = said("card", "pattern") or {}
    return {"--board-border": _border(said("card", "border")), "--board-corners": _much(said("card", "corners")), "--panel-corners": most(said("card", "corners"), PANEL),
            "--pattern-colour": pattern.get("colour"), "--pattern-gap": _much(pattern.get("gap")), "--set-corners": most(said("sets", "corners"), SET),
            "--set-border": _border(said("sets", "border")), "--bar-corners": most(said("bar", "corners"), BAR), "--line-width": _much(said("line", "width")),
            **({"--rule": said("row", "colour")} if said("row", "colour") else {})}


def _words(look: dict, style: dict, said) -> dict:
    out = {"--letters": FAMILIES.get(look.get("letters")), "--answer-shadow": _shadow(said("answer", "shadow")), "--name-size": _rem(said("name", "size")), "--answer-size": _rem(said("answer", "size")),
           "--answer-room": _much(round(ROOM / (ANSWERS * (WIDE + style.get("answer", {}).get("spacing", 0))), 1), "cqi")}
    for part in ("name", "answer", "note"):
        out |= {f"--{part}-{what}": WORDS[what][value] for what, value in style.get(part, {}).items() if what in WORDS}
        out |= {f"--{part}-spacing": _much(said(part, "spacing"), "em"), f"--{part}-colour": said(part, "colour")}
    return out if look.get("letters") in FAMILIES or style.get("answer") else out | {"--answer-room": None}


def _drawn(drawings: dict, colours: dict, pictures: dict) -> dict:
    return {**{"--band-art": f'url("{AT}{name}.svg")' for name in pictures}, "--band-height": _much(drawings.get("band", {}).get("height")),
            "--margin-colour": _real(drawings.get("margin", {}).get("colour"), colours)}

"""What an assistant is told of a look in a person's own words (app/own_look.py), made from the list the check reads, so that the 2 never
differ. Pure.

INPUTS          each part of a look as the input own shows it: its kind, and every name below it. No ranges: a part it does not show is
                still let in, and the check answers it.
page()          guide's page own_look: every name with its range, what each is for, and what a look is held to.
came_to(kept)   what a look came to, in sentences. An assistant sees no card, so it judges the look by them. kept: a look that passed."""
import json
import math

from app import formatting, own_look
from app import look as quick
from app.own_look import CRITERIA, DRAWINGS, NAMES, NEW, PICTURES, STANDARD, WORDS, YES, Choice, Colour, Drawings, Group, Number, Order

ALSO = "*"  # in place of the choices that every kind of words has, which are named once


def _said(number: float) -> str:
    return formatting.amount(number, None)


def _any(words) -> str:
    *some, last = words
    return f"{', '.join(some)} or {last}" if some else last


def _values(kind, ranges: bool) -> str:
    """What a choice takes, as it stands behind its name. ranges: the numbers too, and what is plain from the name."""
    if isinstance(kind, Choice) and kind != YES:
        return f" ({_any(kind.words)})" if len(kind.words) > 1 else ""
    if ranges and isinstance(kind, Number):
        return f" ({_said(kind.least)} to {_said(kind.most)})"
    return " (true or false)" if ranges and kind == YES else ""


def _names(kinds: dict, ranges: bool = False) -> str:
    """The names of a group, each with what it takes and with the names below it."""
    return ", ".join(name + (_inside(kind, ranges) if isinstance(kind, Group) else _values(kind, ranges)) for name, kind in kinds.items())


def _inside(group: Group, ranges: bool) -> str:
    of_words = WORDS.items() <= group.parts.items()
    said = _names({name: kind for name, kind in group.parts.items() if not (of_words and name in WORDS)}, ranges)
    return f" {{{said}{f', {ALSO}' if of_words else ''}}}"


def _places(ranges: bool = False) -> str:
    return ", ".join(place + _inside(Group({name: kind for name, kind in group.parts.items() if name != "place"}), ranges)
                     for place, group in NAMES.parts["drawings"].places.items())


_TYPES = {Group: "object", Drawings: "array", Order: "array", Choice: "string"}
_SAYS = {
    "colours": lambda kind: f"Each #rrggbb: {_names(kind.parts)}.",
    "letters": lambda kind: f"{_any(kind.words)}.",
    "order": lambda kind: f"The parts of Today, the first one first: {', '.join(kind.words)}.",
    "art": lambda kind: f"Up to {kind.most} small still pictures, each a name with its SVG as text.",
    "drawings": lambda kind: f"Up to {kind.most}, each with its place: {_places()}. art names a picture.",
    "style": lambda kind: f"{_names(kind.parts)}. {ALSO} is {_names(WORDS)}.",
}
INPUTS = {name: {"type": _TYPES.get(type(kind), "object"), "description": _SAYS.get(name, lambda kind: f"{_names(kind.parts)}.")(kind)}
          for name, kind in NAMES.parts.items()}

# What each name is for. A name says the rest by itself.
FOR = {
    "ground": "behind a card", "panel": "behind a part of a page", "ink": "words", "soft": "small words", "mine": "what was logged now, and every set that is done",
    "before": "what was there already", "track": "not reached yet", "goal": "the dashed mark of a target or a goal",
    **{area: f"the graphs of {area} on a page. Left out: before" for area in own_look.AREAS},
    "card": "the whole of it", "name": "what a part is of", "answer": "the large figure", "compared": "what it stands beside", "next": "what comes next",
    "note": "a remark", "label": "the words on a graph", "sets": "a set that is done", "todo": "a set still to do, an outline", "bar": "food's bar",
    "line": "a graph over days, point its latest day", "row": "the lines between rows",
    "band": "across the top", "margin": "a line down the side", "corner": "beside a name", "runner": "on the day's bar, where the day stands",
}

EXAMPLE = {"colours": {"ground": "#f4ecd8", "panel": "#efe5cd", "ink": "#1d2a44", "soft": "#4a566d", "mine": "#1f3a8a", "before": "#7f93bd", "track": "#e2d8bd",
                       "goal": "#66490f"}, "letters": "serif", "style": {"answer": {"size": 46}}}  # it passes


def page() -> str:
    parts = NAMES.parts
    each = lambda kinds, says: "\n".join(f"- {name}{says(name, kind)}: {FOR[name]}." for name, kind in kinds.items())
    return f"""A look is 1 object, sent as set_look's own: choices by name, which Spotter checks and draws with. It holds no style sheet, no script, no words and no figures. A choice that is left out is Spotter's own.

What is sent goes over the look they have: a part takes its place, the word standard in its place gives it back to Spotter, and the rest stays. new: true with it leaves the rest out. The first call draws an example. keep: true alone then keeps that example. back: true puts on the look before. get_data, area looks, gives the look they have as it was sent.

colours, each #rrggbb. Spotter's own is in brackets.
{each(parts['colours'].parts, lambda name, _: f" ({STANDARD[name]})" if name in STANDARD else "")}
letters: {_any(parts['letters'].words)}. One kind for the whole look.
order: some of {', '.join(parts['order'].words)}, the first one first on the Today page.
forms: {_names(parts['forms'].parts)}. number draws no graph.

style. Sizes are px. A colour here is #rrggbb or a name from colours.
{each(parts['style'].parts, lambda _, kind: _inside(kind, True))}
{ALSO} is {_names(WORDS, True)}.
A border, a shadow and a pattern need all they hold.

movement: {_names(parts['movement'].parts)}. It runs once, as a card comes up.
art: up to {PICTURES} pictures, each a name with its SVG as text: plain still shapes, with xmlns and a viewBox.
drawings: a list of up to {DRAWINGS}, each {{place}} and what that place takes. art is the name of a picture.
{each({place: Group({name: kind for name, kind in group.parts.items() if name != 'place'}) for place, group in parts['drawings'].places.items()}, lambda _, kind: _inside(kind, True))}
beats is the seconds of a turn. The frames of a runner stand side by side in its picture. corner and runner are on cards alone.

What a look is held to. All faults come at once, each with its part, what is allowed and a way that passes.
{chr(10).join(f'- {name}: {asks}' for name, asks in CRITERIA.items())}

A new ground needs its other colours too, as here: {json.dumps(EXAMPLE)}"""


def came_to(kept: dict) -> list[str]:
    colours, style, forms = {**STANDARD, **kept.get("colours", {})}, kept.get("style", {}), kept.get("forms", {})
    pattern = style.get("card", {}).get("pattern", {}).get("colour")
    behind = [colours["ground"], colours["panel"], *([colours.get(pattern, pattern)] if pattern else [])]
    apart = lambda one, *others: _said(math.floor(min(own_look._apart(one, other) for other in others) * 10) / 10)
    stands = lambda name: f"{name} {apart(colours[name], *behind)}"
    sizes = ", ".join(f"{part} {_said(says['size'])}" for part, says in style.items() if "size" in says)
    dark = quick.contrast(colours["ground"], "#ffffff") > quick.contrast(colours["ground"], "#000000")
    return [f"A {'dark' if dark else 'light'} look. How far each stands from what is behind it: {', '.join(map(stands, ('ink', 'soft', 'mine', 'goal', 'before', 'track')))}.",
            f"What was logged now stands {apart(colours['mine'], colours['before'])} from what was there before. {NEW} is the least, and more is told apart sooner.",
            f"Letters: {kept.get('letters', 'standard')}. Sizes: {sizes or "Spotter's own"}.",
            f"Food is a {forms.get('food', 'bar')}, days are a {forms.get('line', 'line')}. Drawings: {', '.join(one['place'] for one in kept.get('drawings', [])) or 'none'}."]

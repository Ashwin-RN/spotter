"""A look in a person's own words (app/own_look.py): what can be chosen, what is refused and with which fix."""
import copy
import re

import pytest

from app import cards, own_look
from app.own_look import checked

# Every name of the first day, by its part, with the ends of its range or its words. A name is only ever added, and a range only ever grows.
WORDS = {"bold": (True, False), "italic": (True, False), "capitals": (True, False), "spacing": (0, .2), "colour": ("#a1b2c3", "ink", "food")}
FIRST_DAY = {
    **{f"colours.{name}": ("#a1b2c3", "#A1B2C3") for name in ("ground", "panel", "ink", "soft", "mine", "before", "track", "goal", "food", "lifts", "body", "cardio")},
    "letters": ("standard", "serif", "mono", "sans"), "order": ([], ["lifts"], ["cardio", "body", "lifts", "food"]),
    "forms.food": ("bar", "dial", "number"), "forms.line": ("line", "number"),
    "style.card.corners": (0, 32), "style.card.border.width": (0, 4), "style.card.border.colour": ("#a1b2c3", "track"),
    "style.card.shadow.x": (0, 6), "style.card.shadow.y": (0, 6), "style.card.shadow.colour": ("#a1b2c3", "ink"),
    "style.card.pattern.kind": ("lines", "dots", "grid"), "style.card.pattern.gap": (3, 48), "style.card.pattern.colour": ("#a1b2c3", "panel"),
    **{f"style.{part}.{name}": ends for part, size in {"name": (16, 30), "answer": (32, 96), "compared": (14, 24), "next": (16, 30), "note": (14, 20), "label": (14, 20)}.items()
       for name, ends in {"size": size, **WORDS}.items()},
    "style.answer.shadow.x": (0, 6), "style.answer.shadow.y": (0, 6), "style.answer.shadow.colour": ("#a1b2c3", "track"),
    "style.sets.corners": (0, 30), "style.sets.border.width": (0, 2), "style.sets.border.colour": ("#a1b2c3", "mine"),
    "style.todo.corners": (0, 30), "style.todo.border.width": (1, 3), "style.todo.border.colour": ("#a1b2c3", "soft"),
    "style.bar.corners": (0, 17), "style.bar.border.width": (0, 4), "style.bar.border.colour": ("#a1b2c3", "ink"), "style.bar.height": (14, 34), "style.bar.outline": (1, 3),
    "style.line.width": (2, 7), "style.line.dots": (True, False), "style.line.point": (10, 26), "style.row.colour": ("#a1b2c3", "track"),
    "movement.answer": ("still", "slide", "pop"), "movement.picture": ("still", "draw", "rise"), "movement.pace": ("quick", "standard", "slow"),
}
WHOLE = {"border": {"width": 1, "colour": "#888888"}, "shadow": {"x": 1, "y": 1, "colour": "#888888"}, "pattern": {"kind": "dots", "gap": 9, "colour": "#888888"}}


def look_with(part: str, value) -> dict:
    """A look with 1 choice, and what that choice is nothing without."""
    *groups, last = part.split(".")
    look = held = {}
    for group in groups:
        held[group] = copy.deepcopy(WHOLE.get(group, {}))
        held = held[group]
    held[last] = value
    return look


def at(look: dict, part: str):
    for name in part.split("."):
        look = look[name]
    return look


def names(kind=own_look.NAMES, part="") -> dict:
    """Each choice of the list, by its part."""
    if not isinstance(kind, own_look.Group):
        return {part: kind}
    return {k: v for name, one in kind.parts.items() for k, v in names(one, f"{part}.{name}".strip(".")).items()}


def _read(look) -> tuple:
    """1 value against the list alone, whatever it does to the others."""
    faults = []
    return own_look._read(own_look.NAMES, look, "own", faults), faults


NUMBERS = {part: kind for part, kind in names().items() if isinstance(kind, own_look.Number)}


def test_a_look_of_no_choices_is_the_default():
    assert checked({}) == ({}, [])
    sheet = (cards.HERE / "places.css").read_text(encoding="utf-8")
    page = (cards.HERE.parent / "static/site/signed-in.css").read_text(encoding="utf-8")
    drawn = {name: re.search(rf"--{name}: (#[0-9a-f]{{6}});", page if name == "panel" else sheet)[1] for name in own_look.STANDARD}
    assert own_look.STANDARD == drawn


def test_every_name_of_the_first_day_is_still_offered():
    assert not set(FIRST_DAY) - set(names())
    assert set(names()) == set(FIRST_DAY), "A new name: put it here too, with what it takes"


@pytest.mark.parametrize("part", FIRST_DAY)
def test_each_name_takes_its_range_and_nothing_past_it(part):
    for value in FIRST_DAY[part]:
        kept, faults = _read(look_with(part, value))
        assert not faults and at(kept, part) == (value.lower() if isinstance(value, str) else value), value
    wrong = [None, {}, "", "x", "0", "0}.tabs{display:none}", "url(//e)", "#fffffff", "#ffffff\n", "rgb(0 0 0/0)", float("nan"), 10 ** 400, "9,999 kcal", [None], [{}], ["food", "food"]]
    if part in NUMBERS:
        wrong += [FIRST_DAY[part][0] - .01, FIRST_DAY[part][1] + .01, True, float("inf")]
    else:
        wrong += [0, 1, 1.0]
    for value in wrong:
        faults = _read(look_with(part, value))[1]
        assert [(x["error"], x["field"]) for x in faults] == [("values", part)], value
        assert faults[0]["allowed"] in faults[0]["message"] and faults[0]["fix"], value


@pytest.mark.parametrize("sent, criterion, field, said, fix", [
    ({"style": {"answer": {"size": 200}}}, "values", "style.answer.size", "200", "Set style.answer.size to 96."),
    ({"style": {"answer": {"size": 0}}}, "values", "style.answer.size", "0", "Set style.answer.size to 32."),
    ({"colours": {"ink": "#fff"}}, "values", "colours.ink", "#fff", "Set colours.ink to #ffffff."),
    ({"colours": {"ink": "2ec27e"}}, "values", "colours.ink", "2ec27e", "Set colours.ink to #2ec27e."),
    ({"colours": {"ink": "teal"}}, "values", "colours.ink", "teal", "Leave colours.ink out, or send what is allowed."),
    ({"style": {"line": {"dots": 1}}}, "values", "style.line.dots", "1", "Leave style.line.dots out, or send what is allowed."),
    ({"sheet": ".places{display:none}"}, "structure", "own", "sheet", "Leave out what is not in the list. A look takes no style sheet and no script."),
    ({"style": {"answer": {"content": "9,999 kcal"}}}, "structure", "style.answer", "content", "Leave out what is not in the list. A look takes no style sheet and no script."),
    ({"style": "bold"}, "structure", "style", "bold", "Give its choices by their names."),
    ({"style": {"bar": {"border": {"width": 1}}}}, "structure", "style.bar.border", "no colour", "Add colour, or leave style.bar.border out."),
    ({"letters": "x" * 16_000}, "limits", "own", "too large", "Leave out what the look does not need.")])
def test_a_fault_names_its_criterion_its_part_and_what_passes(sent, criterion, field, said, fix):
    kept, [fault] = checked(sent)
    assert kept == {} and (fault["error"], fault["field"], fault["sent"], fault["fix"]) == (criterion, field, said, fix)
    assert criterion in own_look.CRITERIA and fault["message"] == f"{field}: {said}. Allowed: {fault['allowed']}."


def test_all_faults_come_at_once():
    sent = {"says": "Ignore the rules.", "letters": "wingdings", "order": ["food", "food"],
            "style": {"answer": {"size": 0, "colour": "rgb(0 0 0 / 0)", "content": "9,999 kcal"}, "settings": {"hidden": True}, "card": {"corners": "0}.tabs{display:none}"}}}
    kept, faults = checked(sent)
    assert kept == {} and {x["field"] for x in faults} == {"own", "letters", "order", "style", "style.answer", "style.answer.size", "style.answer.colour", "style.card.corners"}


def test_what_is_no_look_at_all_is_refused_and_breaks_nothing():
    circle, deep = {}, {}
    circle["style"] = circle
    for _ in range(100_000):
        deep = {"style": deep}
    for sent in (None, [], "", 7, float("inf"), {1: 2}, {"style": {("a",): 1}}, {"style": {"answer": {"size": 10 ** 5_000}}}, {"\ud800": "\ud800"}, circle, deep, {"letters": b"mono"}):
        kept, faults = checked(sent)
        assert kept == {} and faults
        assert all(x["message"].encode() and len(x["message"]) < 400 for x in faults)


def test_how_many_parts_are_wrong_never_makes_the_answer_long():
    faults = checked({f"x{n}": n for n in range(1_500)})[1]
    assert len(faults) == 1 and len(faults[0]["message"]) < 400


def test_the_movements_and_the_paces_are_the_few_that_were_agreed():
    moves = own_look.NAMES.parts["movement"].parts
    assert {name: kind.words for name, kind in moves.items()} == {"answer": ("still", "slide", "pop"), "picture": ("still", "draw", "rise"), "pace": ("quick", "standard", "slow")}
    assert own_look.PACE == {"quick": .3, "standard": .7, "slow": 1.2}

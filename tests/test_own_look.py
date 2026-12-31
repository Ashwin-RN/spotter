"""A look in a person's own words (app/own_look.py): what can be chosen, what is refused and with which fix."""
import copy
import random
import re

import pytest

from app import cards, own_look
from app.look import contrast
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


# ================================================================ between 2 choices

PAPER = {"ground": "#f4ecd8", "panel": "#efe5cd", "ink": "#1d2a44", "soft": "#4a566d", "mine": "#1f3a8a", "before": "#7f93bd", "goal": "#66490f", "track": "#e2d8bd"}
PLACES = ("name", "answer", "compared", "next", "note", "label")


def mended(look: dict, faults: list[dict]) -> dict:
    """The look with the fix of every fault put in."""
    look = copy.deepcopy(look)
    for fault in faults:
        part, passes = re.fullmatch(r"Set (\S+) to (\S+)\.", fault["fix"]).groups()
        *groups, last = part.split(".")
        held = look
        for group in groups:
            held = held.setdefault(group, {})
        held[last] = passes
    return look


def said(look: dict) -> dict:
    return {fault["field"]: (fault["error"], fault["sent"]) for fault in checked(look)[1]}


def test_the_default_and_a_light_look_pass():
    for colours in (own_look.STANDARD, PAPER):
        assert checked({"colours": colours}) == ({"colours": colours}, [])


@pytest.mark.parametrize("criterion, look, field", [
    ("structure", {"sheet": "x"}, "own"), ("values", {"letters": "wingdings"}, "letters"), ("limits", {"letters": "x" * 16_000}, "own"),
    ("words_seen", {"colours": {"ink": "#101216"}}, "colours.ink"), ("words_seen", {"style": {"note": {"colour": "panel"}}}, "style.note.colour"),
    ("graph_apart", {"colours": {"before": "#c08010"}}, "colours.before"), ("graph_apart", {"colours": {"track": "#e5492d"}}, "colours.track"),
    ("graph_apart", {"style": {"bar": {"border": {"width": 4, "colour": "mine"}}}}, "style.bar.border.colour"),
    ("signs_seen", {"colours": {"before": "#101a30"}}, "colours.before"), ("signs_seen", {"colours": {"ground": "#ff8b9d", "panel": "#ff8b9d"}}, "colours.ground")])
def test_every_criterion_has_a_look_that_fails_it(criterion, look, field):
    assert said(look)[field][0] == criterion
    assert {*own_look.CRITERIA} == {"structure", "values", "limits", "words_seen", "graph_apart", "signs_seen", *own_look.AT_THE_DRAW}


def test_words_are_seen_on_all_they_can_stand_on():
    for part in PLACES:
        for behind in ({"colours": {"ground": "#3c3c3c"}}, {"colours": {"panel": "#3c3c3c"}}, {"style": {"card": {"pattern": {"kind": "lines", "gap": 9, "colour": "#3c3c3c"}}}}):
            look = copy.deepcopy(behind)
            look.setdefault("style", {})[part] = {"colour": "#8c8c8c"}  # 5.9 and more from Spotter's own ground, 3.3 from #3c3c3c
            assert (f"style.{part}.colour" in said(look)) == (part != "answer"), (part, behind)
    assert said({"style": {"answer": {"colour": "#4a4a4a"}}})["style.answer.colour"][1].startswith("#4a4a4a, 2.")


def test_the_large_figure_is_seen_on_its_own_shadow():
    shadow = lambda colour, x: {"style": {"answer": {"shadow": {"x": x, "y": 0, "colour": colour}}}}
    assert said(shadow("ink", 3)) == {"style.answer.shadow.colour": ("words_seen", "#f3f5f9, 1.0 apart from the answer #f3f5f9")}
    assert said(shadow("track", 3)) == {} and said(shadow("ink", 0)) == {}  # one that falls nowhere is not drawn


def test_new_and_before_are_3_apart():
    sent = {"colours": {"before": "#3f86f0"}}
    assert said(sent) == {"colours.before": ("graph_apart", "#3f86f0, 2.29 apart from mine #ffc738")}
    now = mended(sent, checked(sent)[1])["colours"]["before"]
    assert contrast(now, own_look.STANDARD["mine"]) >= 3 and contrast(now, own_look.STANDARD["ground"]) >= 2


def test_where_before_has_no_room_mine_moves_too():
    sent = {"colours": {"mine": "#858585", "before": "#858585"}}
    faults = checked(sent)[1]
    assert {x["field"] for x in faults} == {"colours.mine", "colours.before"} and not checked(mended(sent, faults))[1]
    loud = {"colours": {"mine": "#858585", "before": "#ffffff"}}  # the louder of the 2 is before: told apart all the same
    assert not checked(loud)[1]


def test_what_is_not_reached_yet_is_quieter_than_all_that_fills_a_graph():
    assert said({"colours": {"before": "#b0530a", "track": "#8a8a8a"}})["colours.track"] == ("graph_apart", "#8a8a8a, louder than before #b0530a")
    assert said({"colours": {"food": "#4a4a4a", "track": "#3f5230"}})["colours.track"][1].startswith("#3f5230, ")  # a page's area is a fill like any other
    assert said({"colours": {"track": "#2a4a80"}}) == {}
    assert said({"colours": {"track": "#2f69c8"}}) == {"colours.track": ("graph_apart", "#2f69c8, too like before #3270d5")}


@pytest.mark.parametrize("like", ["mine", "before", "track", "food"])
def test_the_frame_of_a_bar_is_told_from_what_is_in_the_bar(like):
    look = {"colours": {"food": "#f5823a"}, "style": {"bar": {"height": 14, "border": {"width": 4, "colour": like}}}}
    [fault] = checked(look)[1]
    assert (fault["error"], fault["field"]) == ("graph_apart", "style.bar.border.colour") and f"too like {like} " in fault["sent"]
    look["style"]["bar"]["border"] = {"width": 0, "colour": like}
    assert not checked(look)[1]  # a frame of 0 px is none


def test_the_outline_of_a_set_still_to_do_is_seen():
    assert said({"style": {"todo": {"border": {"width": 1, "colour": "track"}}}})["style.todo.border.colour"][0] == "signs_seen"
    assert not checked({"style": {"todo": {"border": {"width": 1, "colour": "soft"}}}})[1]


def test_a_done_set_is_never_drawn_as_one_to_do():
    """Filled is done, in the colour of what was just logged. A look has no name that could say otherwise."""
    for name in ("fill", "colour"):
        assert said({"style": {"sets": {name: "ground"}}}) == {"style.sets": ("structure", name)}


def test_a_colour_that_was_not_sent_is_called_spotters_own():
    faults = {x["field"]: x["sent"] for x in checked({"colours": {"ground": "#f4ecd8"}})[1]}
    assert faults["colours.panel"].startswith("Spotter's own #12151d, ") and faults["colours.ink"].startswith("Spotter's own #f3f5f9, ")


def by_chance(rng) -> dict:
    """Colours nobody would send, in all the places that take one."""
    one = lambda: rng.choice(["#%06x" % rng.randrange(1 << 24), rng.choice(own_look.PICKED.names)])
    look = {"colours": {name: "#%06x" % rng.randrange(1 << 24) for name in own_look.PICKED.names if rng.random() < .5}, "style": {}}
    for part, held in {**{part: {"colour": one()} for part in PLACES}, "card": {"pattern": {"kind": "grid", "gap": 9, "colour": one()}},
                       "todo": {"border": {"width": 1, "colour": one()}}, "bar": {"border": {"width": 1, "colour": one()}}}.items():
        if rng.random() < .4:
            look["style"][part] = held
    if rng.random() < .4:
        look["style"].setdefault("answer", {})["shadow"] = {"x": 2, "y": 2, "colour": one()}
    return look


def test_the_fix_of_a_fault_passes_the_check():
    """300 looks by chance: all the fixes put in together pass, and what passes is measured here again, not by the check."""
    rng = random.Random(7)
    for _ in range(300):
        sent = by_chance(rng)
        faults = checked(sent)[1]
        look, none = checked(mended(sent, faults))
        assert none == [], (sent, faults, none)
        c = {**own_look.STANDARD, **look["colours"]}
        real = lambda colour: c.get(colour, c["before"]) if colour in own_look.PICKED.names else colour
        on = [c["ground"], c["panel"]]
        stands = [*on, *([real(look["style"]["card"]["pattern"]["colour"])] if "card" in look["style"] else [])]
        words = {**{name: c[name] for name in ("ink", "soft", "goal", "mine")}, **{part: real(look["style"][part]["colour"]) for part in PLACES if "colour" in look["style"].get(part, {})}}
        assert all(contrast(colour, behind) >= (3 if name == "answer" else 4.5) for name, colour in words.items() for behind in stands)
        assert contrast(c["mine"], c["before"]) >= 3 and all(contrast(c[name], behind) >= 2 for name in ("before", *own_look.AREAS) if name in c for behind in on)
        assert all(contrast(c["track"], behind) < contrast(c[name], behind) for name in ("mine", "before", *own_look.AREAS) if name in c for behind in on)

"""What a look in a person's own words comes to on a card (app/own_look_card.py): rules and values of Spotter's own, for the names of
app/cards/places.css. How it is drawn: tests/browser. Synthetic looks; no network."""
import json
import random
import re
from pathlib import Path

import pytest

from app import look as quick
from app import own_look, own_look_card
from tests.test_own_look import DOT, DRAWN, FIRST_DAY, look_with

LOOKS = json.loads((Path(__file__).parent / "fixtures" / "own_looks.json").read_text(encoding="utf-8"))
SHEET = re.sub(r"/\*.*?\*/", "", (Path(own_look.__file__).parent / "cards" / "places.css").read_text(encoding="utf-8"), flags=re.S)
ROOT = dict(re.findall(r"(--[a-z-]+):\s*([^;]+);", SHEET[:SHEET.index("}")]))
BESIDE = {*re.findall(r"var\((--[a-z-]+)", "".join(own_look_card.PARTS.values()))}  # the names that Spotter's other rules for a look read
PAGES_ALONE = ("order", *(f"colours.{area}" for area in own_look.AREAS))  # what a look says of the 4 pages and no card has


def drawn(look: dict) -> dict:
    kept, faults = own_look.checked(look)
    assert not faults, faults
    return own_look_card.card(kept)


def read(look: dict) -> dict:
    """The same with no check, for a choice that alone does not pass, such as a cream ground."""
    faults: list = []
    kept = own_look._read(own_look.NAMES, look, "own", faults)
    assert not faults
    return own_look_card.card(kept)


def values(out: dict) -> dict:
    return {name: value for _, names, _ in out.get("layers", []) for name, value in names.items()}


def rules(out: dict) -> str:
    return "".join(said for *_, said in out.get("layers", [])) + out.get("hides", "")


def places(*some: dict) -> dict:
    return {"art": {"x": DOT}, "drawings": [*some]}


def test_a_look_of_no_choices_is_the_card_as_it_is():
    assert own_look_card.card({}) == {} == drawn({"style": {"card": {}}, "movement": {}}) == drawn({"order": ["lifts"]})


def test_the_colours_that_a_look_leaves_out_are_the_sheets():
    assert {f"--{name}": colour for name, colour in own_look.STANDARD.items() if name != "panel"} == {name: ROOT[name] for name in (
        "--ground", "--ink", "--soft", "--mine", "--before", "--track", "--goal")}


@pytest.mark.parametrize("part", [part for part in FIRST_DAY if not part.startswith(PAGES_ALONE)])
def test_each_choice_changes_the_card_alone(part):
    said = [json.dumps(read(look_with(part, end))) for end in FIRST_DAY[part]]
    if part.endswith((".x", ".y", ".width", ".corners", ".size")) or part in ("letters", "forms.food", "forms.line", "movement.picture", "movement.answer", "movement.pace"):
        assert len({*said}) == len(said), said
    assert any(one != "{}" for one in said), part


@pytest.mark.parametrize("place", DRAWN)
def test_each_drawing_changes_the_card(place):
    said, ends = DRAWN[place]
    alone = drawn(places({"place": place, **said}))
    assert "::before" in rules(alone) or "::after" in rules(alone)
    for name, some in ends.items():
        for end in some:
            assert drawn(places({"place": place, **said, name: end})) != alone or end == said.get(name, 1)
    for repeats, more in (("own-blink", {}), ("own-run", {"frames": 2})):
        if ("beats" in ends) and (repeats == "own-run") == (place == "runner"):
            assert repeats in rules(drawn(places({"place": place, **said, "beats": 1, **more}))) and repeats not in rules(alone)


def test_a_value_is_for_a_name_that_a_rule_reads():
    for look in [*LOOKS.values(), *(look_with(part, end) for part, ends in FIRST_DAY.items() for end in ends)]:
        assert {*values(read(look))} <= {*ROOT} | BESIDE


def test_a_rule_reads_no_name_that_nobody_gives():
    """A part that is on has a value for each name it reads, and the names of small words have one to fall back on."""
    for look in [*LOOKS.values(), *(look_with(part, ends[-1]) for part, ends in FIRST_DAY.items()), places({"place": "corner", "art": "x", "beats": 1}, {"place": "runner", "art": "x", "frames": 2, "beats": 1})]:
        out = read(look)
        assert {*re.findall(r"var\((--[a-z-]+)\)", rules(out))} <= {*ROOT, *values(out), "--share", "--shade-right"}


def test_every_rule_of_the_sheet_is_put_on_by_some_look():
    some = [*(look_with(part, end) for part, ends in FIRST_DAY.items() for end in ends),
            *(places({"place": place, **said, **({"beats": 1} if "beats" in ends else {}), **({"frames": 2} if "frames" in ends else {})}) for place, (said, ends) in DRAWN.items())]
    out = "".join(rules(read(look)) for look in some)
    assert [name for name, part in own_look_card.PARTS.items() if part not in out] == []


def test_a_colour_by_its_name_is_that_colour():
    colours = {"ground": "#101418", "food": "#f5823a"}
    for name, colour in (("ground", "#101418"), ("food", "#f5823a"), ("ink", own_look.STANDARD["ink"]), ("body", own_look.STANDARD["before"])):  # an area with none is before
        by = [read({"colours": colours, "style": {"row": {"colour": said}, "bar": {"border": {"width": 2, "colour": said}}}}) for said in (name, colour)]
        assert by[0] == by[1] and colour in json.dumps(by)


@pytest.mark.parametrize("name", [name for name, look in LOOKS.items() if not own_look.checked(look)[1]])
def test_what_is_worked_out_can_be_seen(name):
    said = values(drawn(LOOKS[name]))
    assert quick.contrast(said["--on-mine"], said["--mine"]) >= 4.5 and quick.contrast(said["--track-edge"], said["--ground"]) >= 3
    assert quick.contrast(said["--ink"], said["--bubble"]) >= 4.5


def test_an_edge_stands_outside_what_it_is_round():
    out = rules(read({"style": {"bar": {"border": {"width": 4, "colour": "#ffffff"}}, "sets": {"border": {"width": 2, "colour": "#ffffff"}}}}))
    assert own_look_card.PARTS["bar with an edge"] in out and own_look_card.PARTS["sets with an edge"] in out and out.count("content-box") == 2


def test_a_done_set_and_one_to_do_are_told_apart_whatever_a_look_says():
    """Filled is done and an outline is still to do: no look has a word for the fill, nor for no outline."""
    for look in LOOKS.values():
        assert not re.search(r"\.(todo|done|beyond|torn|earlier|added) \{[^}]*background", rules(read(look)))
    assert not own_look.NAMES.parts["style"].parts["todo"].parts["border"].parts["width"].holds(0)


def test_a_form_with_no_graph_leaves_no_sign_of_one():
    out = drawn({"forms": {"food": "number", "line": "number"}})
    assert out == {"chart": "bar", "hides": "\n".join(own_look_card.PARTS[f"{part} as a number"] for part in ("food", "line"))} and ".mark-names" in out["hides"]
    assert not re.search(r":is\([^)]*::", out["hides"])  # a browser passes over ::before in a list like that, so the sign would stay
    assert drawn({"forms": {"food": "dial"}}) == {"chart": "dial"}


def test_the_small_words_are_all_of_them():
    """A kind of small word that the card gets later is drawn in a look too: each rule at rest that takes the size of small words is in the part "label"."""
    over, asked = ("told-", "button", ".to-add", ".sorry-for"), {}
    for where, says in re.findall(r"\.places ([^{}]+)\{([^{}]*)\}", SHEET):
        if "--label-size" in says and not any(x in where for x in over):
            asked[where.strip()] = says
    reached = re.search(r":is\((.+?)\) \{", own_look_card.PARTS["label"])[1].split(", ")
    assert {*asked} == {*reached} - {".periods > button"}


def test_words_that_move_are_never_hidden_and_nothing_moves_for_who_asks_for_less():
    for part in ("answer", "picture"):
        for way in own_look.NAMES.parts["movement"].parts[part].words:
            out = rules(drawn({"movement": {part: way}}))
            assert not out or out.startswith("@media (prefers-reduced-motion: no-preference) {") or "animation: none" in out
            assert part != "answer" or not re.search("opacity|clip|visibility|color", out)
    assert all(part.startswith("@media (prefers-reduced-motion: no-preference)") for part in own_look_card.PARTS.values() if "animation: own" in part)


def test_nothing_that_is_written_can_leave_its_place():
    """Whatever passes the check: a rule holds no address but a picture as code, and each { has its }."""
    rng = random.Random(7)
    for look in [*LOOKS.values(), *({"style": {rng.choice(("card", "bar")): {"corners": rng.uniform(0, 17)}}, **places({"place": "band", "art": "x", "height": rng.uniform(40, 120)})} for _ in range(50))]:
        out = read(look)
        assert rules(out).count("{") == rules(out).count("}")
        for said in (rules(out), *values(out).values()):
            assert not re.search(r"</|@import|expression|\\|/\*", said) and said.count("url(") == len(re.findall(r'url\("data:image/svg\+xml;base64,[A-Za-z0-9+/=]+"\)', said))
        assert not any(re.search("[;{}]", re.sub(r'^url\("data:image/svg\+xml;base64,[A-Za-z0-9+/=]+"\)$', "", value)) for value in values(out).values())


def test_a_set_to_do_has_the_corners_of_the_sets_until_a_look_gives_it_its_own():
    sets = values(read({"style": {"sets": {"corners": 7}}}))
    assert (sets["--set-corners"], sets["--set-todo-corners"]) == ("7px", "7px")
    both = values(read({"style": {"sets": {"corners": 7}, "todo": {"corners": 0}}}))
    assert (both["--set-corners"], both["--set-todo-corners"]) == ("7px", "0px")


@pytest.mark.parametrize("place", [place for place, (_, ends) in DRAWN.items() if "beats" in ends])
def test_a_movement_that_repeats_stands_still_after_5_seconds(place):
    for beats in DRAWN[place][1]["beats"]:
        out = values(drawn(places({"place": place, **DRAWN[place][0], "beats": beats})))
        turns = int(out[f"--{place}-turns"])
        assert turns >= 1 and (turns == 1 or turns * beats <= 5) and (turns + 1) * beats > 5, (beats, turns)


def test_a_band_has_the_corners_inside_the_cards_edge():
    def band(card):
        return values(drawn({**places({"place": "band", **DRAWN["band"][0]}), "style": {"card": card}}))["--band-corners"]
    edge = {"width": 4, "colour": "#ffffff"}
    assert [band({}), band({"corners": 10, "border": edge}), band({"corners": 2, "border": edge})] == ["16px", "6px", "0px"]


def test_what_a_part_takes_away_is_named_here():
    """Never a word or a figure: the dots of a line, the bar of a food, a graph with the names under it, and the sign of its goal."""
    gone = {name: re.findall(r"([^{}]+) \{ display: none; \}", part) for name, part in own_look_card.PARTS.items() if "display: none" in part}
    assert gone == {"line with no dots": [".places .marks"], "food as a number": [".places .count > .reach"],
                    "line as a number": [".places :is(.plotted, .mark-names), .places .goal-key::before"]}


def test_a_drawing_stands_behind_the_words_and_off_a_day_that_is_over_or_not_whole():
    assert "z-index: -1" in own_look_card.PARTS["margin"]
    for part in ("runner", "runner that runs"):
        assert all(".meter:not(.full):not(:has(.torn))::before" in said for said in re.findall(r"[^{}]*::before", own_look_card.PARTS[part])), part


def test_no_part_colours_a_sign_anew():
    for name, part in own_look_card.PARTS.items():
        assert not re.search(r"\.(todo|done|beyond|torn|earlier|added)[^{}:]*\{[^}]*(background|color|clip)", part), name

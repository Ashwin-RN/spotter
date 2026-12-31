"""What a look in a person's own words comes to on a page of their record (app/own_look_page.py): rules and values of Spotter's own, for the
names of static/site/signed-in.css. How it is drawn: tests/browser. Synthetic looks; no network."""
import json
import random
import re
from pathlib import Path

import pytest

from app import own_look, own_look_page
from tests.test_own_look import DOT, FIRST_DAY, look_with
from tests.test_own_look_card import LOOKS

SHEET = re.sub(r"/\*.*?\*/", "", (Path(own_look.__file__).parent / "static" / "site" / "signed-in.css").read_text(encoding="utf-8"), flags=re.S)
ROOT = {*re.findall(r"(--[a-z0-9-]+):", re.search(r":root {(.*?)}", SHEET, re.S)[1])}
BESIDE = {*re.findall(r"var\((--[a-z-]+)", "".join(own_look_page.PARTS.values()))}  # the names that Spotter's other rules for a look read
CARDS_ALONE = ("movement", "order", "style.card.shadow", "style.compared", "style.next", "style.label", "style.todo", "style.bar.border", "style.bar.height",
               "style.bar.outline", "style.line.point", "style.note.size")  # what a page does not take. order is the page's own markup
SAME = ("letters", "forms.food", "forms.line")  # a choice of these that is a page as it is


def read(look: dict):
    """A look with no check, for a choice that alone does not pass, such as a cream ground."""
    faults: list = []
    kept = own_look._read(own_look.NAMES, look, "own", faults)
    assert not faults
    return own_look_page.page(kept)


def values(sheet: str) -> dict:
    return dict(re.findall(r"([a-z0-9-]+):([^;]+);", sheet[:sheet.index("}")]))


def test_a_look_that_says_nothing_of_a_page_has_none():
    assert own_look_page.page({}) is None is read({"movement": {"answer": "pop"}}) is read({"forms": {"food": "dial"}}) is read({"order": ["lifts"]})


@pytest.mark.parametrize("part", FIRST_DAY)
def test_each_choice_changes_the_page_or_is_named_here_as_of_cards_alone(part):
    ends = [read(look_with(part, end)) for end in FIRST_DAY[part]]
    if part.startswith(CARDS_ALONE):
        assert ends == [None] * len(ends) or part.startswith("style.card.shadow"), part
    else:
        assert any(ends), part
        if part.endswith((".width", ".corners", ".size")) or part in SAME:
            assert len({one and one.name for one in ends}) == len(ends) - (part == "forms.food"), part


def test_a_value_is_for_a_name_that_a_rule_reads_and_a_rule_reads_none_that_nobody_gives():
    for look in [*LOOKS.values(), *(look_with(part, end) for part, ends in FIRST_DAY.items() for end in ends)]:
        if held := read(look):
            given = {*values(held.sheet)} - {"color-scheme"}
            assert given <= ROOT | BESIDE
            assert {*re.findall(r"var\((--[a-z-]+)\)", held.sheet)} <= ROOT | given


def test_every_rule_of_the_sheet_is_put_on_by_some_look():
    some = [*(look_with(part, end) for part, ends in FIRST_DAY.items() for end in ends), *LOOKS.values()]
    out = "".join(held.sheet for look in some if (held := read(look)))
    assert [name for name, part in own_look_page.PARTS.items() if part not in out] == []


def by_chance(rng) -> dict:
    """8 colours by chance and some areas, with the mends of their faults put in."""
    from tests.test_own_look import mended
    names = [*own_look.STANDARD, *(area for area in own_look.AREAS if rng.random() < .5)]
    look = {"colours": {name: "#%06x" % rng.randrange(1 << 24) for name in names}}
    for _ in range(4):
        kept, faults = own_look.checked(look)
        if not faults:
            return kept
        look = mended(look, faults)
    return {}


def test_what_is_worked_out_can_be_read_in_any_look_that_passes():
    """The words on what is pressed and on a filled set, and the names in the colour of their area."""
    rng, seen = random.Random(3), 0
    for _ in range(400):
        if not (look := by_chance(rng)):
            continue
        now, seen = values(own_look_page.page(look).sheet), seen + 1
        for words, behind in (("--ink", "--press"), ("--ink-2", "--press"), ("--ink", "--pressed"), ("--ink-2", "--panel"), ("--on-lifts", "--lifts"),
                              ("--danger", "--panel"), *((f"--{area}-name", "--panel") for area in own_look.AREAS)):
            assert own_look._apart(now[words], now[behind]) >= 4.5, (words, look)
    assert seen > 300


def test_an_area_with_no_colour_is_what_was_there_already():
    now = values(read({"colours": {"before": "#4580f5", "food": "#f5823a"}}).sheet)
    assert (now["--food"], now["--lifts"], now["--cardio"], now["--body"]) == ("#f5823a", *["#4580f5"] * 3)


def test_another_look_or_another_picture_is_another_address():
    band = lambda art: {"art": {"x": art}, "drawings": [{"place": "band", "art": "x", "height": 80}]}
    one, same, other = read(band(DOT)), read(band(DOT)), read(band(DOT.replace("#ff0000", "#00ff00")))
    assert one == same and one.name != other.name and one.pictures.keys() != other.pictures.keys()
    for held in (one, other):
        [name] = held.pictures
        assert f'url("{own_look_page.AT}{name}.svg")' in held.sheet and re.fullmatch("[0-9a-f]{20}", held.name) and re.fullmatch("[0-9a-f]{20}", name)


def test_only_the_band_is_a_picture_on_a_page():
    look = {"art": {"x": DOT}, "drawings": [{"place": "corner", "art": "x"}, {"place": "runner", "art": "x"}]}
    assert read(look) is None


def test_nothing_that_is_written_can_leave_its_place():
    """A sheet is Spotter's own rules and 1 list of values, and loads nothing but the page's own pictures."""
    for look in LOOKS.values():
        held = read(look)
        rest = held.sheet[held.sheet.index("}") + 1:]
        for part in own_look_page.PARTS.values():
            rest = rest.replace(part, "")
        assert rest.strip() == ""
        assert all(re.fullmatch(own_look_page.AT + r'[0-9a-f]{20}\.svg', where) for where in re.findall(r'url\("([^"]*)"\)', held.sheet)) and "@import" not in held.sheet
        assert not re.search(r"[<>\\@{]", json.dumps([*values(held.sheet).values()]).replace('\\"', ""))


def test_no_part_hides_a_figure_or_a_sign():
    """What a part takes away is a graph that the look asked to have as its number, and the dots of a line. The week of food then says each
    day and its figure in a row, which tests/browser/test_own_look_page.py reads."""
    away = {name: re.findall(r"\s*([^{}]+) \{[^}]*(?:display: none|visibility|opacity)", part) for name, part in own_look_page.PARTS.items()}
    assert {name: said for name, said in away.items() if said} == {
        "line with no dots": [".weighed"], "food as a number": [".of-food .dial svg, .of-food .bars .bar", ".days7 :is(svg, a span)"],
        "line as a number": [":is(.trail, .spark, .of-dots)"]}


def test_the_tabs_and_the_head_of_a_page_are_read_in_any_letters():
    for letters in ("serif", "mono", "sans"):
        assert ':is(.tabs, .top, .skip) { font-family: "Bebas Neue"' in read({"letters": letters}).sheet

"""The body's shapes, app/body.json: the 1 place they are, for the page a link opens and for both cards in a chat."""
import json
import re

import pytest

from app import cards, exercises, plots

FRAME = (640, 620)


def test_every_muscle_is_on_a_side_and_no_side_has_a_name_that_is_none_of_the_17():
    assert {name for view in plots.BODY for name in view["muscles"]} == set(exercises.MUSCLE_NAMES)
    assert [view["name"] for view in plots.BODY] == ["Front", "Back"]
    names = json.loads(cards.BODY.read_text(encoding="utf-8"))["names"]  # the order of the arrows on the card
    assert sorted(names) == sorted(exercises.MUSCLE_NAMES)


def test_half_of_each_shape_is_written_and_its_mirror_stays_in_the_frame_and_off_the_other_side():
    edges = []
    for view in plots.BODY:
        paths = [view["outline"], view["head"], view["middle"], view["lines"], *view["muscles"].values()]
        for path in paths:
            assert re.fullmatch(r"[MLQCZ\d\s.]+", path), path  # pairs of figures alone, and none left of the middle
        numbers = [[float(n) for n in re.findall(r"[\d.]+", path)] for path in paths]
        wide, tall = max(max(one[::2]) for one in numbers), max(max(one[1::2]) for one in numbers)
        assert tall <= FRAME[1]
        edges += [view["at"] - wide, view["at"] + wide]
    assert edges == sorted(edges) and edges[0] >= 0 and edges[-1] <= FRAME[0]


@pytest.mark.parametrize("page", [cards.PAGE, cards.ANSWER_PAGE], ids=["log", "answer"])
def test_both_cards_carry_the_shapes_the_page_draws(page):
    [held] = re.findall(r'<script type="application/json" id="body">(.*?)</script>', page)
    assert json.loads(held)["views"] == plots.BODY

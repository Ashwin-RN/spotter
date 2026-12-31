"""The body on the card of an answer: its 4 shades are told apart in every look. Synthetic looks and figures; no network."""
import itertools

import pytest

from tests.browser.test_card_look import BODY, asked, deck  # noqa: F401 - deck is a fixture
from tests.browser.test_own_look import LOOKS, worn

MUSCLES = asked({"id": "muscles", "name": "Muscles", "answer": {"words": "Biceps: 16.5 sets"}, "picture": BODY})
# How light each shade is on the body, from none to the most, whatever way its colour is written.
LIGHT = """names => names.map(n => {
  const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d');
  pen.fillStyle = getComputedStyle(document.querySelector(`[data-m="${n}"] path`)).fill; pen.fillRect(0, 0, 1, 1);
  const [r, g, b] = [...pen.getImageData(0, 0, 1, 1).data].map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  return .2126 * r + .7152 * g + .0722 * b; })"""


@pytest.mark.parametrize("name", ["Spotter's own", *LOOKS])
def test_none_the_fewest_and_the_middle_are_told_apart_in_every_look(deck, name):  # noqa: F811
    [frame] = deck(worn([MUSCLES], LOOKS[name]) if name in LOOKS else [MUSCLES], "answer")
    shades = frame.evaluate(LIGHT, ["neck", "calves", "chest"])
    assert shades in (sorted(shades), sorted(shades, reverse=True))  # each step goes the same way
    apart = [(max(a, b) + .05) / (min(a, b) + .05) for a, b in itertools.pairwise(shades)]
    assert min(apart) >= 1.4, apart

"""The marks on a chart in style.css: a mark never takes a data colour, and what is drawn on it still shows."""
import re

import pytest

from .test_css import CSS_PATH, NIGHT_TOKENS, TOKENS, over, ratio

PART = CSS_PATH.read_text(encoding="utf-8")


@pytest.mark.parametrize("tokens", [TOKENS, NIGHT_TOKENS], ids=["day", "night"])
@pytest.mark.parametrize("page, words", [("--bg", ("--text", "--text-2")), ("--surface", ("--text", "--text-2", "--today"))])
def test_a_mark_is_grey_and_the_data_shows_on_it(tokens, page, words):
    """The strips stand on the page, the two framed charts on a card: those alone have a read-out and a goal's words."""
    rules = [line for line in PART.splitlines() if re.match(r"\.(mark-|strip-marks)", line)]
    assert rules and set(re.findall(r"var\((--[\w-]+)\)", "".join(rules))) == {"--text-3", "--text-2", "--font"}
    [end] = re.findall(r"\.mark-edge.*stroke-opacity: ([.\d]+)", PART)
    assert ratio(over(tokens["--text-3"], float(end), tokens[page]), tokens[page]) >= 3
    [shade] = re.findall(r"\.mark-bands .*opacity: ([.\d]+)", PART)
    band = over(tokens["--text-3"], float(shade), tokens[page])
    for word in words:
        assert ratio(tokens[word], band) >= 4.5, word
    for data in ("--text", "--point", "--fill", "--text-3"):  # dots, a framed chart's points, every line, a hollow mark
        assert ratio(tokens[data], band) >= 3, data

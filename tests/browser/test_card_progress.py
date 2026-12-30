"""The large figure on both cards is the latest and stays: a point that is touched says its own. Drawn in Chromium, in the sealed frames
of the 2 cards' own tests."""
from tests.browser import test_answer_page as answer, test_card_page as log
from tests.browser.test_answer_page import draw as draw_answer  # noqa: F401 - fixture
from tests.browser.test_card_page import draw as draw_log  # noqa: F401 - fixture

SETS = [{"when": "12 Dec", "figure": "72.5 kg", "text": "2 sets", "under": [[""], ["", "60 kg"]],
         "blocks": ["5", {"says": "Set 2", "parts": [["4", 72.5], ["8", 60]]}]}]


def test_both_cards_are_in_one_font_and_no_word_is_under_16_px(draw_answer, draw_log):
    """What a figure of a set is cut to in its block (--cut) is by the block's height, and no word."""
    small = """[...document.querySelectorAll('body *')].filter(e => !e.closest('.blocks i, script') && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))
        .map(e => getComputedStyle(e)).filter(s => parseFloat(s.fontSize) < 16 || !s.fontFamily.startsWith('"Bebas Neue"')).length"""
    for draw, one in ((draw_answer, answer.card({**answer.BENCH, "note": "Up 10 kg since 1 Dec.", "sets": SETS}, answer.WEIGHT)),
                      (draw_log, {"tiles": [log.LIFT], "lines": [{"mark": "new", "name": "Sleep", "words": "7 h."}]})):
        frame = draw(one)
        assert frame.evaluate(small) == 0 and frame.evaluate("document.fonts.size") == 1

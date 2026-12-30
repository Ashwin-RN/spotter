"""A person's own look on both cards, drawn in Chromium (app/cards/look.js): their colours, the day as a bar, the stripes past a goal,
the example, and an answer that draws nothing."""
import pytest

from app import cards, look
from tests.browser.test_answer_page import BENCH, WEIGHT, card
from tests.browser.test_answer_page import draw as answer  # noqa: F401 - a fixture
from tests.browser.test_card_page import CHAT, FOOD, LIFT, SEAL
from tests.browser.test_card_page import draw as log  # noqa: F401 - a fixture

GREEN = {"names": look.names("#2ec27e")}
NAMES = "() => Object.fromEntries(['--mine', '--field', '--field-2', '--field-3'].map(n => [n, getComputedStyle(document.documentElement).getPropertyValue(n).trim()]))"
TODAY = {"--mine": "#ffc738", "--field": "#3373da", "--field-2": "#1f4f98", "--field-3": "#143566"}
OVER = {**FOOD["dials"][0], "now": 2300, "under": True, "parts": [[1600, "Lunch", "1,600"], [700, "This dinner", "700"], [0, "Over the goal", "300"]]}


def meal(*dials, **more):
    return {"tiles": [{**FOOD, "dials": list(dials) or FOOD["dials"], "foods": []}], "lines": [], **more}


@pytest.mark.parametrize("page", [cards.PAGE, cards.ANSWER_PAGE], ids=["the logging card", "the question card"])
@pytest.mark.parametrize("more", [{"structuredContent": {"summary": "Logged."}}, {"isError": True}], ids=["an answer", "a refusal"])
def test_nothing_to_draw_draws_nothing_and_asks_for_no_height(chromium, page, more):
    tab, faults = chromium.new_page(viewport={"width": 358, "height": 900}), []
    tab.on("pageerror", lambda e: faults.append(str(e)))
    sealed = page.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)
    assert tab.evaluate(CHAT, [sealed, {"content": [], **more, "_meta": {cards.KEY: {"nothing": True}}}]) == 1  # and then 0, below
    tab.wait_for_timeout(1700)  # past the wait for the letters, after which a card would be there
    assert tab.frames[-1].evaluate("document.getElementById('root').childElementCount") == 0
    assert tab.evaluate("document.querySelector('iframe').style.height") == "0px" and faults == []
    tab.close()

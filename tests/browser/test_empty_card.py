"""A card that draws nothing closes its box (app/cards/look.js): it asks for a height of 1 and then of 0, a drawn frame or more apart,
the same on both cards. What a real chat app does with it is not seen here."""
import pytest

from app import cards
from tests.browser.test_answer_page import WEIGHT, card
from tests.browser.test_card_page import FOOD, SEAL

FRAME = 1000 / 60
# A chat app that hands over some answers, one after the other, and keeps every height it is asked for, with when.
APP = """([html, answers]) => new Promise(ok => {
  const f = document.createElement('iframe'), asked = []; f.sandbox = 'allow-scripts'; f.style.cssText = 'width:100%;height:480px;border:0';
  const send = m => f.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
  addEventListener('message', ({ source, data: { id, method, params: p } }) => {
    if (source !== f.contentWindow) return;
    if (method === 'ui/initialize') send({ id, result: { hostContext: {} } });
    else if (method === 'ui/notifications/initialized') { answers.forEach(params => send({ method: 'ui/notifications/tool-result', params })); setTimeout(() => ok(asked), 2200); }
    else if (method === 'ui/notifications/size-changed') asked.push([p.height, performance.now()]);
  });
  f.srcdoc = html; document.body.replaceChildren(f);
})"""
EMPTY = {"content": [], "_meta": {cards.KEY: {"nothing": True}}}
PAGES = pytest.mark.parametrize("page, full", [(cards.PAGE, {"tiles": [FOOD], "lines": []}), (cards.ANSWER_PAGE, card(WEIGHT))],
                                ids=["the logging card", "the question card"])


@pytest.fixture()
def heights(chromium):
    def asked(page, *answers):
        tab = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion="reduce")
        sealed = page.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)
        found = tab.evaluate(APP, [sealed, list(answers)])
        tab.close()
        return found
    return asked


@PAGES
def test_an_empty_card_asks_for_1_and_then_for_0_and_for_nothing_after(heights, page, full):
    (first, at), (last, then) = heights(page, EMPTY)
    assert (first, last) == (1, 0) and then - at >= FRAME


@PAGES
def test_a_card_with_something_on_it_never_asks_for_either(heights, page, full):
    asked = [height for height, _ in heights(page, {"content": [], "_meta": {cards.KEY: full}})]
    assert asked and min(asked) > 1

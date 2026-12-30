"""The question card drawn in Chromium, in a frame sealed as the MCP Apps standard seals one, with a stand-in chat app around it that
answers when the card asks for more."""
import copy
import re

import pytest

from app import cards
from tests.browser.test_card_page import SEAL

CHAT = """([html, params, can, dims]) => new Promise(ok => {
  const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; f.style.cssText = 'width:100%;height:20px;border:0';
  const send = m => f.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
  window.heard = []; window.next = null; window.height = 0;
  addEventListener('message', ({ source, data: { id, method, params: p } }) => {
    if (source !== f.contentWindow) return;
    if (method === 'ui/initialize') send({ id, result: { hostCapabilities: can, hostContext: { containerDimensions: dims } } });
    else if (method === 'ui/notifications/initialized') send({ method: 'ui/notifications/tool-result', params });
    else if (method === 'tools/call') { heard.push(p); send(next ? { id, result: next } : { id, error: { code: 1, message: 'no' } }); }
    else if (method === 'ui/update-model-context') { heard.push(p.content[0].text); send({ id, result: {} }); }
    else if (method === 'ui/notifications/size-changed') { window.height = p.height; f.style.height = p.height + 'px'; ok(); }
  });
  f.srcdoc = html; document.body.replaceChildren(f);
})"""
ALL = {"serverTools": {}, "updateModelContext": {}}
BAD = "<img src=x onerror=\"document.title='run'\"><b>Bench</b> & " + "long" * 30


def line(show, name, figures, **more):
    points = [[f"2026-12-{day:02}", n, "Not known" if n is None else f"{n} kg", f"{day} Dec"] for day, n in figures]
    return {"show": show, "name": name, "note": f"Up in {name}.", "says": [], "of": "estimated max", "adds": False, "points": points,
            "breaks": [], "low": 70, "high": 100, "plans": [], **more}


def card(*lines, over="12w", ask=True):
    return {"title": "A, with B", "lead": "", "view": "", "ask": {"show": [one["show"] for one in lines] if ask else [], "over": over},
            "parts": [{"id": "time-line", "show": lines[0]["show"], "kind": "line", "name": lines[0]["name"], "says": [], "lines": list(lines)}]}


BENCH = line("lift:bench-press", "Bench Press", [(1, 80), (4, 82), (8, 84), (12, 90)])
WEIGHT = line("weight", "Weight", [(1, 81), (12, 80)])
STOPPED = line("lift:squat", "Squat", [(1, 80), (2, 82), (3, None), (20, 84), (21, 85)], breaks=[{"after": 1, "says": "No figure for 17 days"}])
FOOD = line("food", "Food", [(1, 90), (2, None), (3, 95)], adds=True, low=0)


@pytest.fixture()
def draw(chromium):
    """draw(card) -> its frame. Fails when the page throws, says a fault, or asks for anything."""
    page, faults = chromium.new_page(viewport={"width": 358, "height": 1200}, reduced_motion="reduce", has_touch=True), []
    page.on("pageerror", lambda e: faults.append(str(e)))
    page.on("console", lambda m: faults.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: faults.append(r.url) if not r.url.startswith(("about:", "data:")) else None)
    sealed = cards.ANSWER_PAGE.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)

    def put(one=None, can=ALL, dims=None, **answer):
        page.evaluate(CHAT, [sealed, {"content": [], **answer, **({"_meta": {cards.KEY: one}} if one else {})}, can, dims])
        put.page = page
        return page.frames[-1]
    yield put
    page.close()
    assert faults == []


def said(frame):
    return frame.get_attribute("[role=slider]", "aria-valuetext")


def over_the_point(frame) -> str:
    """What stands over the point that is touched: its figure and its day."""
    return ", ".join(frame.eval_on_selector_all(".here tspan", "all => all.map(e => e.textContent)")).replace("\u00a0", " ")


def test_an_app_that_lets_a_card_ask_nothing_and_certain_days_have_no_buttons(draw):
    assert draw(card(BENCH), can={}).query_selector("button") is None
    assert draw(card(BENCH, ask=False)).query_selector("button") is None


def test_bars_have_no_dots(draw):
    assert draw(card(FOOD)).locator(".dots").count() == 0

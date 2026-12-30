"""The logging card drawn in Chromium, in a frame sealed as the MCP Apps standard seals one, with a stand-in chat app around it."""
import pytest

from app import cards

SEAL = ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "connect-src 'none'")
CHAT = """([html, params]) => new Promise(ok => {
  const f = document.createElement('iframe'); f.sandbox = 'allow-scripts'; f.style.cssText = 'width:100%;height:20px;border:0';
  const send = m => f.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
  addEventListener('message', ({ source, data: { id, method, params: p } }) => {
    if (source !== f.contentWindow) return;
    if (method === 'ui/initialize') send({ id, result: { hostContext: {} } });
    else if (method === 'ui/notifications/initialized') send({ method: 'ui/notifications/tool-result', params });
    else if (method === 'ui/notifications/size-changed') { f.style.height = p.height + 'px'; ok(p.height); }
  });
  f.srcdoc = html; document.body.replaceChildren(f);
})"""
BAD = "<img src=x onerror=\"document.title='run'\"><b>Curry</b> & rice"
FOOD = {"kind": "food_entry", "name": BAD, "figure": "700 kcal", "note": BAD, "when": "today",
        "dials": [{"name": "Calories", "unit": "kcal", "now": 1220, "add": 700, "of": 2000, "whole": "2,000 kcal", "left": "780",
                   "says": "kcal left", "parts": [[520, "Lunch", "520"], [700, "This dinner", "700"], [780, "Left today", "780"]]}],
        "foods": [[["Rice", "1 bowl", "520"]], [[BAD, "2 plates", "700"]], []]}
LIFT = {"kind": "lift_session", "name": "Back Squat", "figure": "3 × 5 at 100 kg", "when": "today",
        "sets": {"blocks": ["5", "5", "5"], "load": "100 kg", "says": ["Volume", "1,500 kg"]},
        "trail": {"says": "Estimated max", "reads": "since 1 Dec: 105 to 116.7 kg", "breaks": [], "passed": False,
                  "points": [["2026-12-01", 105, "1 Dec", "105 kg"], ["2026-12-08", 110, "8 Dec", "110 kg"],
                             ["2026-12-15", 113, "15 Dec, 1st", "113 kg"], ["2026-12-15", 116.7, "15 Dec", "116.7 kg"]]}}


@pytest.fixture()
def draw(chromium):
    """draw(card) -> its frame. Fails when the page throws, says a fault, or asks for anything."""
    page, faults = chromium.new_page(viewport={"width": 358, "height": 900}, reduced_motion="reduce"), []
    page.on("pageerror", lambda e: faults.append(str(e)))
    page.on("console", lambda m: faults.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: faults.append(r.url) if not r.url.startswith(("about:", "data:")) else None)

    def put(card=None, **answer):
        sealed = cards.PAGE.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{SEAL}">', 1)
        meta = {"_meta": {cards.KEY: card}} if card else {}
        put.height = page.evaluate(CHAT, [sealed, {"content": [], **answer, **meta}])
        put.page = page
        return page.frames[-1]
    yield put
    page.close()
    assert faults == []


DROP = {"says": "Set 3: 80 kg × 8, then 60 × 6, then 40 × 8", "parts": [["8", 80], ["6", 60], ["8", 40]]}
STEPS = """[...document.querySelectorAll('.steps i')].map(e => { const r = e.getBoundingClientRect(); return [r.height, r.bottom, r.left, r.right] })"""


def bench(*blocks, **more):
    return {"kind": "lift", "name": "Bench Press", "sets": {"blocks": list(blocks), "load": "up to 80 kg", "says": ["Estimated max", "100 kg"]}, **more}


BENCH_LINE = {"says": "Estimated max, since 7 Dec", "reads": "95 to 100 kg", "breaks": [], "points": [
    [0, .2, "7 Dec, estimated max", "95 kg"], [.5, .5, "14 Dec, estimated max", "97 kg"], [1, .9, "21 Dec, estimated max", "100 kg"]]}

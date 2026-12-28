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


def test_a_card_is_drawn_in_its_own_letters_and_asks_for_its_height(draw):
    frame = draw({"tiles": [LIFT], "lines": [{"mark": "new", "name": "Steps", "figure": "8,400"}]})
    assert frame.inner_text(".figure") == "3 × 5 at 100 kg".replace("0 kg", "0\u00a0kg") and frame.inner_text(".lines strong") == "8,400"
    assert frame.evaluate("document.fonts.size") == 2 and frame.evaluate(f"document.fonts.check('20px \"{cards.TALL}\"')")
    assert draw.height == frame.evaluate("Math.ceil(document.querySelector('.log').getBoundingClientRect().height)")


def test_what_a_person_typed_is_shown_as_typed(draw):
    frame = draw({"tiles": [FOOD], "lines": [{"mark": "new", "name": BAD, "words": BAD, "figure": BAD}]})
    frame.focus("[role=slider]")
    draw.page.keyboard.press("ArrowRight")
    draw.page.keyboard.press("ArrowRight")
    assert BAD in frame.inner_text(".bubble")
    draw.page.keyboard.press("Escape")
    assert frame.inner_text("h3") == BAD and frame.inner_text(".lines b") == BAD
    assert frame.query_selector("img") is None and frame.title() == "Spotter"


def test_red_is_for_what_is_over_a_goal_to_stay_under_and_for_nothing_else(draw):
    """The same on a dial and on a bar; a new best is gold."""
    red = """[...document.querySelectorAll('.log *')].filter(e => (e.localName !== 'path' ? getComputedStyle(e).backgroundColor
        : e.getAttribute('d') && getComputedStyle(e).stroke) === 'rgb(229, 73, 45)').length"""
    past = lambda under: {**FOOD["dials"][0], "now": 2300, "under": under, "parts": [[1600, "Lunch", "1,600"], [700, "This dinner", "700"], [0, "Over the goal", "300"]]}
    for many in (1, 4):
        for under, seen in ((True, 1), (False, 0)):
            frame = draw({"tiles": [{**FOOD, "dials": [past(True)][:many - 1] + [past(under)] * min(many, 3), "foods": []}], "lines": []})
            assert frame.evaluate(red) == (seen if many == 1 else 1 + 3 * seen), (many, under)
    assert draw({"tiles": [{**LIFT, "trail": {**LIFT["trail"], "passed": True}}], "lines": []}).evaluate(red) == 0


@pytest.mark.parametrize("card, last", [(FOOD, "Left today, 780 kcal"), (LIFT, "15 Dec, 116.7 kg")], ids=["a dial", "a line"])
def test_a_graph_answers_to_mouse_finger_and_keys(draw, card, last):
    frame = draw({"tiles": [card], "lines": []})
    said = lambda: frame.get_attribute("[role=slider]", "aria-valuetext")
    rest, box = said(), frame.query_selector("[role=slider]").bounding_box()
    middle = (box["x"] + box["width"] * .45, box["y"] + box["height"] * .6)
    frame.focus("[role=slider]")
    draw.page.keyboard.press("End")
    assert said() == last
    draw.page.keyboard.press("Escape")
    assert said() == rest
    draw.page.mouse.move(*middle)
    assert said() != rest
    draw.page.mouse.move(1, 1)
    assert said() == rest
    draw.page.mouse.click(*middle)  # a press keeps what it reads, and the same again lets it go
    draw.page.mouse.move(1, 1)
    assert said() != rest
    draw.page.mouse.click(*middle)
    draw.page.mouse.move(1, 1)
    assert said() == rest
    assert frame.evaluate("getComputedStyle(document.querySelector('[role=slider]')).touchAction") == "pan-y"


@pytest.mark.parametrize("answer, words", [
    ({"structuredContent": {"summary": "Weigh-in 80 kg on Mon 28 Dec. More."}}, "Logged Weigh-in 80 kg on Mon 28 Dec."),
    ({"structuredContent": {"error": "invalid"}, "isError": True}, "Not logged The chat says why."),
    ({}, "Logged")], ids=["a log", "a refusal", "nothing at all"])
def test_a_card_whose_figures_were_kept_back_is_1_plain_line(draw, answer, words):
    assert " ".join(draw(**answer).inner_text(".lines").split()) == words


@pytest.mark.parametrize("days, dotted", [(range(1, 29, 3), True), (range(1, 29), True), ([d / 3 for d in range(3, 85)], False)],
                         ids=["every third day", "every day", "too many"])
def test_each_point_of_a_line_is_a_dot_where_there_is_room(draw, days, dotted):
    stamps = [f"2026-11-{int(d):02}" for d in days]
    points = [[day, 80 + n % 3, day, f"{80 + n % 3} kg"] for n, day in enumerate(stamps)]
    frame = draw({"tiles": [{**LIFT, "trail": {**LIFT["trail"], "points": points, "breaks": []}}], "lines": []})
    seen = frame.eval_on_selector(".dots", "e => getComputedStyle(e).display !== 'none' && (e.getAttribute('d').match(/M/g) || []).length")
    assert seen == (len(points) if dotted else False)

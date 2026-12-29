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


def test_a_card_is_drawn_in_its_own_letters_and_asks_once_for_its_height(draw):
    frame = draw(card(BENCH))
    assert frame.inner_text(".big span") == "90 kg" and frame.inner_text(".when") == "12 Dec" and frame.inner_text(".big small") == "estimated max"
    assert frame.evaluate("document.fonts.size") == 1 and frame.evaluate(f"document.fonts.check('20px \"{cards.FONT}\"')")
    assert draw.page.evaluate("height") == frame.evaluate("Math.ceil(document.querySelector('.card').getBoundingClientRect().height)")


@pytest.mark.parametrize("one, first", [(BENCH, "80 kg, 1 Dec"), (FOOD, "90 kg, 1 Dec")], ids=["a line", "bars"])
def test_a_graph_answers_to_mouse_finger_and_keys(draw, one, first):
    frame = draw(card(one))
    rest, box = said(frame), frame.query_selector("[role=slider]").bounding_box()
    large = frame.inner_text(".top"), frame.inner_text(".big")
    left = (box["x"] + box["width"] * .16, box["y"] + box["height"] * .5)
    frame.focus("[role=slider]")
    draw.page.keyboard.press("Home")
    assert said(frame) == over_the_point(frame) == first and (frame.inner_text(".top"), frame.inner_text(".big")) == large  # the latest stays
    draw.page.keyboard.press("Escape")
    assert said(frame) == rest
    draw.page.mouse.move(*left)
    assert said(frame) == first
    draw.page.mouse.move(5, box["y"] + box["height"] + 300)
    assert said(frame) == rest
    draw.page.touchscreen.tap(*left)
    assert said(frame) == first
    draw.page.touchscreen.tap(*left)
    assert said(frame) == rest


def test_a_line_is_parted_at_a_break_and_says_so(draw):
    frame = draw(card(STOPPED))
    assert frame.get_attribute(".line", "d").count("M") == 2 and frame.inner_text(".gone") == "No figure for 17 days"
    assert draw(card(BENCH)).get_attribute(".line", "d").count("M") == 1


def test_a_small_wobble_stays_small(draw):
    frame = draw(card(line("weight", "Weight", [(1, 80), (2, 80.4), (3, 80), (4, 80.4)])))
    assert frame.evaluate("document.querySelector('.line').getBBox().height") < 8


def test_a_period_is_asked_for_by_the_answer_s_own_names(draw):
    frame, longer = draw(card(BENCH)), card(line("lift:bench-press", "Bench Press", [(1, 60), (12, 90)]), over="1y")
    draw.page.evaluate("r => { next = r }", {"structuredContent": {"summary": "Up 30 kg."}, "_meta": {cards.KEY: longer}})
    frame.click("[aria-label='1 year']")
    frame.wait_for_selector("[aria-label='1 year'][aria-pressed=true]")
    asked, told = draw.page.evaluate("heard")
    assert asked == {"name": "get_figures", "arguments": {"show": ["lift:bench-press"], "over": "1y"}}
    assert "It now shows: Bench Press. Up 30 kg." in told and "60" in frame.text_content(".chart")


def test_a_period_that_is_refused_leaves_the_card_as_it_was(draw):
    frame = draw(card(BENCH))
    frame.click("[aria-label='1 year']")
    frame.wait_for_selector(".sorry")
    assert frame.get_attribute("[aria-pressed=true]", "aria-label") == "12 weeks" and frame.inner_text(".big span") == "90 kg"


def test_a_part_is_taken_off_and_put_back(draw):
    frame = draw(card(BENCH, WEIGHT))
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: card(BENCH, FOOD)}})
    frame.click("text=Change")
    frame.wait_for_selector(".more button")
    assert frame.eval_on_selector_all(".more button", "all => all.map(b => b.textContent)") == ["Food"]
    frame.click("[aria-label='Take off Weight']")
    frame.wait_for_selector("section[data-show=weight]", state="detached")
    frame.click(".more button:text('Weight')")
    frame.wait_for_selector("section[data-show=weight]")
    assert [one for one in draw.page.evaluate("heard") if isinstance(one, dict)] == [
        {"name": "get_figures", "arguments": {"show": ["trends"]}}]


def test_an_app_that_lets_a_card_ask_nothing_and_certain_days_have_no_buttons(draw):
    assert draw(card(BENCH), can={}).query_selector("button") is None
    assert draw(card(BENCH, ask=False)).query_selector("button") is None


def test_with_little_room_a_graph_gives_way_to_its_figure(draw):
    one = card(BENCH, WEIGHT)
    assert len(draw(one).query_selector_all("svg.chart")) == 2
    frame = draw(one, dims={"maxHeight": 600})
    assert len(frame.query_selector_all("svg.chart")) == 1 and "80" in frame.inner_text(".number .big")
    assert draw.page.evaluate("height") <= 600


def test_what_a_person_typed_is_shown_as_typed_and_stays_inside(draw):
    one = copy.deepcopy(BENCH)
    one["name"] = one["note"] = BAD
    frame = draw(card(one))
    assert BAD in frame.inner_text("h3") and frame.inner_text(".went") == BAD
    assert frame.query_selector("img") is None and frame.title() == "Spotter"
    assert frame.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_with_no_figures_the_answer_s_first_sentence_stands_there(draw):
    assert draw(structuredContent={"summary": "No food logged yet. More."}).inner_text(".card") == "No food logged yet"
    assert "Not read" in draw(isError=True).inner_text(".card")


def test_a_line_of_averages_rests_on_the_latest_figure_and_gives_a_week_s_when_touched(draw):
    frame = draw(card(line("weight", "Weight", [(1, 81), (8, 80)], of="", by="Average of each week", latest=["79.4 kg", "12 Dec"])))
    assert frame.inner_text(".big") == "79.4 kg" and frame.inner_text(".when") == "12 Dec"
    assert said(frame) == "80 kg, 8 Dec"  # the line's last dot is a week's average, as on the pages
    assert frame.inner_text(".by") == "Average of each week"
    frame.focus("[role=slider]")
    frame.press("[role=slider]", "Home")
    assert said(frame) == over_the_point(frame) == "81 kg, 1 Dec" and frame.inner_text(".big") == "79.4 kg"


@pytest.mark.parametrize("days, dots", [((1, 4, 8, 12), 4), ((1, 2, 3, 30), 4), (range(1, 31), 0)], ids=["room", "3 close days", "a month of days"])
def test_each_point_of_a_line_is_a_dot_where_there_is_room(draw, days, dots):
    frame = draw(card(line("weight", "Weight", [(day, 80 + day % 3) for day in days])))
    assert len(re.findall("M", frame.get_attribute(".dots", "d") or "")) == dots


def test_bars_have_no_dots(draw):
    assert draw(card(FOOD)).locator(".dots").count() == 0

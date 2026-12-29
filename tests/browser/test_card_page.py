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
    assert frame.evaluate("document.fonts.size") == 1 and frame.evaluate(f"document.fonts.check('20px \"{cards.FONT}\"')")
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
    frame, graph = draw({"tiles": [card], "lines": []}), ".dials [role=slider], .trail[role=slider]"  # a lift's sets are read by hand too, over it
    said = lambda: frame.get_attribute(graph, "aria-valuetext")
    rest, box = said(), frame.query_selector(graph).bounding_box()
    middle = (box["x"] + box["width"] * .45, box["y"] + box["height"] * .6)
    frame.focus(graph)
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
    assert set(frame.eval_on_selector_all("[role=slider]", "all => all.map(e => getComputedStyle(e).touchAction)")) == {"pan-y"}


@pytest.mark.parametrize("answer, words", [
    ({"structuredContent": {"summary": "Weigh-in 80 kg on Mon 28 Dec. More."}}, "Logged Weigh-in 80 kg on Mon 28 Dec"),
    ({"structuredContent": {"error": "invalid"}, "isError": True}, "One try did not go in What went in has a card of its own"),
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


DROP = {"says": "Set 3: 80 kg × 8, then 60 × 6, then 40 × 8", "parts": [["8", 80], ["6", 60], ["8", 40]]}
STEPS = """[...document.querySelectorAll('.steps i')].map(e => { const r = e.getBoundingClientRect(); return [r.height, r.bottom, r.left, r.right] })"""


def bench(*blocks, **more):
    return {"kind": "lift", "name": "Bench Press", "sets": {"blocks": list(blocks), "load": "up to 80 kg", "says": ["Estimated max", "100 kg"]}, **more}


@pytest.mark.parametrize("many", [False, True], ids=["one lift", "2 lifts"])
def test_a_drop_set_is_one_block_that_steps_down_on_one_base_line(draw, many):
    one = bench("8", "8", DROP)
    tile = {"kind": "lift", "name": "2 lifts", "rows": [one, bench("5", "5")]} if many else {**one, "figure": "3 sets"}
    frame = draw({"tiles": [tile], "lines": []})
    assert frame.locator(".blocks").first.evaluate("e => e.children.length") == 3
    high, middle, low = frame.evaluate(STEPS)
    full = frame.evaluate("document.querySelector('.blocks .part > i').getBoundingClientRect().height")
    assert high[0] == full and middle[0] == pytest.approx(full * .75, abs=.5) and low[0] == pytest.approx(max(18, full / 2), abs=.5)
    assert high[1] == middle[1] == low[1] and high[3] == middle[2] and middle[3] == low[2]  # one base line, and no gap


@pytest.mark.parametrize("parts, same", [([["8", 80], ["3", 80]], True), ([["8", 0], ["4", 0]], True), ([["8", -20], ["4", -25]], False),
                                         ([["8", 0], ["4", -20]], False)], ids=["rest-pause", "no weight", "more help", "help after none"])
def test_a_part_is_as_high_as_its_weight(draw, parts, same):
    first, then = draw({"tiles": [bench({"says": "Set 1", "parts": parts}, figure="1 set")], "lines": []}).evaluate(STEPS)
    assert (first[0] == then[0]) == same and first[0] >= then[0] >= 18


@pytest.mark.parametrize("many", [False, True], ids=["one lift", "2 lifts"])
def test_a_drop_set_says_itself_when_touched_and_nothing_moves(draw, many):
    one = bench("8", "8", DROP)
    tile = {"kind": "lift", "name": "2 lifts", "rows": [bench("5"), one]} if many else {**one, "figure": "3 sets"}
    frame = draw({"tiles": [tile], "lines": []})
    said = lambda: frame.get_attribute("[role=slider]", "aria-valuetext")
    size = "JSON.stringify(document.querySelector('.log').getBoundingClientRect())"
    before, rest, box = frame.evaluate(size), said(), frame.query_selector(".steps").bounding_box()
    draw.page.mouse.move(box["x"] + box["width"] * .8, box["y"] + box["height"] * .9)
    assert DROP["says"] in said() and frame.inner_text(".tag") == DROP["says"] and frame.evaluate(size) == before
    draw.page.mouse.move(1, 1)
    assert said() == rest and not frame.is_visible(".tag")
    frame.focus("[role=slider]")
    draw.page.keyboard.press("End")
    assert DROP["says"] in said()
    draw.page.keyboard.press("ArrowLeft")
    assert "Estimated max" in said() and frame.is_visible(".tag") == (not many)  # of one lift, the sets' own words stand there too
    assert many or frame.inner_text(".tag") == "Estimated max 100 kg"


BENCH_LINE = {"says": "Estimated max, since 7 Dec", "reads": "95 to 100 kg", "breaks": [], "points": [
    [0, .2, "7 Dec, estimated max", "95 kg"], [.5, .5, "14 Dec, estimated max", "97 kg"], [1, .9, "21 Dec, estimated max", "100 kg"]]}


@pytest.mark.parametrize("many", [False, True], ids=["one thing", "2 things"])
def test_a_drop_set_stands_between_the_figure_and_the_words_and_is_touched_on_its_own(draw, many):
    tile = bench("8", "8", DROP, figure="3 sets", note="Up from 97 kg.", trail=BENCH_LINE)
    frame = draw({"tiles": [tile, bench("5", figure="1 set")] if many else [tile], "lines": []})

    def box(what):
        return frame.locator(what).first.bounding_box()
    figure, steps, note, line = order = [box(".figure"), box(".steps"), box(".note"), box(".graph")]
    assert all(over["y"] + over["height"] <= under["y"] for over, under in zip(order, order[1:]))
    size = "JSON.stringify(document.querySelector('.log').getBoundingClientRect())"
    before = frame.evaluate(size)
    draw.page.mouse.move(steps["x"] + steps["width"] * .8, steps["y"] + steps["height"] * .9)
    assert frame.locator(".tag:visible").inner_text() == DROP["says"] and frame.evaluate(size) == before
    draw.page.mouse.move(line["x"] + 2, line["y"] + line["height"] / 2)
    assert not frame.locator(".tag:visible").count() and "95 kg" in frame.locator(".here:visible").inner_text().replace("\xa0", " ").lower()
    assert frame.locator(".figure").first.inner_text() == "3 sets"  # the large figure stays

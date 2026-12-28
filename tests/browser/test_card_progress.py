"""The large figure on both cards is the latest and stays: a point that is touched says its own. Drawn in Chromium, in the sealed frames
of the 2 cards' own tests."""
from tests.browser import test_answer_page as answer, test_card_page as log
from tests.browser.test_answer_page import draw as draw_answer  # noqa: F401 - fixture
from tests.browser.test_card_page import draw as draw_log  # noqa: F401 - fixture

SETS = [{"when": "12 Dec", "figure": "72.5 kg", "text": "2 sets", "under": [[""], ["", "60 kg"]],
         "blocks": ["5", {"says": "Set 2", "parts": [["4", 72.5], ["8", 60]]}]}]


def test_a_touched_point_says_its_figure_and_the_large_one_stays(draw_answer):
    frame = draw_answer(answer.card(answer.BENCH))
    large = frame.inner_text(".big")
    assert large.startswith("90 kg") and frame.query_selector(".here") is None
    frame.focus("[role=slider]")
    draw_answer.page.keyboard.press("Home")
    assert "80 kg" in frame.text_content(".here") and "1 Dec" in frame.text_content(".here") and frame.inner_text(".big") == large


def test_the_same_on_the_logging_card(draw_log):
    frame = draw_log({"tiles": [{**log.LIFT, "figure": "100 kg"}], "lines": []})
    large = frame.inner_text(".figure")
    assert not frame.is_visible(".here")
    box = frame.query_selector(".trail").bounding_box()
    draw_log.page.mouse.move(box["x"] + 5, box["y"] + box["height"] / 2)
    assert "105" in frame.inner_text(".here") and frame.inner_text(".figure") == large


def test_the_answer_then_the_sets_then_the_graph(draw_answer):
    frame = draw_answer(answer.card({**answer.BENCH, "note": "Up 10 kg since 1 Dec", "best": True, "sets": SETS}))
    tops = [frame.query_selector(x).bounding_box()["y"] for x in (".big", ".went", ".sessions", "[role=slider]")]
    assert tops == sorted(tops) and frame.query_selector(".went .peak") is not None
    first, drop = frame.query_selector_all(".steps i")
    assert first.bounding_box()["height"] > drop.bounding_box()["height"] and frame.inner_text(".sessions em").replace("\u00a0", " ") == "60 kg"


def test_a_thing_with_no_line_has_no_graph(draw_answer):
    frame = draw_answer(answer.card({**answer.BENCH, "points": [], "latest": ["90 kg", "12 Dec"], "sets": SETS}))
    assert frame.query_selector("[role=slider]") is None and frame.inner_text(".big").startswith("90 kg")


def test_the_page_takes_the_chat_app_s_own_light_or_dark(draw_answer, draw_log):
    """Else a browser paints white behind it, which shows at the round corners."""
    for draw, one in ((draw_answer, answer.card(answer.BENCH)), (draw_log, {"tiles": [log.LIFT], "lines": []})):
        frame = draw(one)
        assert frame.evaluate("document.documentElement.style.colorScheme") == ""
        draw.page.evaluate("document.querySelector('iframe').contentWindow.postMessage({ jsonrpc: '2.0', "
                           "method: 'ui/notifications/host-context-changed', params: { theme: 'dark' } }, '*')")
        frame.wait_for_function("document.documentElement.style.colorScheme === 'dark'")

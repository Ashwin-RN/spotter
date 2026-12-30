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


def test_a_picked_colour_is_on_both_cards_and_no_choice_leaves_them(log, answer):
    assert log(meal()).evaluate(NAMES) == TODAY == answer(card(BENCH, WEIGHT)).evaluate(NAMES)
    assert log(meal(look=GREEN)).evaluate(NAMES) == GREEN["names"] == answer({**card(BENCH, WEIGHT), "look": GREEN}).evaluate(NAMES)
    frame = log({"tiles": [LIFT], "lines": [], "look": GREEN})
    assert frame.evaluate("getComputedStyle(document.querySelector('.line')).stroke") == "rgb(46, 194, 126)"


def test_a_colour_stays_while_the_card_asks_for_another_time(answer):
    frame = answer({**card(BENCH, WEIGHT), "look": GREEN})
    answer.page.evaluate("next => window.next = next", {"_meta": {cards.KEY: {**card(BENCH, WEIGHT, over="4w"), "look": GREEN}}})
    frame.get_by_role("button", name="4 weeks").click()
    frame.wait_for_selector("button[aria-label='4 weeks'][aria-pressed='true']")
    assert frame.evaluate(NAMES) == GREEN["names"]


@pytest.mark.parametrize("many", [1, 2, 3, 4])
def test_the_day_as_a_bar_has_no_dial(log, many):
    dials = [FOOD["dials"][0], *({**FOOD["dials"][0], "name": name, "unit": "g", "says": "g left"} for name in ("Protein", "Carbs", "Fat"))][:many]
    frame = log(meal(*dials, look={"chart": "bar"}))
    assert frame.locator(".dial").count() == 0 and frame.locator(".bar").count() == many
    assert log(meal(*dials)).locator(".dial").count() > 0


def test_past_a_goal_to_stay_under_is_told_by_stripes_in_every_look(log):
    for worn in ({}, {"look": GREEN}, {"look": {"names": look.names("#ff0000")}}):
        dash = log(meal(OVER, **worn)).evaluate("getComputedStyle(document.querySelector('.dial .past')).strokeDasharray")
        assert dash != "none"
        assert "gradient" in log(meal(OVER, **{"look": {**worn.get("look", {}), "chart": "bar"}})).evaluate("getComputedStyle(document.querySelector('.bar .past')).backgroundImage")


def test_an_example_is_2_cards_each_as_wide_as_a_card_alone(log):
    frame = log({"tiles": [{**FOOD, "foods": []}, LIFT], "lines": [], "apart": True, "look": GREEN})
    assert frame.locator(".tiles[data-n='1']").count() == 2 and frame.locator(".tile").count() == 2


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


def test_a_card_that_is_up_stays_when_cards_were_turned_off_since(answer):
    frame = answer({**card(BENCH, WEIGHT), "look": GREEN})
    answer.page.evaluate("next => window.next = next", {"_meta": {cards.KEY: {"nothing": True}}})
    frame.get_by_role("button", name="4 weeks").click()
    frame.wait_for_selector(".sorry")
    assert frame.locator(".bit").count() == 2

"""The card for a question's answer sends back the names it was given letter for letter, so a pass on one of them comes back whole
(app/services/by_name.py). In a real browser, inside a frame as a chat app has it. Synthetic data only."""
from app import cards
from app.services import by_name
from tests.browser.test_answer_page import FOOD, WEIGHT, card, draw  # noqa: F401 - the fixture

SHOW = [f"weight{by_name.PASS}weight~{'0f' * 32}"]


def test_a_tap_and_a_thing_added_send_the_pass_back_as_it_was(draw):  # noqa: F811
    held = card(WEIGHT) | {"ask": {"show": SHOW, "over": "12w"}}
    frame = draw(held)
    draw.page.evaluate("r => { next = r }", {"structuredContent": {"summary": "Up 1 kg."}, "_meta": {cards.KEY: held | {"ask": {"show": SHOW, "over": "1y"}}}})
    frame.click("[aria-label='1 year']")
    frame.wait_for_selector("[aria-label='1 year'][aria-pressed=true]")
    draw.page.evaluate("r => { next = r }", {"_meta": {cards.KEY: card(WEIGHT, FOOD)}})
    frame.click("text=Change")
    frame.click(".more button:text('Food')")
    frame.wait_for_selector("section[data-show=food]")
    asked = [one["arguments"] for one in draw.page.evaluate("heard") if isinstance(one, dict)]
    assert asked == [{"show": SHOW, "over": "1y"}, {"show": ["trends"]}, {"show": [*SHOW, "food"], "over": "1y"}]
    assert not any(by_name.PASS in one for one in draw.page.evaluate("heard") if isinstance(one, str))  # nor is the assistant told of it
    assert by_name.PASS.strip() not in frame.text_content("article")

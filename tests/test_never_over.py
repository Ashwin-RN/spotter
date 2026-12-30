"""A number to reach is never told as gone over: past it, it is reached. Only a limit has an "over" (Aims.least in
app/services/targets.py). Each place that writes a sentence of a day's food, for each of its 4 targets, both ways round. Synthetic data,
no network, the clock is frozen."""
import pytest

from tests.test_cards import call, chat, food  # noqa: F401 - fixtures
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_target_side import goal, today
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

GRAMS = ("protein", "carbs", "fat")
LEVEL = {"short": 80, "on it": 100, "past it": 130}


def ate(chat, thing, much):
    """A food with this much of 1 thing: what the chat says of it, what is worth saying, the page of the day, a question about it."""
    chat.send(**food(("Bread", much, {}) if thing == "food" else ("Bread", 300, {f"{thing}_g": much, "macros_estimated": False})))
    worth = " ".join(one if isinstance(one, str) else str(one) for one in chat.said.get("worth_saying") or ())
    asked = "today" if thing == "food" else f"{thing} today"
    return (chat.said["summary"], worth, today(chat), call(chat.client, chat.token, "get_figures", show=[asked])["summary"])


@pytest.mark.parametrize("thing", GRAMS)
@pytest.mark.parametrize("level", LEVEL)
def test_a_number_to_reach_is_left_and_then_reached(chat, thing, level):
    goal(chat, thing, target_value=100)
    said, worth, (page, stripes), asked = ate(chat, thing, LEVEL[level])
    if level == "short":
        assert "20 g left of the 100 g target." in said and f"20 g of {thing} left today." in worth and "20 g left" in page and "20 g left." in asked
    else:
        assert "the 100 g target is reached." in said and f"Your 100 g of {thing} is done today." in worth
        assert "Reached" in page and "target reached." in asked
    assert not stripes and not any(" over" in one for one in (said, worth, page, asked)), (said, worth, page, asked)


@pytest.mark.parametrize("thing", GRAMS)
@pytest.mark.parametrize("level", LEVEL)
def test_a_limit_is_left_and_then_over_and_never_reached(chat, thing, level):
    goal(chat, thing, high=100)
    said, worth, (page, stripes), asked = ate(chat, thing, LEVEL[level])
    if level == "past it":
        assert "30 g over the 100 g target." in said and f"30 g over your 100 g of {thing} today." in worth and "30 g over" in page and "30 g over." in asked
    else:
        left = f"{100 - LEVEL[level]} g"
        assert f"{left} left of the 100 g target." in said and f"{left} of {thing} left today." in worth and f"{left} left" in page and f"{left} left." in asked
    assert stripes is (level == "past it") and not any("reached" in one.lower() or " is done" in one for one in (said, worth, page, asked))


@pytest.mark.parametrize("sent, words", [({"low": 1000}, "reached"), ({"high": 1000}, "over"), ({"target_value": 1000}, "over")])
def test_calories_say_the_same_by_their_side(chat, sent, words):
    goal(chat, "food", **sent)
    said, worth, (page, stripes), asked = ate(chat, "food", 1300)
    assert ("reached" in said, "is done" in worth, "Reached" in page, "reached" in asked) == (words == "reached",) * 4
    assert all((" over" in one) is (words == "over") for one in (said, worth, page, asked)) and stripes is (words == "over")


@pytest.mark.parametrize("way", ["target_value", "high"])
@pytest.mark.parametrize("thing", GRAMS)
def test_what_an_assistant_is_told_is_left_goes_below_0_past_it_on_both_sides(chat, thing, way):
    goal(chat, thing, **{way: 100})
    ate(chat, thing, 130)
    day = call(chat.client, chat.token, "get_log")["days"][0]["food"]["macros"][thing]
    assert (day["g"], day["left_g"]) == (130, -30)

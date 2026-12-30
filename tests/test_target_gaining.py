"""Calories while a goal to gain weight is open: a target whose side nobody said is one to reach, from the day of the goal to the day it
ends, and each past day is told by the goal it had (goals.turns, Aims.unsaid in app/services/targets.py). And the 1 sentence a new goal
says of a target that was there. Synthetic data, no network, the clock is frozen."""
from datetime import timedelta

import pytest

from app.services import targets
from tests.test_cards import DAY, call, chat, food, weigh  # noqa: F401 - fixtures
from tests.test_one_read import note
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_target_side import AT, NUMBER, eaten, goal, held, later, side, today  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TURNED = "Your 2,000 kcal target was set before this goal. It now counts as 2,000 or {}. Does it still fit?"
SAID = "Your calorie target is 2,000 kcal {}, as you said. Does it still fit this goal?"


def weight(chat, target=None, **sent):
    """A goal of body weight set or changed, as an assistant sends it."""
    out = call(chat.client, chat.token, "set_goal", **({} if "goal_id" in sent else {"kind": "bodyweight"}),
               **({} if target is None else {"target_value": target}), **sent)
    assert "error" not in out, out
    return out


@pytest.fixture
def at_80(chat):
    chat.send(**weigh(80, n=3))
    goal(chat, "food", target_value=2000)
    return chat


# ================================================================ the rule

@pytest.mark.parametrize("sent, kept", [
    (None, "or less"), ({"target": 76}, "or less"), ({"target": 86}, "or more"),
    ({"aim": "hold", "low": 78}, "or less"), ({"aim": "hold", "high": 82}, "or less"), ({"aim": "between", "low": 78, "high": 82}, "or less")])
def test_only_a_goal_to_gain_turns_calories(at_80, sent, kept):
    """A goal that holds a weight goes no way: over 78 is no gain."""
    if sent:
        weight(at_80, **sent)
    assert side(at_80, "food") == kept


@pytest.mark.parametrize("target", [76, 86])
@pytest.mark.parametrize("thing", [thing for thing in targets.OF if thing != "food"])
def test_no_other_target_turns_with_a_goal(at_80, thing, target):
    goal(at_80, thing, target_value=NUMBER[thing])
    weight(at_80, target)
    assert side(at_80, thing) == targets.OF[thing].side


def test_the_newest_open_goal_says_which_way(at_80):
    weight(at_80, 76)
    gain = weight(at_80, 86)
    assert side(at_80, "food") == "or more"
    weight(at_80, goal_id=gain["id"], status="dropped")
    assert side(at_80, "food") == "or less"
    weight(at_80, 88)
    assert side(at_80, "food") == "or more"
    weight(at_80, 70)
    assert side(at_80, "food") == "or less"


def test_a_weigh_in_past_the_goal_turns_nothing(at_80):
    weight(at_80, 82)
    at_80.send(**weigh(84))
    assert side(at_80, "food") == "or more"


def test_a_goal_set_before_any_weigh_in_has_no_way_until_the_first(chat, later):
    goal(chat, "food", target_value=2000)
    weight(chat, 86)
    assert side(chat, "food") == "or less"
    later(2)
    chat.send(**weigh(80, n=-2))
    now = held(chat)
    assert [now.side("food", DAY + timedelta(days=n)) for n in range(3)] == ["or more"] * 3


@pytest.mark.parametrize("status", ["hit", "dropped"])
def test_a_goal_that_ends_leaves_the_days_it_was_open_and_turns_again_when_it_is_opened(at_80, later, status):
    def days(n):
        return [held(at_80).side("food", DAY + timedelta(days=day)) for day in range(n + 1)]

    def on(n, **sent):
        later(n)
        return weight(at_80, **sent)
    gain = weight(at_80, 86)
    on(2, goal_id=gain["id"], status=status)
    assert days(3) == ["or more"] * 2 + ["or less"] * 2
    on(4, goal_id=gain["id"], status="open")
    assert days(5) == ["or more"] * 2 + ["or less"] * 2 + ["or more"] * 2


def test_the_days_before_a_goal_keep_the_side_they_had(at_80, later):
    weight(at_80, 76)
    later(2)
    weight(at_80, 86)
    now, days = held(at_80), [DAY + timedelta(days=n) for n in range(4)]
    assert [now.side("food", day) for day in days] == ["or less"] * 2 + ["or more"] * 2
    assert now.of("food", days) == [(2000, DAY, "or less"), (2000, days[2], "or more")]
    assert now.earlier(DAY, days[3]) == [(DAY, days[1], {"sides": {"food": "or less"}})]
    assert now.met("food", {day: 1500 for day in days}) == (2, 4, 0)


# ================================================================ what they said themself comes first

@pytest.mark.parametrize("target", [76, 86])
@pytest.mark.parametrize("sent", AT)
def test_their_own_word_beats_a_goal_whichever_came_first(chat, sent, target):
    chat.send(**weigh(80, n=3))
    goal(chat, "food", **{sent: 2000})
    weight(chat, target)
    assert side(chat, "food") == AT[sent]
    goal(chat, "food", target_value=2000, direction="none")
    assert side(chat, "food") == {76: "or less", 86: "or more"}[target]
    goal(chat, "food", **{sent: 2000})
    assert side(chat, "food") == AT[sent]


def test_the_undo_of_a_word_gives_a_goal_its_say_again(at_80):
    weight(at_80, 86)
    given = goal(at_80, "food", high=2000)
    assert side(at_80, "food") == "or less"
    goal(at_80, "food", **{name: value for name, value in given["amount"]["undo"].items() if name != "amount_of"})
    assert side(at_80, "food") == "or more"


# ================================================================ each place that writes a sentence

def test_a_day_of_1500_and_of_3000_while_gaining(at_80):
    goal(at_80, "food", target_value=2800)
    weight(at_80, 86)
    assert eaten(at_80, "Bread", 1500)["Calories"] == ("1,500 kcal", "reach", "left", "1,300 kcal")
    assert "1,300 kcal left of the 2,800 kcal target." in at_80.said["summary"] and "1,300 kcal left" in today(at_80)[0]
    assert eaten(at_80, "Rice", 1300)["Calories"][1:3] == ("reach", "reached")  # on it is reached
    assert eaten(at_80, "Oats", 200)["Calories"][1:3] == ("reach", "reached") and at_80.said["summary"].endswith("The 2,800 kcal target is reached.")
    words, stripes = today(at_80)
    assert "Reached" in words and "over" not in words and not stripes
    assert any("Your 2,800 kcal is done today." in str(one) for one in at_80.said["worth_saying"])
    assert call(at_80.client, at_80.token, "get_figures", show=["today"])["summary"] == "3,000 kcal so far, target reached."
    assert call(at_80.client, at_80.token, "get_log")["days"][0]["food"]["target_side"] == "or more"


def test_setting_a_target_while_gaining_says_or_more(at_80):
    weight(at_80, 86)
    assert goal(at_80, "food", target_value=2800)["saved"] == "Saved: 2,800 kcal a day or more, from Thu 17 Dec. It was 2,000 kcal."


def test_the_count_of_days_says_both_sides_with_their_days(at_80, later):
    weight(at_80, 76)
    at_80.send(**food(("Bread", 1500, {})))
    later(2)
    weight(at_80, 86)
    at_80.send(**food(("Rice", 1500, {}), n=-2))
    later(3)
    said = str(call(at_80.client, at_80.token, "get_figures", show=["food"], over="4w")["results"])
    assert "2,000 kcal or less from 17 Dec, then 2,000 kcal or more from 19 Dec" in said, said


# ================================================================ the sentence of a new goal

@pytest.mark.parametrize("first, dropped", [(None, False), (76, False), (76, True)])
def test_a_goal_to_gain_asks_whether_the_old_target_still_fits_once(at_80, first, dropped):
    if first:
        before = weight(at_80, first)
        assert before.get("offer") != TURNED.format("more")
        if dropped:
            weight(at_80, goal_id=before["id"], status="dropped")
    gain = weight(at_80, 86)
    assert gain["offer"] == TURNED.format("more")
    for sent in ({"target": 86}, {"goal_id": gain["id"], "target_date": "2027-06-30"}, {"target": 88}, {"aim": "hold", "low": 78}):
        assert "target was set before" not in (weight(at_80, **sent).get("offer") or ""), sent


def test_a_goal_to_lose_over_one_to_gain_asks_too(at_80):
    weight(at_80, 86)
    assert weight(at_80, 76)["offer"] == TURNED.format("less")


def test_a_goal_that_turns_nothing_says_nothing(at_80):
    assert "Does it still fit" not in (weight(at_80, 76).get("offer") or "")
    lift = call(at_80.client, at_80.token, "set_goal", kind="lift", exercise="Bench Press", target_value=100)
    assert "error" not in lift and "Does it still fit" not in (lift.get("offer") or "")


@pytest.mark.parametrize("sent, target", [("high", 86), ("low", 76)])
def test_a_goal_against_what_they_said_asks_and_changes_nothing(chat, sent, target):
    chat.send(**weigh(80, n=3))
    goal(chat, "food", **{sent: 2000})
    assert weight(chat, target)["offer"] == SAID.format(AT[sent])
    assert side(chat, "food") == AT[sent]


@pytest.mark.parametrize("sent, target", [("low", 86), ("high", 76)])
def test_a_goal_that_agrees_with_what_they_said_asks_nothing(chat, sent, target):
    chat.send(**weigh(80, n=3))
    goal(chat, "food", **{sent: 2000})
    assert "Does it still fit" not in (weight(chat, target).get("offer") or "")


@pytest.mark.parametrize("things", [(), ("protein",)])
def test_with_no_calorie_target_there_is_nothing_to_ask(chat, things):
    chat.send(**weigh(80, n=3))
    for thing in things:
        goal(chat, thing, target_value=NUMBER[thing])
    assert "Does it still fit" not in (weight(chat, 86).get("offer") or "")


def test_who_wants_no_calories_brought_up_is_not_asked(at_80):
    note(at_80.uid, "Never bring up calories", "limit", ["food"], days=30, unsaid=["calories"])
    assert "kcal" not in str(weight(at_80, 86).get("offer")) and side(at_80, "food") == "or more"

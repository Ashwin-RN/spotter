"""The side of a target: a number to reach or one to stay under is what the person said, else what the thing is by itself, and each past
day keeps the side it had (app/services/targets.py, Aims.side). Through the functions an assistant has, and in each place that writes a
sentence of it. Synthetic data, no network, the clock is frozen."""
import csv
import io
import json
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app import db, services, users
from app.models import User
from app.services import plan_cards, review, targets
from tests import signed_in
from tests.card_shape import faults
from tests.test_cards import DAY, call, chat, food  # noqa: F401 - fixtures
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import csrf_of, seam, web_client  # noqa: F401 - fixtures

NUMBER = {"food": 2000, "protein": 100, "carbs": 30, "fat": 60, "workouts": 3, "cardio": 100, "steps": 8000, "sleep": 8, "water": 1500}
AT = {"high": "or less", "low": "or more"}
OTHER = {"or less": "or more", "or more": "or less"}
SENT_AS = {side: name for name, side in AT.items()}


def goal(chat, thing, **sent):
    out = call(chat.client, chat.token, "set_goal", amount_of=thing, **sent)
    assert "error" not in out, out
    return out


def refused(chat, **sent):
    out = call(chat.client, chat.token, "set_goal", **sent)
    return out["error"], out["message"], out["fix"]


def held(chat):
    with db.new_session() as s:
        user = s.get(User, chat.uid)
        return targets.held(s, user, users.today_for(user))


def side(chat, thing):
    return held(chat).side(thing)


def number(chat, thing):
    return held(chat).aim(thing)


def eaten(chat, what, kcal=400, **grams):
    """The rows of the card of a food, {name: (its words, side, how it stands, what is left)}. Its grams are the person's own."""
    card = chat.send(**food((what, kcal, {"macros_estimated": False, **grams} if grams else {})))["card"]
    assert not faults(json.loads(json.dumps(card)), DAY)
    return {row["name"]: (row["day"]["words"], row["side"], row["stands"], row["left"]["words"])
            for part in card["parts"] for row in part["picture"]["rows"] if row.get("target")}


def today(chat):
    page = chat.client.get("/today", follow_redirects=True).text
    return next(signed_in.text(signed_in.panel(page, name)) for name in signed_in.panels(page) if name.startswith("Eaten today")), re.search(r'class="(arc )?over"', page) is not None


@pytest.fixture
def later(chat):
    """later(n): the clock n days after the day everything begins."""
    began = chat.clock[0]

    def move(n):
        chat.clock[0] = began + timedelta(days=n)
    return move


def test_every_target_has_a_number_here():
    assert NUMBER.keys() == targets.OF.keys()


# ================================================================ the word is kept, and comes back

@pytest.mark.parametrize("thing", targets.OF)
def test_with_nothing_said_a_target_goes_as_the_thing_does_by_itself(chat, thing):
    out = goal(chat, thing, target_value=NUMBER[thing])
    assert side(chat, thing) == targets.OF[thing].side and out["saved"].split(", from ")[0].endswith(targets.OF[thing].side)
    assert not held(chat).on(DAY).other(thing)


@pytest.mark.parametrize("sent", AT)
@pytest.mark.parametrize("thing", targets.OF)
def test_at_most_and_at_least_are_kept_for_each_of_them(chat, thing, sent):
    out = goal(chat, thing, **{sent: NUMBER[thing]})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing], AT[sent]) and out["amount"]["says"].endswith(AT[sent])


@pytest.mark.parametrize("thing", targets.OF)
def test_a_word_comes_back_by_its_undo(chat, thing):
    """A word given, a word turned, and a target taken away: 1 call each, with the number and the word as they were."""
    own = targets.OF[thing].side
    goal(chat, thing, target_value=NUMBER[thing])
    given = goal(chat, thing, **{SENT_AS[OTHER[own]]: NUMBER[thing]})
    assert side(chat, thing) == OTHER[own]
    turned = goal(chat, thing, **{SENT_AS[own]: NUMBER[thing] + 1})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing] + 1, own)
    goal(chat, thing, **{name: value for name, value in turned["amount"]["undo"].items() if name != "amount_of"})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing], OTHER[own])
    away = goal(chat, thing, status="dropped")
    assert number(chat, thing) is None
    goal(chat, thing, **{name: value for name, value in away["amount"]["undo"].items() if name != "amount_of"})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing], OTHER[own])
    goal(chat, thing, **{name: value for name, value in given["amount"]["undo"].items() if name != "amount_of"})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing], own)


@pytest.mark.parametrize("thing", targets.OF)
def test_a_number_alone_keeps_the_word_and_a_target_taken_away_ends_it(chat, thing):
    turned = OTHER[targets.OF[thing].side]
    goal(chat, thing, **{SENT_AS[turned]: NUMBER[thing]})
    goal(chat, thing, target_value=NUMBER[thing] + 1)
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing] + 1, turned)
    goal(chat, thing, target_value=NUMBER[thing], direction="none")
    assert side(chat, thing) == targets.OF[thing].side
    goal(chat, thing, **{SENT_AS[turned]: NUMBER[thing]})
    goal(chat, thing, status="dropped")
    goal(chat, thing, target_value=NUMBER[thing])
    assert side(chat, thing) == targets.OF[thing].side


@pytest.mark.parametrize("thing", [thing for thing, one in targets.OF.items() if not one.measured])
def test_a_new_number_in_the_settings_keeps_the_word(chat, thing):
    turned = OTHER[targets.OF[thing].side]
    goal(chat, thing, **{SENT_AS[turned]: NUMBER[thing]})
    chat.settings(**{targets.OF[thing].column: NUMBER[thing] + 1})
    assert (number(chat, thing), side(chat, thing)) == (NUMBER[thing] + 1, turned)
    chat.settings(**{targets.OF[thing].column: None})
    chat.settings(**{targets.OF[thing].column: NUMBER[thing]})
    assert side(chat, thing) == targets.OF[thing].side


def test_the_form_on_the_page_keeps_the_word(chat):
    goal(chat, "carbs", high=30)
    typed = {name: "" for name in targets.TARGETS} | {"carbs_target_g": "40", "csrf_token": csrf_of(chat.client)}
    chat.client.post("/settings/targets", data=typed)
    assert (number(chat, "carbs"), side(chat, "carbs")) == (40, "or less")


def test_steps_put_back_as_a_goal_have_their_side_again(chat):
    first = goal(chat, "steps", target_value=8000)
    second = goal(chat, "steps", high=9000)
    services.restore_entry(chat.uid, "goal", first["id"], "claude", undo_edit=True, revision=second["amount"]["revision"])
    assert (number(chat, "steps"), side(chat, "steps")) == (8000, "or more")


# ================================================================ how it is said, and what is refused

def test_saving_says_the_side_and_what_it_was(chat):
    first = goal(chat, "carbs", target_value=30)
    assert first["saved"] == "Saved: 30 g of carbs a day or more, from Thu 17 Dec."
    out = goal(chat, "carbs", high=30)
    assert out["saved"] == "Saved: 30 g of carbs a day or less, from Thu 17 Dec. It was 30 g or more."
    assert goal(chat, "carbs", high=30)["saved"] == "Set already: 30 g of carbs a day or less."
    assert goal(chat, "carbs", target_value=40)["saved"] == "Saved: 40 g of carbs a day or less, from Thu 17 Dec. It was 30 g."
    assert goal(chat, "carbs", status="dropped")["saved"] == "Taken away: 40 g of carbs a day or less. The days it held for keep it."


def test_the_card_of_a_goal_says_the_side_it_had_before(chat):
    goal(chat, "carbs", target_value=30)
    [part] = plan_cards.of(chat.uid, "set_goal", goal(chat, "carbs", high=30), None)["card"]["parts"]
    assert part["answer"]["words"] == "30 g of carbs a day or less" and [one["words"] for one in part["compared"]] == ["30 g or more before"]
    [part] = plan_cards.of(chat.uid, "set_goal", goal(chat, "carbs", target_value=40), None)["card"]["parts"]
    assert [one["words"] for one in part["compared"]] == ["30 g before"]


@pytest.mark.parametrize("sent", [{"high": 30, "direction": "up"}, {"low": 30, "direction": "down"}, {"high": 30, "direction": "none"},
                                  {"target_value": 30, "direction": "sideways"}])
def test_a_number_against_its_direction_is_refused(chat, sent):
    assert refused(chat, amount_of="carbs", **sent) == (
        "invalid_field", "direction of an amount is up, down or none.",
        "At least so much: up. At most so much: down. To take back which: none.")
    assert number(chat, "carbs") is None


@pytest.mark.parametrize("sent", [{"low": 20, "high": 30}, {"target_value": 25, "high": 30}, {"target_value": 25, "low": 20, "high": 30}])
def test_an_amount_has_1_number(chat, sent):
    assert refused(chat, amount_of="carbs", **sent) == (
        "invalid_field", "An amount has one number.",
        "At least so much: send low alone. At most so much: send high alone. Neither said: send target_value.")


@pytest.mark.parametrize("sent, kept", [({"high": 30, "direction": "down"}, "or less"), ({"low": 30, "direction": "up"}, "or more"),
                                        ({"target_value": 30, "direction": "down"}, "or less"), ({"high": "30"}, "or less")])
def test_the_same_said_twice_or_by_its_direction_is_taken(chat, sent, kept):
    goal(chat, "carbs", **sent)
    assert (number(chat, "carbs"), side(chat, "carbs")) == (30, kept)


def test_a_kind_named_as_the_short_list_sends_it_has_its_side(chat):
    out = call(chat.client, chat.token, "set_goal", kind="carbs", high=30)
    assert out["amount"]["says"] == "30 g of carbs a day or less" and side(chat, "carbs") == "or less"


# ================================================================ each place that writes a sentence

def test_at_most_30_g_of_carbs_at_20_at_30_and_at_50(chat):
    goal(chat, "carbs", high=30)
    assert eaten(chat, "Bread", carbs_g=20)["Carbs"] == ("20 g", "under", "left", "10 g") and "10 g left of the 30 g target" in chat.said["summary"]
    assert "10 g left" in today(chat)[0] and not today(chat)[1]
    assert eaten(chat, "Rice", carbs_g=10)["Carbs"][1:] == ("under", "left", "0 g")
    assert eaten(chat, "Oats", carbs_g=20)["Carbs"] == ("50 g", "under", "over", "20 g") and "20 g over the 30 g target" in chat.said["summary"]
    words, stripes = today(chat)
    assert "20 g over" in words and stripes
    assert any("20 g over your 30 g of carbs today." in str(one) for one in chat.said["worth_saying"])
    said = call(chat.client, chat.token, "get_figures", show=["carbs today"])["summary"]
    assert "20 g over" in said and "reached" not in said


def test_at_least_2800_kcal_with_no_goal_of_weight(chat):
    goal(chat, "food", low=2800)
    assert eaten(chat, "Bread", 1500)["Calories"] == ("1,500 kcal", "reach", "left", "1,300 kcal")
    assert "1,300 kcal left of the 2,800 kcal target." in chat.said["summary"] and "1,300 kcal left" in today(chat)[0]
    assert eaten(chat, "Rice", 1500)["Calories"][1:3] == ("reach", "reached") and chat.said["summary"].endswith("The 2,800 kcal target is reached.")
    words, stripes = today(chat)
    assert "Reached" in words and "over" not in words and not stripes
    assert any("Your 2,800 kcal is done today." in str(one) for one in chat.said["worth_saying"])
    said = call(chat.client, chat.token, "get_figures", show=["today"])["summary"]
    assert "3,000 kcal so far, target reached." in said and "over" not in said


def test_the_dial_of_a_target_to_reach_has_no_stripes(chat):
    call(chat.client, chat.token, "set_look", chart="dial", keep=True)
    goal(chat, "food", low=2800)
    eaten(chat, "Bread", 3000)
    words, stripes = today(chat)
    assert "Reached" in words and not stripes
    goal(chat, "food", high=2800)
    words, stripes = today(chat)
    assert "kcal over" in words and stripes


@pytest.mark.parametrize("ml, said", [(1000, "1,500 ml of water a day or less: 1,000 ml so far, 500 ml left."),
                                      (1500, "1,500 ml of water a day or less: 1,500 ml so far, 0 ml left."),
                                      (1700, "1,500 ml of water a day or less: 1,700 ml so far, 200 ml over.")])
def test_a_limit_on_water_says_what_is_left_and_what_is_over(chat, ml, said):
    goal(chat, "water", high=1500)
    chat.send(kind="measurement", details={"kind": "water_ml", "value": ml})
    assert call(chat.client, chat.token, "get_log")["standing"]["amounts"] == [said]


def test_an_assistant_is_told_the_side_only_where_it_is_not_the_usual_one(chat):
    goal(chat, "carbs", high=30)
    goal(chat, "protein", low=100)
    goal(chat, "food", low=2800)
    chat.send(**food(("Bread", 500, {"carbs_g": 20, "protein_g": 10})))
    day = call(chat.client, chat.token, "get_log")["days"][0]["food"]
    assert day["target_side"] == "or more" and day["macros"]["carbs"]["target_side"] == "or less"
    assert not day["macros"]["protein"].get("target_side")


def test_goals_lists_each_target_with_its_side_where_it_is_not_the_usual_one(chat):
    goal(chat, "carbs", high=30)
    goal(chat, "protein", target_value=100)
    goal(chat, "workouts", high=1)
    for n in (0, 1, 2):
        chat.send(**chat.lifts("Bench Press", 60, n=n))
    page = chat.client.get("/goals", follow_redirects=True).text
    daily, week = (signed_in.text(signed_in.panel(page, name)) for name in ("Daily targets", "Last 7 days"))
    assert "30 g or less" in daily and "100 g" in daily and "100 g or more" not in daily
    assert "2 over" in week


# ================================================================ a past day keeps the side it had

@pytest.mark.parametrize("thing", ["carbs", "water", "workouts"])
def test_a_word_given_4_days_later_leaves_the_4_days_as_they_were(chat, later, thing):
    goal(chat, thing, target_value=NUMBER[thing])
    later(4)
    goal(chat, thing, high=NUMBER[thing])
    now, days = held(chat), [DAY + timedelta(days=n) for n in range(5)]
    assert [now.side(thing, day) for day in days] == ["or more"] * 4 + ["or less"]
    assert now.of(thing, days) == [(NUMBER[thing], DAY, "or more"), (NUMBER[thing], days[4], "or less")]
    assert now.earlier(DAY, days[4]) == [(DAY, days[3], {"sides": {thing: "or more"}})]
    assert now.met(thing, {day: NUMBER[thing] + 1 for day in days}) == (4, 5, 0)


def test_a_past_day_is_told_by_the_side_it_had(chat, later):
    goal(chat, "carbs", target_value=30)
    chat.send(**food(("Bread", 200, {"carbs_g": 50})))
    later(4)
    goal(chat, "carbs", high=30)
    out = call(chat.client, chat.token, "get_log", date=DAY.isoformat())
    assert not out["days"][0]["food"]["macros"]["carbs"].get("target_side")
    ate = call(chat.client, chat.token, "get_data", area="food", from_date=DAY.isoformat())
    assert ate["earlier_targets"][0]["sides"] == {"carbs": "or more"}


def test_a_question_says_both_sides_with_their_days(chat, later):
    goal(chat, "carbs", target_value=30)
    chat.send(**food(("Bread", 200, {"carbs_g": 50})))
    later(4)
    goal(chat, "carbs", high=30)
    chat.send(**food(("Rice", 200, {"carbs_g": 20}), n=-4))
    later(5)
    said = str(call(chat.client, chat.token, "get_figures", show=["carbs"], over="4w")["results"])
    assert "30 g or more from 17 Dec, then 30 g or less from 21 Dec" in said


def test_the_same_day_turned_twice_has_the_last_word(chat):
    for sent in ({"high": 30}, {"low": 30}, {"high": 30}):
        goal(chat, "carbs", **sent)
    assert held(chat).of("carbs", [DAY]) == [(30, DAY, "or less")]


def test_a_day_that_goes_back_with_the_time_zone_takes_the_word_along(chat, later):
    goal(chat, "carbs", target_value=30)
    later(1)
    goal(chat, "carbs", high=30)
    later(0)
    goal(chat, "carbs", target_value=40)
    assert (number(chat, "carbs"), side(chat, "carbs")) == (40, "or less")
    with db.new_session() as s:
        assert [row.from_date for row in targets._rows(s, chat.uid) if row.from_date] == [DAY]


def test_a_week_in_which_the_side_turned_is_not_judged(chat, later):
    goal(chat, "workouts", target_value=1)
    later(10)
    whole = [DAY + timedelta(days=n) for n in range(1, 8)]
    assert review._aim_through(held(chat), "workouts", whole[0], whole[-1]) == 1
    later(4)
    goal(chat, "workouts", high=1)
    later(10)
    assert review._aim_through(held(chat), "workouts", whole[0], whole[-1]) is None


@pytest.mark.parametrize("now, ahead", [(1, "This week: 1 so far, 0 left."), (3, "This week: 3 so far, 2 over.")])
def test_the_review_of_a_limit_passed_last_week_and_this_one_says_how_far_over(chat, later, now, ahead):
    """A week that is still inside the limit does not hide the last one: it is said with what is left."""
    goal(chat, "workouts", high=1)
    later(14)
    with db.new_session() as s:
        user = s.get(User, chat.uid)
        day = users.today_for(user)
        monday = day - timedelta(days=day.weekday())
        done = {monday - timedelta(days=n): Decimal(1) for n in (1, 3, 5)} | {monday + timedelta(days=n): Decimal(1) for n in range(now)}
        miss = review._last_week(s, user, day, {"workouts": done}, held(chat), "workouts")
    assert miss is None if ahead is None else ahead in miss


def test_the_download_has_the_word_beside_its_number(chat):
    goal(chat, "carbs", target_value=30)
    goal(chat, "carbs", high=30)
    goal(chat, "food", target_value=2000)
    files = services.export_data(chat.uid)["files"]
    rows = list(csv.DictReader(io.StringIO(files["target_changes.csv"].lstrip("\ufeff"))))
    assert [(row["target"], row["value"], row["direction"]) for row in rows if row["from_date"]] == [
        ("carbs_target_g", "30", "down"), ("calorie_target_kcal", "2000", "")]
    assert "direction is down for" in files["README.txt"]


def test_the_amounts_of_a_question_about_goals_say_their_side(chat):
    goal(chat, "carbs", high=30)
    said = str(call(chat.client, chat.token, "get_figures", show=["goals"])["results"])
    assert "30 g of carbs a day or less" in said


def test_whose_side_it_is_is_asked_in_1_place():
    """Outside of targets.py, where Aims.side answers it, nobody else reads what a thing is by itself."""
    found = {file.name for file in Path(services.__file__).parent.glob("*.py") if ".OF[" in (text := file.read_text(encoding="utf-8")) and "].side" in text}
    assert found == {"filing.py", "food.py"}  # filing: what undoes a word. food: a day read back from an answer

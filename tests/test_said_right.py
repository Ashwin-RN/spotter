"""What a number is said with: a food that was corrected says what it is now, the one line of a day has its food, an average in
grams has 1 decimal, and a size that is under the least that counts never reads as the same number."""

from datetime import timedelta

import pytest

from app import chance, db, formatting, metrics, rules, services
from app.services import compare, goals, page_reads
from tests.test_cards import chat, run  # noqa: F401 - a fixture
from tests.test_how_it_went import asked
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def eat(uid, day=None, **food):
    entry = {"description": "Dal", "kcal": 300, **food}
    return ok(services.log_food(uid, {"entries": [entry], **({"date": day.isoformat()} if day else {})}, "claude"))


@pytest.fixture
def uid(make_user):
    return make_user(time_zone="UTC").id


@pytest.fixture
def today():
    return db.utcnow().date()


# ---------------------------------------------------------------- a correction

def test_a_food_whose_calories_were_corrected_says_both_numbers(uid):
    one = eat(uid)["ids"][0]
    out = ok(services.edit_entry(uid, "food_entry", one, {"kcal": 250, "revision": 1}, "claude"))
    assert "calories from 300 kcal to 250 kcal" in out["summary"]


# ---------------------------------------------------------------- the one line of a day

def test_the_one_line_of_a_day_has_its_food_and_how_much_of_it_is_a_guess(uid, today):
    eat(uid)
    eat(uid, description="Rice", kcal=1200, estimated=True, portion="a bowl")
    eat(uid, today - timedelta(days=1), kcal=900)
    now, before, none = services.get_log(uid, days=3)["days"]
    assert now["summary"] == "Day total 1,500 kcal, 1,200 kcal of it estimated."
    assert before["summary"] == "Day total 900 kcal." and none["summary"] == ""


def test_the_food_of_a_day_stands_after_what_was_done(uid):
    eat(uid)
    ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))
    assert services.get_log(uid)["days"][0]["summary"] == "Weigh-in 80 kg. Day total 300 kcal."


# ---------------------------------------------------------------- an average in grams

def test_an_average_in_grams_has_1_decimal(uid, today):
    for n, grams in enumerate((100.3, 101.5, 104.8)):
        eat(uid, today - timedelta(days=n), protein_g=grams)
    out = ok(services.get_data(uid, {"area": "food", "totals": {"protein_g": ["avg"]}}))
    assert out["totals"]["values"] == [102.2]
    assert compare.quantity("protein", True) == "grams_avg" and compare.quantity("protein") == "grams"
    assert formatting.show(102.18, "grams_avg") == "102.2 g" and formatting.show(102, "grams_avg") == "102 g"


# ---------------------------------------------------------------- a size under the least that counts

class Moment:
    """The two things _slight_words asks of a page's moment, in kg."""

    def plotted(self, value, quantity):
        return formatting.shown_number(float(value), quantity)

    def apart(self, one, other, quantity):
        return self.plotted(one, quantity) - self.plotted(other, quantity)


@pytest.mark.parametrize("small, words", [
    (3.36, "a clear difference, but a small one: 3.4 kg. It counts when it is over 3.4 kg."),
    (4.1, "a clear difference, but a small one: 3.4 kg, under the 4.1 kg that counts.")])
def test_a_size_that_prints_as_the_least_that_counts_is_said_with_what_would_count(small, words):
    def figure(value):
        return formatting.show(float(value), "bodyweight_derived")
    slight = chance.Slight(3.4, "shown")
    said = page_reads._slight_words(Moment(), slight, 83.4, 80, small, figure, "bodyweight_derived")
    assert said.startswith(words), said


def test_an_average_of_minutes_has_1_decimal_and_one_run_keeps_its_seconds(uid, today):
    for n, minutes in enumerate((41 + 20 / 60, 30, 30.25)):
        ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": minutes, "date": (today - timedelta(days=n)).isoformat()},
                               "claude"))
    out = ok(services.get_data(uid, {"area": "cardio", "totals": {"minutes": ["avg", "max"]}}))
    assert out["totals"]["values"] == [33.9, 41.33]


def test_a_run_of_the_very_time_of_its_goal_is_at_the_goal(uid, today):
    end = (today + timedelta(days=90)).isoformat()
    goal = ok(services.set_goal(uid, {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 25.01,
                                      "start_value": 30, "target_date": end}, "claude"))["goal"]
    ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 25.01, "distance_km": 5, "date": today.isoformat()}, "claude"))
    [held] = [g for g in services.goal_charts(uid)["goals"] if g["goal_id"] == goal["id"]]
    assert held["status"] == "reached", held


@pytest.mark.parametrize("sent, held", [(25.042, 25.05), (301 / 60, 5.02), (27.25, 27.25)])
def test_a_goal_s_time_is_the_second_that_a_session_of_it_is(sent, held):
    got, refused = goals._value(sent, "target_value", goals.KINDS["cardio_best"], None, 5.01)
    assert refused is None and got == held and formatting.show(got, "goal_time") == formatting.show(rules.kept_minutes(sent), "goal_time")


def test_a_pace_of_a_half_second_rounds_up_as_every_number_does():
    assert metrics.pace(2, rules.kept_minutes(10 + 5 / 60)) == "5:03"


@pytest.mark.parametrize("km, least, most", [(5, 5, 600), (5.01, 5.02, 600), (0.123, 1, 73.8)])
def test_a_goal_s_time_takes_every_second_a_session_does(km, least, most):
    assert goals.time_limits(km) == (least, most)


# ---------------------------------------------------------------- one change for bars

@pytest.mark.parametrize("before, after, change", [(20, 40, "up 40 min a week"), (40, 20, "down 55 min a week"),
                                                   (30, 30, "down 7.5 min a week")])
def test_what_is_added_up_has_one_change_and_no_other_beside_it(chat, before, after, change):
    """The first and the last week drawn have 2 runs each of the same length. The 4 weeks before them had 10 runs, 2.5 a week,
    and these 12 have 27, 2.25 a week."""
    for n in range(111, 0, -3):
        chat.send(**run(5, before if n >= 84 else after, n=n))
    said, note, _ = asked(chat, "run")
    assert said.count(" since ") == 1 and said.startswith(f"Running: {change} since the weeks of "), said
    assert note.startswith(f"{change[0].upper()}{change[1:]} since the weeks of ") and note.rpartition(" since ")[2] in said

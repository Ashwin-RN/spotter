"""A week's target that was missed, the first workout of a week, the days of a card and the words Spotter makes itself. Every name and
figure is made up. No network; in-process clients only."""
import json
from datetime import date, timedelta

import pytest

from app.fitness_store import FoodLog
from app.services import cards, read_cards
from app.services import log as log_reads
from tests.test_a_pill_on_a_card import taken
from tests.test_cards import ago, chat, food, run, texts  # noqa: F401 - chat is a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_review import keep
from tests.test_setup_review_fixes import summary
from tests.test_taken import every
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

CLIMB = {"kind": "climb", "details": {"scale": "french", "grade": "6a", "completed": True}}


def quell(n: int) -> dict:
    return taken("Quell", 1, form=None, n=n)


# ---------------------------------------------------------------- a target of a week

@pytest.mark.parametrize("name, asked, entry, last, this, said", [
    ("Quell", {"high": "3 times a week"}, quell, 5, 0, None), ("Quell", {"high": "3 times a week"}, quell, 5, 1, "1 so far, 2 left"),
    ("Quell", {"high": "3 times a week"}, quell, 5, 4, "4 so far, 1 over"), ("Quell", {"high": "3 times a week"}, quell, 3, 4, ""),
    ("Quell", {"low": "3 times a week"}, quell, 1, 1, "1 so far, 2 to go by Sunday"), ("Quell", {"low": "3 times a week"}, quell, 1, 3, ""),
    ("cardio", {"high": 120}, lambda n: run(None, 60, n=n), 5, 1, "60 so far, 60 min left"),
    ("cardio", {"high": 120}, lambda n: run(None, 60, n=n), 2, 3, ""), ("cardio", {"low": 120}, lambda n: run(None, 60, n=n), 1, 2, "")])
def test_a_limit_is_judged_on_last_week_alone_and_what_is_to_reach_can_be_made_good(chat, name, asked, entry, last, this, said):  # noqa: F811
    """this: on the Friday. said: of this week, "" where nothing is missed, None where nothing of this week is known."""
    chat.send("set_goal", amount_of=name, **asked)
    chat.clock[0] += timedelta(days=15)  # Friday 1 January
    for n in [*range(-10, -10 + last), *range(-15, -15 + this)]:
        chat.send(**entry(n))
        assert "error" not in chat.said, chat.said
    keep(chat.uid, missed="push")
    words = summary(chat.uid)
    assert ("last week: " in words) == (said != "") and ("This week: " in words) == bool(said), words
    assert f"This week: {said}." in words or not said


# ---------------------------------------------------------------- the first workout of a week

@pytest.mark.parametrize("sent", [CLIMB, {"kind": "day", "details": {"state": "trained"}}])
@pytest.mark.parametrize("several", [False, True])
def test_a_climb_and_a_day_said_trained_are_the_first_workout_too(chat, sent, several):  # noqa: F811
    chat.send(**chat.lifts("squat", 60, n=7))
    sent = {**sent, "date": ago(0)}
    chat.send(items=[sent, {"kind": "bodyweight", "details": {"kg": 80}, "date": ago(0)}]) if several else chat.send(**sent)
    assert json.dumps(ok(chat.said)).count("First workout this week: 2 weeks in a row with a workout.") >= 1
    chat.send(**chat.lifts("squat", 60))
    assert "First workout" not in json.dumps(ok(chat.said))


@pytest.mark.parametrize("state", ["rest", "missed"])
def test_a_day_with_no_training_is_no_workout(chat, state):  # noqa: F811
    chat.send(**chat.lifts("squat", 60, n=7))
    chat.send(kind="day", date=ago(0), details={"state": state})
    assert "First workout" not in json.dumps(ok(chat.said))


# ---------------------------------------------------------------- the days of a card

def _days(today: date, *on: date) -> str:
    card = cards._Card.__new__(cards._Card)
    card.today = today
    return card._days([*on])


@pytest.mark.parametrize("on, said", [
    (((2026, 12, 30), (2026, 12, 31), (2027, 1, 1)), "30 Dec 2026 to 1 Jan 2027"),
    (((2026, 12, 30), (2026, 12, 31), (2027, 1, 1), (2027, 1, 3)), "30 Dec 2026 to 1 Jan 2027 and 3 Jan"),
    (((2027, 1, 2), (2027, 1, 4)), "2 and 4 Jan"), (((2027, 1, 1), (2027, 1, 2), (2027, 1, 3), (2027, 1, 5)), "1 to 3 and 5 Jan")])
def test_a_month_is_said_once_where_each_ends_with_it(on, said):
    assert _days(date(2027, 1, 6), *(date(*day) for day in on)) == said


def test_a_day_that_was_logged_and_said_trained_is_in_the_workouts_alone(chat):  # noqa: F811
    chat.send(**chat.lifts("squat", 60, n=1))
    chat.send(**chat.lifts("squat", 60, n=3))
    chat.send(kind="day", date=ago(1), details={"state": "trained"})
    chat.send(kind="day", date=ago(2), details={"state": "rest"})
    card = read_cards.of(chat.uid, "get_log", ok(log_reads.get_log_page(chat.uid, days=7, climbs=True)), None, True)["card"]
    said = " ".join(texts(card)).lower()
    assert "workouts" in said and "trained" not in said and "rest" in said


# ---------------------------------------------------------------- words Spotter makes itself

PORTION = "1 zorb bowl with a ladle of quell and 2 spoons of yorbine salt"


def test_a_made_portion_is_cut_and_a_sent_one_is_still_read(chat):  # noqa: F811
    chat.send(**food(("Zorb dal", 300, {"portion": PORTION})))
    [at] = [row.id for row in every(FoodLog, chat.uid)]
    chat.send(kind="food", details={"entries": [{"like": at, "times": 0.5}]})
    made = every(FoodLog, chat.uid)[-1]
    assert made.portion.startswith("0.5 × 1 zorb bowl") and made.portion.endswith("…") and len(made.portion) <= 64
    chat.send(kind="food", details={"entries": [{"like": made.id, "times": 0.5}]})  # some of some
    assert "error" not in chat.said and len(every(FoodLog, chat.uid)[-1].portion) <= 64
    chat.send(kind="food", details={"entries": [{"like": at, "times": 2, "portion": "z" * 65}]})
    assert "portion" in json.dumps(chat.said["error"]) + chat.said["message"] and len(every(FoodLog, chat.uid)) == 3

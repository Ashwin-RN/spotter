"""A unit that Spotter measures with is 1 unit however it is written, and turns into any other that measures the same (things.MEASURED).
A person's own word for one, and a number of times, are turned into nothing. Every name is made up. No network; in-process clients only."""
from decimal import Decimal

import pytest

from app import db
from app.services import set_goal, things
from tests.test_a_pill_on_a_card import one, taken
from tests.test_cards import chat  # noqa: F401 - a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import rows


def aim(chat, low) -> str:
    return ok(set_goal(chat.uid, {"amount_of": "Zorbing", "low": low}, "claude"))["saved"]


def test_10_minutes_10_min_and_half_an_hour_are_in_1_target(chat):
    assert "10 min of Zorbing a day" in aim(chat, "10 minutes a day")
    for count, unit in ((5, "minutes"), (6, "min"), (0.5, "hour"), (90, "seconds")):
        chat.send(**taken("Zorbing", count, unit))
        assert "error" not in chat.said, chat.said
    assert (rows(chat.uid)["Zorbing"].now["value"], rows(chat.uid)["Zorbing"].goal) == (42.5, "At least 10 min a day")


def test_a_target_sent_in_hours_is_the_same_target_in_minutes(chat):
    aim(chat, "10 min a day")
    said = aim(chat, "1 hour a day")
    assert "60 min of Zorbing a day or more" in said and "It was 10 min" in said


@pytest.mark.parametrize("value, unit, to, comes_to", [
    (1, "hours", "min", 60), (90, "Seconds", "min", 1.5), (1, "km", "metres", 1000), (1, "kg", "kilograms", 1), (0.1, "g", "mg", 100),
    (5, "Glasses", "glasses", 5)])
def test_what_measures_the_same_turns(value, unit, to, comes_to):
    assert things.in_unit(value, unit, to) == (Decimal(str(comes_to)), None)


@pytest.mark.parametrize("unit, to", [("h", "mg"), ("IU", "mcg"), ("g", "kg"), ("km", "min"), ("times", "reps"), ("glass", "ml"),
                                      ("session", "min")])
def test_what_does_not_is_refused(unit, to):
    assert things.in_unit(1, unit, to)[1]["error"] == "wrong_unit"


def test_times_and_reps_are_no_unit():
    assert [things.one_unit(word) for word in ("times", "reps", "rep", "count")] == ["times", "reps", "rep", "count"]


def test_a_session_of_what_is_kept_in_minutes_says_nothing_of_it(chat):
    aim(chat, "10 min a day")
    chat.send(**taken("Zorbing", 1, "session"))
    assert rows(chat.uid)["Zorbing"].now is None


def test_an_amount_in_another_word_for_its_unit_is_kept(chat):
    aim(chat, "10 min a day")
    chat.send(**taken("Quell class", 1, holds=[one("Zorbing", 1, "hour")]))
    assert "error" not in chat.said, chat.said
    assert rows(chat.uid)["Zorbing"].now["value"] == 60


def test_what_was_kept_before_in_the_longer_word_is_the_same_unit(chat):
    aim(chat, "10 min a day")
    with db.session_scope() as s:
        things.named(s, chat.uid, "Zorbing", things.SUBSTANCE).unit = "minutes"
    chat.send(**taken("Zorbing", 6, "min"))
    assert rows(chat.uid)["Zorbing"].now["value"] == 6

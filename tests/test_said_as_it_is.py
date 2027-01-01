"""A part of a food, a target of a time, and what a card says of a day: each number has 1 way of being worked out, and a card says a thing
once and only where it is so. Every name and figure is made up. No network; in-process clients only."""
import json

import pytest

from app import services
from app.fitness_store import FoodLog, PlanGoal
from app.thing_store import Tally, Thing
from tests.test_a_pill_on_a_card import one, taken
from tests.test_cards import chat, food, texts  # noqa: F401 - chat is a fixture
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import rows


# ---------------------------------------------------------------- a part of a food

@pytest.mark.parametrize("kcal, protein, much", [(101, 10.1, 0.45), (99, 3.3, 0.35), (250, 7.7, 1.33), (90, 1.1, 0.15), (211, 0.3, 1.5), (55, 9.9, 0.1)])
def test_a_part_of_a_food_is_the_same_by_each_way_in(send, save, eat, kcal, protein, much):  # noqa: F811
    """Logged as so many servings, as some of one logged before, and as a correction of one."""
    made = save(kcal_per_serving=kcal, protein_g_per_serving=protein, carbs_g_per_serving=0, fat_g_per_serving=0)["id"]
    whole = ok(eat(made))["ids"][0]
    ok(eat(made, servings=much))
    ok(send("write_log", kind="food", details={"entries": [{"like": whole, "times": much}]}, allow_repeat=True))
    first = next(row for row in every(FoodLog, send.uid) if row.id == whole)
    ok(send("edit_entry", kind="food", entry_id=whole, revision=first.revision, servings=much))
    assert len({(row.kcal, row.protein_g) for row in every(FoodLog, send.uid)}) == 1


# ---------------------------------------------------------------- a target of a time

@pytest.mark.parametrize("first", ["log", "target"])
def test_a_target_in_a_unit_is_the_same_whichever_came_first(chat, first):  # noqa: F811
    log = lambda: ok(chat.send(**taken("Zorbing", 90, form="seconds")) and chat.said)  # noqa: E731
    aim = lambda: ok(services.set_goal(chat.uid, {"amount_of": "Zorbing", "low": "30 min a day"}, "claude"))  # noqa: E731
    made = [log(), aim()][1] if first == "log" else [aim(), log()][0]
    row = rows(chat.uid)["Zorbing"]
    assert (made["amount"]["says"], row.aim, row.now["value"]) == ("30 min of Zorbing a day or more", 30, 1.5)


def test_a_target_of_how_many_times_takes_no_number_of_a_unit(send):  # noqa: F811
    at = ok(send("set_goal", amount_of="Zorbing", low="3 times a week"))["id"]
    out = send("set_goal", goal_id=at, revision=every(PlanGoal, send.uid)[0].revision, low="30 min")
    assert out["error"] == "wrong_unit" and every(PlanGoal, send.uid)[0].target_value == 3
    ok(send("set_goal", goal_id=at, revision=every(PlanGoal, send.uid)[0].revision, low="4 times"))
    assert every(PlanGoal, send.uid)[0].target_value == 4


def test_a_word_that_measures_nothing_still_counts_the_thing(send, take):  # noqa: F811
    ok(take("Quell", 1, form="tablet"))
    ok(send("set_goal", amount_of="Quell", low="2 tablets a day"))
    assert [thing.name for thing in every(Thing, send.uid)] == ["Quell"]


# ---------------------------------------------------------------- what is there twice, and what is not

def _card(chat, **sent) -> dict:  # noqa: F811
    chat.send(**sent)
    assert "error" not in chat.said, chat.said
    return chat.card


def test_an_entry_a_message_says_twice_is_once_on_its_card_and_a_repeat_is_2(chat):  # noqa: F811
    dose = taken(holds=[one("Zorbium", 100)])
    card = _card(chat, items=[dose, dose, food(("Stew", 300, {})), food(("Stew", 300, {}))])
    said = " ".join(texts(card))
    assert said.count("Stew") <= 1 and "600" not in said and "200 mg" not in said, said
    assert len(every(Tally, chat.uid)) == len(every(FoodLog, chat.uid)) == 1
    again = _card(chat, **dose, allow_repeat=True)
    assert len(every(Tally, chat.uid)) == 2 and "200 mg" in " ".join(texts(again))


# ---------------------------------------------------------------- the gap to a target

@pytest.mark.parametrize("unit, side, aim, had, says", [
    ("mg", "low", 0.05, 0.04, "0.01 mg zorbium left today"), ("mg", "low", 0.05, 0.05, "Zorbium target reached"),
    ("mg", "high", 100, 100.04, "Zorbium on the target today"), ("mg", "high", 100, 100, "Zorbium on the target today"),
    ("mg", "high", 0.05, 0.06, "0.01 mg zorbium over today"), ("mcg", "high", 2.4, 2.1, "0.3 mcg zorbium left today")])
def test_a_gap_is_said_in_what_the_target_is_kept_in(chat, unit, side, aim, had, says):  # noqa: F811
    ok(services.set_goal(chat.uid, {"amount_of": "Zorbium", side: f"{aim} {unit}"}, "claude"))
    card = _card(chat, **taken(holds=[one("Zorbium", had, unit=unit)]))
    assert says in texts(card), texts(card)


# ---------------------------------------------------------------- which foods have no figure

def test_the_foods_named_are_those_that_are_counted(chat):  # noqa: F811
    ok(services.set_goal(chat.uid, {"amount_of": "Iron", "low": "18 mg"}, "claude"))
    chat.send(**food(("Zorb dal", 300, {"holds": [one("Iron", 4)]}), meal="lunch"))
    chat.send(**food(("Yorb rice", 200, {}), meal="lunch"))
    card = _card(chat, **food(("Quell stew", 300, {"holds": [one("Iron", 3)]}), ("Zorb tea", 5, {})))
    said = [text for text in texts(card) if "is not known for" in text]
    assert said == ["Iron is not known for 2 foods: Yorb rice, Zorb tea"]


# ---------------------------------------------------------------- a count that is too large

@pytest.mark.parametrize("count, fits", [(1_000_000, True), (1_000_001, False), (10 ** 15, False)])
def test_a_count_over_what_an_entry_takes_is_refused_and_nothing_is_written(send, take, count, fits):  # noqa: F811
    out = take("Zorbium", count)
    assert ("error" in out) != fits and len(every(Tally, send.uid)) == fits
    if not fits:
        assert out["error"] == "out_of_range" and "1,000,000" in json.dumps(out)
        kept = ok(take("Zorbium", 1))
        out = send("edit_entry", kind="taken", entry_id=kept["id"], revision=1, count=count)
        assert out["error"] == "out_of_range" and every(Tally, send.uid)[0].value == 1

"""What 1 serving of a saved food was, for a meal that was logged before the food was changed: where it was another, or cannot be told,
it is not said and nothing is worked out by it. Every name and figure is made up. No network; in-process clients only."""
from datetime import timedelta

import pytest

from app import db, services
from app.fitness_store import FoodLog, FoodSaved
from app.services import log, places
from app.web import serving_words
from tests.test_food_holds import food_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_trips import counted
from tests.test_taken import every, holds, send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def words(uid: int, at: int) -> tuple[str, str]:
    """How much of it there was, on a card and on a page."""
    with db.new_session() as s:
        card = places.much(s.get(FoodLog, at))
    meals = ok(log.get_log_page(uid))["days"][0]["food"]["meals"]
    return card, next(serving_words(e) for some in meals.values() for e in some if e["id"] == at).replace("\u00a0", " ")


def test_a_food_as_it_was_says_its_serving_and_a_use_is_no_change(send, save, eat):  # noqa: F811
    saved = save(serving_label="1 cup", kcal_per_serving=100, grams_per_serving=50)["id"]
    at = ok(eat(saved, servings=2))["ids"][0]
    was = every(FoodSaved, send.uid)[0].updated_at
    ok(eat(saved, servings=1))
    save(serving_label="1 cup", kcal_per_serving=100, grams_per_serving=50)  # the same again
    assert every(FoodSaved, send.uid)[0].updated_at == was and words(send.uid, at) == ("2 × 1 cup", "2 cups")
    ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, grams=150))
    assert (food_of(send, at).servings, food_of(send, at).kcal) == (3, 300)


@pytest.mark.parametrize("change", [{"serving_label": "1 tub", "grams_per_serving": 100}, {"grams_per_serving": 100}, {"kcal_per_serving": 200}])
def test_after_a_change_of_the_food_an_older_meal_is_in_servings_alone(send, save, eat, switched, change):  # noqa: F811
    food = {"serving_label": "1 cup", "kcal_per_serving": 100, "grams_per_serving": 50}
    saved = save(**food)["id"]
    at = ok(eat(saved))["ids"][0]
    switched[1][0] += timedelta(minutes=1)
    save(**food | change)
    switched[1][0] += timedelta(minutes=1)
    assert words(send.uid, at) == ("1 × serving", "1 serving")
    row = food_of(send, at)
    out = send("edit_entry", kind="food", entry_id=at, revision=row.revision, grams=100)
    assert out["error"] == "invalid_field" and out["fix"].endswith("Send servings. It has 1 now.")
    assert (food_of(send, at).servings, food_of(send, at).revision) == (1, row.revision)
    ok(send("edit_entry", kind="food", entry_id=at, revision=row.revision, servings=2))
    assert food_of(send, at).servings == 2
    new = ok(eat(saved))["ids"][0]  # one logged since goes by the food as it is now
    assert words(send.uid, new)[0] == f"1 × {(food | change)['serving_label']}"


FOOD = {"serving_label": "1 cup", "kcal_per_serving": 100, "grams_per_serving": 50}


def test_a_copy_of_a_meal_from_before_a_change_says_nothing_new(send, save, eat, switched):  # noqa: F811
    """It is no entry of the food as it is now: in servings alone, which it can still be given more or less of by its own numbers."""
    first = ok(eat(save(**FOOD)["id"], servings=2))["ids"][0]
    switched[1][0] += timedelta(minutes=1)
    save(serving_label="1 tub", kcal_per_serving=200, grams_per_serving=100)
    switched[1][0] += timedelta(minutes=1)
    [at] = ok(send(kind="food", date="yesterday", details={"entries": [{"like": first, "times": 0.5}]}))["ids"]
    copy = food_of(send, at)
    assert (copy.kcal, copy.servings, copy.saved_food_id, copy.source, copy.description) == (100, 1, None, "saved_food", food_of(send, first).description)
    with db.new_session() as s:
        assert places.much(s.get(FoodLog, at)) == "1 × serving"
    out = send("edit_entry", kind="food", entry_id=at, revision=copy.revision, grams=100)
    assert out["error"] == "invalid_field" and out["fix"].endswith("Send servings. It has 1 now.")
    ok(send("edit_entry", kind="food", entry_id=at, revision=copy.revision, servings=3))
    assert (food_of(send, at).servings, food_of(send, at).kcal) == (3, 300)


def test_a_copy_of_a_meal_whose_food_is_the_same_keeps_it(send, save, eat):  # noqa: F811
    saved = save(**FOOD)["id"]
    [at] = ok(send(kind="food", date="yesterday", details={"entries": [{"like": ok(eat(saved))["ids"][0]}]}))["ids"]
    assert food_of(send, at).saved_food_id == saved


def gone(send, save, at):  # noqa: F811
    ok(services.delete_entry(send.uid, "saved_food", at))
    assert every(FoodSaved, send.uid)[0].deleted_at is not None


def back(send, save, at):  # noqa: F811
    gone(send, save, at)
    ok(services.restore_entry(send.uid, "saved_food", at))


def other_name(send, save, at):  # noqa: F811
    save(**FOOD, name="ZORB OATS")  # a name takes other capitals, and no other word
    assert every(FoodSaved, send.uid)[0].name == "ZORB OATS"


def there_and_back(send, save, at):  # noqa: F811
    save(**FOOD | {"serving_label": "1 tub"})
    save(**FOOD)


@pytest.mark.parametrize("change", [gone, back, other_name, there_and_back])
def test_a_change_that_leaves_a_serving_as_it_was_leaves_an_older_meal_as_it_was(send, save, eat, switched, change):  # noqa: F811
    saved = save(**FOOD)["id"]
    at = ok(eat(saved, servings=2))["ids"][0]
    switched[1][0] += timedelta(minutes=1)
    change(send, save, saved)
    assert words(send.uid, at) == ("2 × 1 cup", "2 cups")
    ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, grams=150))
    assert food_of(send, at).servings == 3


def test_a_change_whose_version_is_gone_leaves_the_serving_unknown(send, save, eat, switched):  # noqa: F811
    """12 changes, of which 10 are kept: the last brings the cup back, and what it was at the meal is not told."""
    saved = save(**FOOD)["id"]
    at = ok(eat(saved))["ids"][0]
    for n in range(11):
        switched[1][0] += timedelta(minutes=1)
        save(**FOOD | {"kcal_per_serving": 200 + n})
    save(**FOOD)
    assert words(send.uid, at) == ("1 × serving", "1 serving")


def test_many_meals_of_a_changed_food_ask_no_more_than_1(send, save, eat, switched):  # noqa: F811
    saved = save(**FOOD)["id"]
    for n in range(8):
        ok(eat(saved, servings=n + 1))
    switched[1][0] += timedelta(minutes=1)
    gone(send, save, saved)
    asked = []
    for most in (1, 8):
        with counted() as out, db.new_session() as s:
            [places.much(e) for e in s.query(FoodLog).filter_by(user_id=send.uid).limit(most)]
        asked.append(len(out.statements))
    assert asked[0] == asked[1]

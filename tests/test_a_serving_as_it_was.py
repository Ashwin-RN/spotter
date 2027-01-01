"""What 1 serving of a saved food was, for a meal that was logged before the food was changed: it is kept nowhere, so it is not said and
nothing is worked out by it. Every name and figure is made up. No network; in-process clients only."""
from datetime import timedelta

import pytest

from app import db
from app.fitness_store import FoodLog, FoodSaved
from app.services import log, places
from app.web import serving_words
from tests.test_food_holds import food_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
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

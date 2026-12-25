from datetime import date
from decimal import Decimal

from app import db
from tests.live import FoodEntry, SavedFood
from app.services import consent
from app.services.context_activity import climb_history, record_climb, repeat_food_history

DAY = date(2026, 1, 16)


def test_climbing_confirmation_replay_ownership_and_sharing(make_user):
    user, other = make_user(), make_user()
    entry = dict(on=DAY, scale="V", grade="4", attempts=2, completed=True, key="first-climb")
    assert record_climb(user.id, **entry)["status"] == "confirmation_required"
    assert climb_history(user.id, start=DAY, end=DAY)["groups"] == []
    saved = record_climb(user.id, **entry, approved=True)
    assert saved["status"] == "recorded"
    assert record_climb(user.id, **entry, approved=True) == saved
    assert record_climb(user.id, **{**entry, "grade": "5"}, approved=True)["status"] == "key_conflict"
    assert climb_history(user.id, start=DAY, end=DAY)["groups"][0]["climbs"] == 1
    assert climb_history(other.id, start=DAY, end=DAY)["groups"] == []
    consent.take_back(user.id, "assistant")
    assert climb_history(user.id, start=DAY, end=DAY)["status"] == "not_allowed"
    assert len(climb_history(user.id, start=DAY, end=DAY, for_assistant=False)["groups"]) == 1


def test_food_uses_original_serving_basis_not_current_saved_food_calories(make_user):
    user, other = make_user(), make_user()
    with db.session_scope() as s:
        food = SavedFood(user_id=user.id, name="Paneer bowl", name_key="paneer bowl",
                         serving_label="bowl", kcal_per_serving=900)
        s.add(food)
        s.flush()
        food_id = food.id
        s.add(FoodEntry(user_id=user.id, date=DAY, meal="lunch", description="Paneer bowl", kcal=600,
                        source="saved_food", estimated=False, saved_food_id=food_id, servings=2,
                        dedupe_key="first", logged_by="web"))
    query = dict(name="Paneer bowl", start=DAY, end=DAY)
    assert repeat_food_history(user.id, **query)["status"] == "confirm_match"
    assert repeat_food_history(other.id, **query)["status"] == "no_match"
    answer = repeat_food_history(user.id, **query, confirmed_food_id=food_id, amount=Decimal(1), unit="servings")
    assert answer["kcal"] == "300.00"
    assert (answer["source"], answer["estimated"]) == ("saved_food", False)


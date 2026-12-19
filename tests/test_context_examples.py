from datetime import date
from decimal import Decimal

import pytest

from app.context_examples import Climb, FoodLog, climbing_progress, repeat_food

JAN1 = date(2026, 1, 1)
JAN2 = date(2026, 1, 2)
JAN3 = date(2026, 1, 3)


def test_climbing_buckets_grade_by_scale_and_requested_dates():
    rows = [
        Climb(JAN1, "V", "4", 2, True),
        Climb(JAN2, "V", "4", 1, True),
        Climb(JAN2, "V", "4", 3, False),
        Climb(JAN2, "Font", "4", 1, True),
        Climb(JAN3, "V", "4", 1, True),
    ]
    out = climbing_progress(rows, start=JAN1, end=JAN2)
    assert out["groups"] == [
        dict(scale="Font", grade="4", climbs=1, completed=1, attempts=1, first_attempt_completions=1),
        dict(scale="V", grade="4", climbs=3, completed=2, attempts=6, first_attempt_completions=1),
    ]
    assert climbing_progress(rows, start=JAN1, end=JAN2, scale="V")["groups"] == out["groups"][1:]


@pytest.mark.parametrize("scale,grade,attempts,completed", [("", "4", 1, True), ("V", "", 1, True),
                                                         ("V", "4", 0, True), ("V", "4", True, True),
                                                         ("V", "4", 1, 1)])
def test_climbing_rejects_invalid_observations(scale, grade, attempts, completed):
    with pytest.raises(ValueError):
        Climb(JAN1, scale, grade, attempts, completed)


def bowl(day, food_id, venue, kcal):
    return FoodLog(day, food_id, "Paneer bowl", venue, Decimal(1), "bowls", Decimal(kcal), "user estimate", True)


def test_repeat_food_confirms_identity_before_asking_serving_and_reusing_estimate():
    rows = [bowl(JAN1, "a", "Orion", 470), bowl(JAN2, "a", "Orion", 500), bowl(JAN2, "b", "Elsewhere", 725)]
    unmatched = repeat_food(rows, name="Paneer bowl", amount=Decimal(1), unit="bowls")
    assert unmatched["status"] == "confirm_match"
    assert [option["food_id"] for option in unmatched["options"]] == ["a", "b"]
    assert "kcal" not in unmatched
    portion = repeat_food(rows, name="paneer BOWL", venue=" orion  ", confirmed_food_id="a")
    assert portion["status"] == "needs_portion"
    assert portion["question"].count("?") == 1
    recorded = repeat_food(rows, name="Paneer bowl", venue="Orion", confirmed_food_id="a",
                           amount=Decimal("1.5"), unit="bowls")
    assert recorded["status"] == "ready"
    assert recorded["kcal"] == "750.00"
    assert recorded["confirmed_logs"] == 2
    assert recorded["estimated"] and recorded["source"] == "user estimate"
    assert rows[0].kcal == Decimal(470)


def test_repeat_food_does_not_guess_from_unknown_name_id_or_unit():
    rows = [bowl(JAN1, "a", "Orion", 500)]
    assert repeat_food(rows, name="photo")["status"] == "no_match"
    assert repeat_food(rows, name="Paneer bowl", confirmed_food_id="b")["status"] == "invalid_match"
    out = repeat_food(rows, name="Paneer bowl", confirmed_food_id="a", amount=Decimal(100), unit="g")
    assert out["status"] == "needs_portion"
    assert "kcal" not in out


def test_repeat_food_does_not_choose_between_conflicting_same_day_estimates():
    rows = [bowl(JAN1, "a", "Orion", 400), bowl(JAN1, "a", "Orion", 500)]
    out = repeat_food(rows, name="Paneer bowl", confirmed_food_id="a", amount=Decimal(1), unit="bowls")
    assert out["status"] == "ambiguous_basis"
    assert "kcal" not in out

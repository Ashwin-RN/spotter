"""What a total of get_data rests on, in columns beside it: how much of it is an estimate, how many rows have no figure, and of how
many. A column is there for every row of an answer or for none. Every name and figure is made up. No network."""
from datetime import timedelta

import pytest

from app import db, services
from tests.test_areas_of_things import read, table  # noqa: F401 - fixtures
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_said_right import eat, ok
from tests.test_taken import holds, send, take  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def uid(make_user):
    return make_user(time_zone="UTC").id


@pytest.fixture
def today():
    return db.utcnow().date()


@pytest.fixture
def get(uid, today):
    def one(area: str = "food", **query) -> dict:
        return ok(services.get_data(uid, {"area": area, "from_date": (today - timedelta(days=3)).isoformat(), **query}))
    return one


def totals(answer: dict) -> dict:
    return dict(zip(answer["totals"]["columns"], answer["totals"]["values"]))


def test_a_group_s_row_says_how_many_had_no_figure_and_of_how_many(uid, get):
    said = {"macros_estimated": False}
    eat(uid, description="Dal", kcal=330, meal="lunch", protein_g=11.5, **said)
    eat(uid, description="Roti", kcal=210, meal="dinner", protein_g=6, **said)
    eat(uid, description="Rice", kcal=335, meal="dinner")
    out = get(group_by=["meal"], totals={"protein_g": ["sum", "share"]})
    assert out["columns"] == ["meal", "protein_g_sum", "protein_g_share", "protein_g_without", "protein_g_of"]
    assert {tuple(row) for row in out["rows"]} == {("dinner", 6, 34, 1, 2), ("lunch", 11.5, 66, 0, 1)}
    assert totals(out) == {"protein_g_sum": 17.5, "protein_g_without": 1, "protein_g_of": 3}


def test_a_day_that_is_all_known_answers_as_before(uid, get):
    eat(uid, protein_g=20, macros_estimated=False), eat(uid, description="Rice", protein_g=5, macros_estimated=False)
    out = get(totals={"kcal": ["sum"], "protein_g": ["sum", "max"]})
    assert totals(out) == {"kcal_sum": 600, "protein_g_sum": 25, "protein_g_max": 20}


def test_a_sum_and_an_average_say_what_is_estimated_and_a_highest_does_not(uid, get, today):
    eat(uid, today - timedelta(days=1), kcal=900), eat(uid, today - timedelta(days=1), description="Rice", kcal=300, estimated=True, portion="a bowl")
    eat(uid, today - timedelta(days=2), kcal=600)
    assert totals(get(totals={"kcal": ["sum", "avg", "max", "per_day"]})) == {
        "kcal_sum": 1800, "kcal_avg": 600, "kcal_max": 900, "kcal_per_day": 900,
        "kcal_sum_estimated": 300, "kcal_avg_estimated": 100, "kcal_per_day_estimated": 150}


def test_the_calories_of_a_day_are_under_the_same_rule(uid, get, today):
    eat(uid, today - timedelta(days=1), kcal=900, estimated=True, portion="a bowl"), eat(uid, today - timedelta(days=2), kcal=600)
    out = totals(get("days", totals={"kcal": ["sum"]}))
    assert out == {"kcal_sum": 1500, "kcal_sum_estimated": 900, "kcal_without": 2, "kcal_of": 4}


def test_what_a_pill_and_a_food_hold_are_under_it_too(send, take, read):  # noqa: F811
    ok(take("Zorb pill", 2, holds=holds(100))), ok(take("Zorb drop", 1, holds=holds(None, source="none")))
    ok(send(kind="food", details={"entries": [{"description": "zorb soup", "kcal": 100, "holds": holds(6, source="estimate")}]}))
    out = read("amounts", filters={"name": "zorbium"}, totals={"value": ["sum"]})
    assert totals(out) == {"value_sum": 206, "value_sum_estimated": 6, "value_without": 1, "value_of": 3}


def test_over_2_things_no_part_of_a_total_is_a_figure(take, read):  # noqa: F811
    ok(take("Zorb pill", 1, holds=[*holds(5, source="estimate"), *holds(7, name="Quellium", source="estimate")]))
    out = read("amounts", group_by=["name"], totals={"value": ["sum"]})
    assert {row["name"]: row["value_sum_estimated"] for row in table(out)} == {"Zorbium": 5, "Quellium": 7}
    assert totals(out) == {"value_sum": None, "value_sum_estimated": None}

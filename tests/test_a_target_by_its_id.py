"""A change that names a target by its id changes that one and no other, and what an answer gives to take a change back puts back exactly
what was there, once, and never over something newer. Every name and figure is made up. No network; in-process clients only."""
import json

import pytest

from app.fitness_store import PlanGoal
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_review_findings import goal, goals, thing
from tests.test_taken import every, send  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def join(send, name: str, into: str) -> None:  # noqa: F811
    one = thing(send.uid, name)
    ok(send("edit_entry", kind="thing", entry_id=one.id, revision=one.revision, details={"same_as": into}))


def two(send, end_first=True, end_second=False) -> tuple[int, int]:  # noqa: F811
    """Two targets, and then the first one's thing is read as the second's."""
    a, b = ok(goal(send, "Zorbium", low="400 mg"))["id"], ok(goal(send, "Quell", low="30 mg"))["id"]
    for name, ends in (("Zorbium", end_first), ("Quell", end_second)):
        ok(goal(send, name, status="dropped")) if ends else None
    join(send, "Zorbium", "Quell")
    return a, b


def test_every_change_by_the_id_of_a_joined_one_is_refused_and_names_the_one_that_stands(send):  # noqa: F811
    a, b = two(send)
    before = goals(send.uid)
    for change in ({"status": "dropped"}, {"status": "open"}, {"low": "50 mg"}, {"low": "50 mg", "amount_of": "Quell"}):
        out = send("set_goal", goal_id=a, revision=before[a][2], **change)
        assert out["error"] == "stale_revision" and f"goal_id {b}, revision {before[b][2]}" in out["fix"], out
        assert "Quell" in out["message"] and goals(send.uid) == before
    ok(send("set_goal", goal_id=b, revision=before[b][2], low="50 mg"))
    assert goals(send.uid)[b][0] == 50 and goals(send.uid)[a] == before[a]


def test_with_neither_open_the_newest_stands(send):  # noqa: F811
    a, b = two(send, end_second=True)
    before = goals(send.uid)
    assert send("set_goal", goal_id=a, revision=before[a][2], low="50 mg")["error"] == "stale_revision"
    ok(send("set_goal", goal_id=b, revision=before[b][2], low="50 mg"))
    assert goals(send.uid)[b][:2] == (50, "open") and goals(send.uid)[a] == before[a]


def test_the_open_one_stands_though_it_is_the_joined_name_s(send):  # noqa: F811
    a, b = two(send, end_first=False, end_second=True)
    before = goals(send.uid)
    assert send("set_goal", goal_id=b, revision=before[b][2], low="50 mg")["error"] == "stale_revision"
    ok(send("set_goal", goal_id=a, revision=before[a][2], low="50 mg"))
    assert goals(send.uid)[a][0] == 50 and goals(send.uid)[b] == before[b]


# ---------------------------------------------------------------- what takes a change back

@pytest.mark.parametrize("first, then, stored", [
    ({"low": "12.345678 mg"}, {"low": "20 mg"}, (12.345678, "up", 1)), ({"high": "0.0000123 mg a week"}, {"low": "3 mg a day"}, (1.23e-05, "down", 7)),
    ({"high": "0 mg"}, {"high": "5 mg"}, (0, "down", 1)), ({"low": "1234567 mg"}, {"status": "dropped"}, (1234567, "up", 1))])
def test_an_undo_gives_back_the_number_the_side_and_the_days_as_they_are_kept(send, first, then, stored):  # noqa: F811
    at = ok(goal(send, **first))["id"]
    changed = ok(goal(send, **then))
    row = next(one for one in every(PlanGoal, send.uid))
    undo = changed["amount"]["undo"]
    assert (undo["goal_id"], undo["revision"]) == (at, row.revision) == (at, changed["amount"]["revision"])
    ok(send("set_goal", **undo))
    [row] = every(PlanGoal, send.uid)
    assert (row.target_value, row.direction, json.loads(row.details or "{}").get("days", 1), row.status) == (*stored, "open")
    assert send("set_goal", **undo)["error"] == "stale_revision"  # once


@pytest.mark.parametrize("name, values", [("water", (2000, 2345, 3000)), ("sleep", (7.25, 8, 9))])
def test_a_late_undo_of_an_amount_with_a_row_of_its_own_is_refused(send, name, values):  # noqa: F811
    first, second = (ok(goal(send, name, target_value=value)) for value in values[:2])
    for late in (first, second):
        goal(send, name, target_value=values[2])
        assert send("set_goal", **late["amount"]["undo"])["error"] == "stale_revision"
        assert every(PlanGoal, send.uid)[0].target_value == values[2]
    last = ok(goal(send, name, target_value=values[1]))
    ok(send("set_goal", **last["amount"]["undo"]))
    assert every(PlanGoal, send.uid)[0].target_value == values[2]


@pytest.mark.parametrize("name, was, then", [("food", 2013, 1800), ("protein", 133, 150), ("workouts", 4, 5)])
def test_the_six_on_the_account_are_put_back_by_their_name(send, name, was, then):  # noqa: F811
    ok(goal(send, name, target_value=was))
    undo = ok(goal(send, name, target_value=then))["amount"]["undo"]
    assert undo == {"amount_of": name, "target_value": was}
    assert ok(send("set_goal", **undo))["amount"]["value"] == was

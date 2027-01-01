"""What an answer says to send back is of the row that was changed, and a part of a food comes to 1 number by each way in. Every name and
figure is made up. No network; in-process clients only."""
from datetime import timedelta

import pytest

from tests.test_food_holds import food_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_review_findings import goal, goals, thing
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import send  # noqa: F401 - a fixture
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def test_an_undo_opens_the_target_that_was_ended_and_no_other(send, switched):  # noqa: F811
    """2 ended targets, of things that are read as 1."""
    first, other = ok(goal(send, "Zorbium", low="400 mg"))["id"], ok(goal(send, "Quell", low="30 mg"))["id"]
    ok(goal(send, "Quell", status="dropped"))
    joined = thing(send.uid, "Zorbium")
    ok(send("edit_entry", kind="thing", entry_id=joined.id, revision=joined.revision, details={"same_as": "Quell"}))
    switched[1][0] += timedelta(minutes=1)
    out = ok(send("set_goal", goal_id=first, revision=goals(send.uid)[first][2], status="dropped"))
    assert (out["id"], out["amount"]["revision"]) == (first, goals(send.uid)[first][2])
    ok(send("set_goal", **out["amount"]["undo"]))
    now = goals(send.uid)
    assert now[first][:2] == (400, "open") and now[other][:2] == (30, "dropped")


@pytest.mark.parametrize("kcal, had, part", [(75, 3, 0.3), (75, 3, 0.1), (45, 7, 0.7), (212, 1.25, 0.5), (135, 9, 0.3), (225, 6, 0.9)])
def test_some_of_an_earlier_food_comes_to_what_it_does_by_itself(send, save, eat, kcal, had, part):  # noqa: F811
    saved = save(kcal_per_serving=kcal)["id"]
    at = ok(eat(saved, had))["ids"][0]
    copy = ok(send(kind="food", date="yesterday", details={"entries": [{"like": at, "servings": part}]}))["ids"][0]
    direct = ok(eat(saved, part))["ids"][0]
    row = food_of(send, at)
    ok(send("edit_entry", kind="food", entry_id=at, revision=row.revision, servings=part))
    assert len({food_of(send, each).kcal for each in (copy, direct, at)}) == 1
    assert {food_of(send, each).servings for each in (copy, direct, at)} == {part}

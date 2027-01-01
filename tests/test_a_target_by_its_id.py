"""A change that names a target by its id changes that one and no other, and what an answer gives to take a change back puts back exactly
what was there, once, and never over something newer. Every name and figure is made up. No network; in-process clients only."""
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_review_findings import goal, goals, thing
from tests.test_taken import send  # noqa: F401 - fixtures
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

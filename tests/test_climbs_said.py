"""A climb logged by talking: the owner's yes, 2026-12-27. One more kind that log takes, kept in the table the Settings page
writes, with the checks an edit of a climb has. Synthetic data in the switched stores, no network."""
import json
import re

import pytest
from sqlalchemy import func, select

from app import agent_text, db, fitness_store, log_shape, mcp_schemas, services
from app.services import context_activity, entries
from tests.test_day_facts import send  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

V5 = {"scale": "V", "grade": "V5", "attempts": 3, "completed": True}


def rows(uid):
    with db.new_session() as s:
        return list(s.scalars(select(fitness_store.ActivityClimb).where(
            fitness_store.ActivityClimb.user_id == uid).order_by(fitness_store.ActivityClimb.id)))


def climb(send, **more):
    top = {k: more.pop(k) for k in ("date", "notes", "allow_repeat", "key") if k in more}
    return send("log", kind="climb", details={**V5, **more}, **top)


def test_a_climb_said_is_kept_read_back_changed_and_taken_back(send):
    out = ok(climb(send, notes="crimpy start"))
    [row] = rows(send.uid)
    assert (row.date, row.scale, row.grade, row.attempts, row.completed, row.notes) == (DAY, "V", "V5", 3, True, "crimpy start")
    assert row.logged_by == "claude" and (out["kind"], out["id"], out["duplicate"]) == ("climb", row.id, False)
    assert "V5 (V), 3 attempts, completed" in out["summary"] and out["entry"]["revision"] == 1
    assert [c["id"] for c in ok(send("get_log"))["days"][0]["climbs"]] == [row.id]
    changed = ok(send("edit_entry", kind="climb", entry_id=row.id, revision=1, attempts=4))
    assert changed["after"]["attempts"] == 4
    ok(send("restore_entry", kind="climb", entry_id=row.id, revision=changed["after"]["revision"], undo_edit=True))
    assert rows(send.uid)[0].attempts == 3


def test_the_page_and_the_assistant_write_the_same_row(send):
    ok(climb(send))
    assert context_activity.record_climb(send.uid, on=DAY, scale="V", grade="V5", attempts=3, completed=True, key="page-0001",
                                         approved=True)["status"] == "recorded"
    said, page = rows(send.uid)
    same = ("date", "scale", "grade", "attempts", "completed", "notes", "details", "dedupe_key", "revision")
    assert [getattr(said, name) for name in same] == [getattr(page, name) for name in same]
    assert (said.logged_by, page.logged_by) == ("claude", "web")


@pytest.mark.parametrize("word", ["climb", "Climbs", "climbing", "bouldering"])
def test_a_climbs_everyday_words_name_it(send, word):
    assert ok(send("log", kind=word, details=V5))["kind"] == "climb"


def test_what_was_not_said_is_asked_for_and_never_filled_in(send):
    out = send("log", kind="climb", details={"grade": "V5"})
    assert [e["field"] for e in out["errors"]] == ["details.scale", "details.completed"]  # as log was sent them
    assert "attempts" not in json.dumps(out)  # nobody is asked for the tries (first-chat.md, C2)
    assert all("sk" in e["fix"] for e in out["errors"]) and rows(send.uid) == []
    for left_out in ("scale", "grade", "completed"):
        alone = send("log", kind="climb", details={**V5, left_out: None})
        assert alone["error"] == "missing_field" and rows(send.uid) == [], left_out


def test_tries_nobody_gave_are_kept_as_not_given_and_nothing_is_said_of_them(send):
    out = ok(send("log", kind="climb", details={**V5, "attempts": None}))
    assert [row.attempts for row in rows(send.uid)] == [None] and not re.search("attempt|try|tries", out["summary"])


@pytest.mark.parametrize("wrong, code", [
    ({"attempts": 0}, "invalid_field"), ({"attempts": 1001}, "invalid_field"), ({"attempts": 2.5}, None), ({"completed": "maybe"}, None),
    ({"scale": "V" * 33}, None), ({"grade": "V" * 25}, None), ({"grade": "  "}, "missing_field"), ({"height": 4}, "invalid_field")])
def test_a_climb_is_held_to_the_checks_an_edit_has(send, wrong, code):
    out = climb(send, **wrong)
    assert ("error" in out or "errors" in out) and rows(send.uid) == [], out
    assert code is None or out["error"] == code, out


def test_a_day_yet_to_come_is_refused(send):
    assert climb(send, date="2027-12-25")["error"] == "date_in_future" and rows(send.uid) == []


def test_its_name_and_style_go_with_it_and_tell_two_apart(send):
    ok(climb(send, climb="Big Red", style="slab"))
    ok(climb(send, climb="The Nose"))  # another climb of the same grade and tries
    again = ok(climb(send, climb="Big Red", style="slab"))
    assert again["duplicate"] is True and "allow_repeat" in again["note"] and len(rows(send.uid)) == 2
    assert ok(climb(send, climb="Big Red", style="slab", allow_repeat=True))["duplicate"] is False
    assert ok(send("get_log"))["days"][0]["climbs"][0]["details"] == {"climb": ["Big Red"], "style": ["slab"]}


def test_several_climbs_go_in_one_call_and_one_with_a_thing_missing_waits(send):
    items = [{"kind": "climb", "details": V5}, {"kind": "climb", "details": {**V5, "grade": "V6", "completed": False}},
             {"kind": "climb", "details": V5, "allow_repeat": True}]
    out = ok(send("log", items=items))
    assert [r["kind"] for r in out["results"]] == ["climb"] * 3 and len(rows(send.uid)) == 3
    assert "completed" in out["results"][0]["summary"] and "not completed" in out["results"][1]["summary"]
    seventh = {"kind": "climb", "details": {**V5, "grade": "V7"}}
    refused = send("log", items=[seventh, {"kind": "climb", "details": {**V5, "attempts": -1}}])  # wrong, not missing: none is written
    assert "error" in refused and len(rows(send.uid)) == 3
    out = ok(send("log", items=[seventh, {"kind": "climb", "details": {"grade": "V8"}}]))
    assert [bool(r.get("waiting")) for r in out["results"]] == [False, True]
    assert "Not logged yet" in out["summary"] and "completed is missing" in out["summary"]
    assert [x.grade for x in rows(send.uid)] == ["V5", "V6", "V5", "V7"]


def test_a_key_sent_again_writes_nothing_more(send):
    first = ok(climb(send, key="climb-key-0001"))
    assert ok(climb(send, key="climb-key-0001"))["id"] == first["id"] and len(rows(send.uid)) == 1


def test_a_climb_is_training_beside_what_was_said_of_the_day(send):
    ok(send("log", kind="day", details={"about": "training", "state": "rest"}))
    assert "was marked rest day" in ok(climb(send))["summary"]


def test_a_climb_said_moves_the_goal_it_is_for(send):
    ok(services.set_goal(send.uid, {"kind": "climb", "scale": "V", "grade": "V6", "target_date": "2027-03-31"}, "web"))
    ok(climb(send))
    goal = ok(send("get_goals"))["goals"][0]
    assert "V5" in str(goal)


def test_the_door_the_reader_the_schemas_and_the_guide_take_a_climb(send):
    fields = log_shape.folded_details("climb")
    assert fields == tuple(f for f in context_activity.CLIMB_FIELDS if f not in ("date", "details"))
    assert set(fields) <= set(mcp_schemas.STEP_ARGUMENTS["climb"].model_fields) and "climb" in entries.OWN_EDIT
    page = ok(send("guide", topic="climb"))
    assert set(fields) | {"climb", "style"} == set(page["details"]["properties"]) and page["details"]["required"] == [
        f for f in fields if f != "attempts"]
    assert "climb" in [row["kind"] for row in ok(send("guide", topic="log"))["kinds"]]
    assert "climb" in agent_text.LOG_KIND_WORDS

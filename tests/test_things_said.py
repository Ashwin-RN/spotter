"""A thing a person tracks, over the app's own MCP endpoint: started, renamed, joined, put right, deleted and brought back
(app/services/tracked.py), and the amounts of something taken put right. Every name and figure is made up. No network; in-process
clients only."""
import re

import pytest

from app import db, services
from app.models import User
from app.services import taken, tracked
from app.thing_store import Amount, Tally, Thing, ThingName
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import client, location, only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures


@pytest.fixture
def thing(send):  # noqa: F811
    """The person's thing of a name, as it stands."""
    def one(name: str, sort: str = "substance") -> Thing:
        return next(each for each in every(Thing, send.uid) if (each.name, each.sort) == (name, sort))
    return one


@pytest.fixture
def edit(send, thing):  # noqa: F811
    def one(called: str, sort: str = "substance", /, **details) -> dict:
        at = thing(called, sort)
        return send("edit_entry", kind="thing", entry_id=at.id, revision=at.revision, details=details)
    return one


@pytest.fixture
def drop(send, thing):  # noqa: F811
    """Deleted, by an account that confirms in the chat."""
    def one(name: str, sort: str = "substance") -> dict:
        with db.session_scope() as s:
            s.get(User, send.uid).delete_in_chat = True
        at = {"kind": "thing", "entry_id": thing(name, sort).id, "revision": thing(name, sort).revision}
        shown = send("delete_entry", **at)
        return send("delete_entry", **at, confirm=shown["confirm"]) if "confirm" in shown else shown
    return one


def start(send, name: str = "Zorbium", **details) -> dict:  # noqa: F811
    return send(kind="thing", details={"name": name, **details})


# ---------------------------------------------------------------- starting one

def test_a_thing_is_started_by_its_name_and_a_unit(send, thing):
    out = start(send, follow=True)
    assert out["error"] == "missing_field" and out["message"].startswith("Zorbium: unit is missing") and every(Thing, send.uid) == []
    out = ok(start(send, follow=True, unit="mg"))
    assert (out["kind"], out["duplicate"], out["summary"]) == ("thing", False, "Kept. Zorbium: kept in mg, tracked in food and in what they take.")
    assert (thing("Zorbium").followed, thing("Zorbium").id, thing("Zorbium").revision) == ("all", out["id"], out["revision"])
    again = ok(start(send, follow=True))
    assert again["duplicate"] is True and again["summary"].startswith("Already so.") and thing("Zorbium").revision == out["revision"]


def test_one_that_is_there_and_stands_otherwise_is_changed_by_an_edit_alone(send, thing):
    first = ok(start(send, follow=True, unit="mg"))
    out = start(send, follow=False)
    assert out["error"] == "already_known" and "Nothing was saved." in out["fix"] and thing("Zorbium").followed == "all"
    assert f"entry_id {first['id']}, revision {first['revision']}, details: {{follow: false}}" in out["fix"]
    done = ok(send("edit_entry", kind="thing", entry_id=first["id"], revision=first["revision"], details={"follow": False}))
    assert done["changed"] == ["follow"] and thing("Zorbium").followed == "no"
    assert done["summary"] == "Something you track changed: now not tracked."


def test_a_thing_takes_no_amount_and_says_where_it_goes(send):
    for more in ({"count": 1}, {"holds": holds(4)}, {"amount": 4}, {"count": 2, "colour": "red"}):
        out = start(send, "Zorb bath", follow=True, **more)
        assert out["error"] == "invalid_field"
        assert out["message"] == "thing takes no amount: it only starts or stops tracking one."
        assert out["fix"] == "Nothing was saved. To log one they had: kind taken, details: {name: sauna, count: 1}."
    assert every(Thing, send.uid) == []


def test_a_change_of_a_thing_with_an_old_revision_changes_nothing(send, edit, thing):
    first = ok(start(send, follow=True, unit="mg"))
    ok(edit("Zorbium", follow=False))
    for out in (send("edit_entry", kind="thing", entry_id=first["id"], revision=first["revision"], details={"name": "Vexine"}),
                send("restore_entry", kind="thing", entry_id=first["id"], revision=first["revision"], undo_edit=True)):
        assert out["error"] == "stale_revision" and out["entry"]["revision"] == thing("Zorbium").revision
    assert thing("Zorbium").followed == "no"


# ---------------------------------------------------------------- what a pill is named for

def test_a_pill_named_for_what_it_holds_has_that_tracked_from_what_they_take_alone(send, take, thing):
    ok(take("Zorbium pill", 1, holds=holds(100)))
    assert thing("Zorbium").followed == "taken"


def test_a_multivitamin_follows_nothing_until_asked(send, take, thing, edit):
    ok(take("Quell multi", 1, holds=[*holds(100), *holds(5, name="Vexine")]))
    assert {thing("Zorbium").followed, thing("Vexine").followed} == {"no"} and len(every(Amount, send.uid)) == 4
    ok(edit("Vexine", follow=True))
    ok(take("Quell multi", 1, more={"allow_repeat": True}))
    assert (thing("Zorbium").followed, thing("Vexine").followed) == ("no", "all")


def test_one_they_stopped_stays_so_when_its_pill_comes_again(send, take, thing, edit):
    ok(take("Zorbium pill", 1, holds=holds(100)))
    ok(edit("Zorbium", follow=False))
    ok(take("Zorbium pill", 2, holds=holds(100)))
    assert thing("Zorbium").followed == "no"


# ---------------------------------------------------------------- putting one right

def test_a_join_an_edit_and_an_undo_by_the_call_an_ai_has(send, take, thing, edit):
    ok(take("Zorb pill", 1, holds=holds(100)))
    out = ok(take("Zorb tab", 1))
    assert out["note"].endswith("Only on their yes, join the 2 names: edit_entry, kind thing.")
    [new] = out["new"]  # the answer gives what the join asks for
    joined = ok(send("edit_entry", kind="thing", entry_id=new["id"], revision=new["revision"], details={"same_as": "Zorb pill"}))
    assert joined["changed"] == ["same_as"] and joined["summary"] == "Something you track changed: joined to Zorb pill."
    assert thing("Zorb tab", "own").same_as == thing("Zorb pill", "own").id
    parted = ok(edit("Zorb tab", "own", same_as=None))
    assert parted["changed"] == ["same_as"] and thing("Zorb tab", "own").same_as is None
    at = thing("Zorb tab", "own")
    back = ok(send("restore_entry", kind="thing", entry_id=at.id, revision=at.revision, undo_edit=True))
    assert back["undone"] is True and thing("Zorb tab", "own").same_as == thing("Zorb pill", "own").id
    at = thing("Zorb tab", "own")
    again = ok(send("restore_entry", kind="thing", entry_id=at.id, revision=at.revision, undo_edit=True))
    assert again["duplicate"] is True and thing("Zorb tab", "own").revision == at.revision


def test_an_edit_of_several_is_1_version_and_all_or_none(send, take, thing, edit):
    ok(take("Zorb pill", 1, holds=holds(100)))
    was = thing("Zorb pill", "own")
    out = ok(edit("Zorb pill", "own", name="Morning Zorb", form="tablet", holds=holds(150)))
    assert out["changed"] == ["name", "form", "holds"] and thing("Morning Zorb", "own").revision == was.revision + 1
    assert out["summary"] == ("Something you track changed: name from Zorb pill to Morning Zorb. form set to tablet. "
                              "Zorbium from 100 mg to 150 mg.")
    at = thing("Morning Zorb", "own")
    bad = edit("Morning Zorb", "own", name="Evening Zorb", same_as="Nobody has this")
    assert bad["error"] == "not_found" and (thing("Morning Zorb", "own").revision, at.name) == (at.revision, "Morning Zorb")
    ok(send("restore_entry", kind="thing", entry_id=at.id, revision=at.revision, undo_edit=True))
    after = thing("Zorb pill", "own")
    assert (after.unit, [a.value for a in every(Amount, send.uid) if a.holder_id == after.id]) == (None, [100])


def test_a_label_that_comes_later_counts_from_then_on_and_the_answer_says_so(send, take, edit):
    first = ok(take("Zorb pill", 1, holds=holds(100, source="estimate")))
    out = ok(edit("Zorb pill", "own", holds=holds(200)))
    assert out["note"] == "1 logged before now keeps the amount from then."
    assert total(send.uid, first["id"])[0][0] == 100
    later = ok(take("Zorb pill", 1, more={"allow_repeat": True}))
    assert total(send.uid, later["id"])[0][0] == 200


def test_an_edit_with_no_amount_keeps_the_figure_and_says_so(send, take, edit):
    entry = ok(take("Zorb pill", 1, holds=holds(200)))
    says = "Zorbium stays 200 mg, since no amount came. If it is not known any more, send from: none."
    bare = [{"name": "Zorbium", "unit": "mg"}]
    out = ok(edit("Zorb pill", "own", holds=bare))
    assert out["changed"] == [] and out["note"] == says
    out = ok(send("edit_entry", kind="taken", entry_id=entry["id"], revision=1, details={"holds": bare}))
    assert out["changed"] == [] and out["note"] == says and total(send.uid, entry["id"])[0][0] == 200
    out = ok(send("edit_entry", kind="taken", entry_id=entry["id"], revision=1, details={"holds": [{**bare[0], "from": "none"}]}))
    assert out["changed"] == ["holds"] and total(send.uid, entry["id"])[0][:2] == (None, "none")


def test_what_one_time_held_is_put_right_and_undone_in_1_step(send, take, thing):
    entry = ok(take("Zorb pill", 2, holds=holds(100)))
    out = ok(send("edit_entry", kind="taken", entry_id=entry["id"], revision=1, notes="late",
                  details={"holds": holds(500), "per": 2}))
    assert out["changed"] == ["notes", "holds"] and out["after"]["revision"] == 2 and total(send.uid, entry["id"])[0][0] == 500
    assert "Zorbium from 200 mg to 500 mg" in out["summary"]
    back = ok(send("restore_entry", kind="taken", entry_id=entry["id"], revision=2, undo_edit=True))
    assert back["undone"] is True and total(send.uid, entry["id"])[0][0] == 200
    alone = send("edit_entry", kind="taken", entry_id=entry["id"], revision=3, details={"per": 2})
    assert alone["error"] == "invalid_field" and alone["message"] == "per was sent with no holds."


def test_a_food_s_own_number_on_an_edit_is_left_out_and_named(send, take, edit):
    ok(take("Zorb pill", 1, holds=holds(100)))
    out = ok(edit("Zorb pill", "own", holds=[*holds(150), *holds(5, "kcal", "calories")]))
    assert "5 kcal was left out. Spotter counts these only on food entries." in out["note"]


def test_a_field_nobody_knows_is_refused_and_the_unit_of_what_is_held_stays(send, take, edit, thing):
    ok(take("Zorb pill", 1, holds=holds(100)))
    out = edit("Zorbium", count=3)
    assert out["error"] == "invalid_field" and "In details, thing takes: name, same_as, follow, form, holds, per." in out["fix"]
    out = edit("Zorbium", form="mcg")
    assert out["error"] == "unit_kept" and thing("Zorbium").unit == "mg"


# ---------------------------------------------------------------- deleting one, and its name used again

def test_a_deleted_name_comes_back_and_the_answer_says_so(send, take, drop, thing):
    first = ok(take("Zorbium pill", 1, holds=holds(100)))
    gone = ok(drop("Zorbium"))
    assert gone["deleted"] is True
    assert gone["note"] == ("Zorbium was deleted. The 1 entry that held it is kept, and no total counts it now. Logging Zorbium again "
                            "brings it back.")
    out = ok(take("Quell pill", 1, holds=holds(5)))
    assert "Zorbium was deleted before and is back. It is kept in mg and is tracked. Its earlier entries count again." in out["note"]
    assert thing("Zorbium").deleted_at is None and total(send.uid, first["id"])[0][0] == 100
    gone = ok(drop("Zorbium pill", "own"))
    assert gone["note"] == ("Zorbium pill was deleted. Its 1 entry is kept, and what it holds still counts. Logging it again brings it "
                            "back.")
    out = ok(take("Zorbium pill", 1, more={"allow_repeat": True}))
    assert "Zorbium pill was deleted before and is back." in out["note"]


def test_no_sentence_on_entries_is_said_where_there_are_none(send, drop):
    ok(start(send, follow=False, unit="mg"))
    assert ok(drop("Zorbium"))["note"] == "Zorbium was deleted. Logging Zorbium again brings it back."
    out = ok(start(send, follow=False))
    assert out["note"] == "Zorbium was deleted before and is back. It is kept in mg."


def test_a_thing_in_use_is_not_deleted_and_nothing_is_previewed(send, take, edit, thing):
    ok(take("Zorb pill", 1))
    ok(take("Zorb tab", 1))
    ok(edit("Zorb tab", "own", same_as="Zorb pill"))
    at = thing("Zorb pill", "own")
    out = send("delete_entry", kind="thing", entry_id=at.id, revision=at.revision)
    assert out["error"] == "in_use" and out["message"] == "Zorb pill cannot be deleted: another is joined to it."


def test_an_account_that_confirms_on_a_page_deletes_it_there(client):  # noqa: F811
    sign_in(client)
    uid = only_user().id
    kept = tracked.start(uid, {"name": "Zorbium", "unit": "mg"}, "web")
    page = client.get(f"/entries/thing/{kept['id']}/delete").text
    assert "Delete this?" in page and "Zorbium: kept in mg, tracked in food and in what they take." in page
    revision = re.search(r'name="revision" value="(\d+)"', page).group(1)
    done = post(client, f"/entries/thing/{kept['id']}/delete", revision=revision)
    assert done.status_code == 303
    assert "Something you track deleted." in client.get(location(done), follow_redirects=True).text
    assert services.get_entry(uid, "thing", kept["id"])["error"] == "not_found"


def test_several_in_one_call_say_what_is_new_with_its_id(send):
    out = ok(send(items=[{"kind": "thing", "details": {"name": "Zorbium", "unit": "mg"}},
                         {"kind": "taken", "details": {"name": "Quell pill", "count": 1}}]))
    assert [row["kind"] for row in out["results"]] == ["thing", "taken"] and [row["new"][0]["name"] for row in out["results"]] == [
        "Zorbium", "Quell pill"]
    assert len(every(Tally, send.uid)) == 1


@pytest.mark.parametrize("kind", ["thing", "taken"])
def test_another_person_s_id_answers_as_one_that_is_not_there_and_changes_nothing(make_user, kind):
    a, b = make_user(subject="user_A"), make_user(subject="user_B")
    logged = taken.log(b.id, {"name": "B's pill", "count": 1, "holds": holds(100)}, "claude")
    at = logged["id"] if kind == "taken" else logged["new"][0]["id"]

    def of_b() -> list[dict]:
        return [{c.name: getattr(row, c.key) for c in model.__table__.columns}
                for model in (Thing, ThingName, Tally, Amount) for row in every(model, b.id)]
    edits = {"thing": {"name": "A was here", "follow": False, "holds": holds(5)}, "taken": {"notes": "A was here", "holds": holds(5)}}[kind]
    calls = (lambda each: services.get_entry(a.id, kind, each), lambda each: services.edit_entry(a.id, kind, each, edits, "claude"),
             lambda each: services.delete_entry(a.id, kind, each), lambda each: services.restore_entry(a.id, kind, each),
             lambda each: services.restore_entry(a.id, kind, each, undo_edit=True))
    for gone in (False, True):
        if gone:
            assert services.delete_entry(b.id, kind, at)["deleted"] is True
        before = of_b()
        for call in calls:
            assert call(at) == call(10 ** 9) and call(at)["error"] == "not_found"
        assert of_b() == before
    mine = taken.log(a.id, {"name": "A's pill", "count": 1}, "claude")["new"][0]["id"]
    joined = services.edit_entry(a.id, "thing", mine, {"same_as": logged["new"][0]["id"]}, "claude")
    assert joined["error"] == "not_found" and of_b() == before


def test_the_guide_says_what_a_thing_takes(send):
    page = ok(send("guide", topic="thing"))
    assert set(page["details"]["properties"]) == {"name", "follow", "unit"} and "same_as" in page["how"]

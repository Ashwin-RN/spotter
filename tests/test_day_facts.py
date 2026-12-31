"""What a person says of a day (contract figures-phase-1, 1a), through the app's own MCP endpoint with every store
switched, and in the services below it: said, read, changed, undone, taken out, exported and erased. Synthetic data only;
no network."""
import csv
import io
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import agent_text, db, fitness_store, log_shape, mcp_schemas, reading, services, shape_store, shapes
from app.models import User
from app.services import day_facts, entries
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import DAY, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log


def ago(n: int) -> str:
    return (DAY - timedelta(days=n)).isoformat()


@pytest.fixture
def send(site):
    client, token, uid, _ = site
    raw(client, token, "whoami")

    def sent(function, **arguments):
        return call(client, token, function, **arguments)
    sent.uid, sent.client, sent.token = uid, client, token
    sent.day = lambda n=0: ok(sent("get_log", date=ago(n)))["days"][0]
    return sent


def say(send, state, n=0, about=None, **more):
    details = {"state": state, **({"about": about} if about else {})}
    return ok(send("log", kind="day", date=ago(n), details=details, **more))


def rows(uid=None):
    Said = shape_store.DayFact
    with db.new_session() as s:
        query = select(Said).order_by(Said.id)
        return list(s.scalars(query if uid is None else query.where(Said.user_id == uid)))


def lift(send, n=0):
    return ok(send("log", kind="lifts", date=ago(n), parts=[{"movement": "squat", "weight": 100, "reps": 5}]))


def eat(send, kcal=500, n=0):
    return ok(send("log", kind="food", date=ago(n), details={"entries": [{"description": "rice", "kcal": kcal}]}))


# ---------------------------------------------------------------- saying it, and reading it back

@pytest.mark.parametrize("kind", shapes.of(shapes.DAY), ids=lambda kind: kind.name)
def test_every_state_of_every_kind_is_kept_as_said_and_read_back_on_its_day(send, kind):
    for n, state in enumerate(kind.states):
        out = say(send, state.word, n, about=kind.name)
        assert (out["kind"], out["duplicate"], out["replaced"]) == ("day", False, None)
        assert (out["entry"]["about"], out["entry"]["state"]) == (kind.name, state.word)
        assert state.shown in out["summary"]
        [held] = send.day(n)["kind_of_day"]
        assert (held["id"], held["about"], held["state"], held["shown"]) == (out["id"], kind.name, state.word, state.shown)


def test_a_day_nobody_spoke_of_says_nothing_of_itself(send):
    lift(send)
    day = send.day()
    assert "kind_of_day" not in day and "rest" not in day["summary"].casefold()
    with db.new_session() as s:
        assert day_facts.said(s, send.uid, DAY - timedelta(days=30), DAY) == {k.name: {} for k in shapes.of(shapes.DAY)}


def test_the_seam_gives_live_answers_by_kind_and_day_within_the_range(send):
    say(send, "rest", 1), say(send, "missed", 3), say(send, "all", 1), say(send, "part", 9)
    gone = say(send, "nothing", 2)
    ok(send("edit_entry", kind="day", entry_id=gone["id"], revision=1, state="part"))
    with db.session_scope() as s:
        s.get(shape_store.DayFact, gone["id"]).deleted_at = db.utcnow()
    with db.new_session() as s:
        assert day_facts.said(s, send.uid, DAY - timedelta(days=5), DAY) == {
            **{kind.name: {} for kind in shapes.of(shapes.DAY)},
            "food": {DAY - timedelta(days=1): "all"},
            "training": {DAY - timedelta(days=1): "rest", DAY - timedelta(days=3): "missed"}}


def test_a_state_of_one_kind_needs_no_about_and_another_word_for_it_is_read(send):
    assert say(send, "rest day")["entry"]["state"] == "rest"
    assert say(send, "Skipped", 1)["entry"]["state"] == "missed"
    assert say(send, "everything", 1)["entry"] | {} != {} and rows()[-1].word == "all"
    assert say(send, "fasted", 2)["entry"]["about"] == "food"


@pytest.mark.parametrize("details, field, said", [
    ({}, "details.state", "state is missing"), ({"about": "food"}, "details.state", "state is missing"),
    ({"about": "food", "state": "rest"}, "details.state", "not one that food takes"),
    ({"about": "mood", "state": "all"}, "details.about", "not a kind of day"),
    ({"state": "sad"}, "details.about", "does not say which kind"),
    ({"state": "rest", "colour": "red"}, "details.colour", "not a field day takes")])
def test_what_does_not_say_one_thing_is_asked_for_and_nothing_is_written(send, details, field, said):
    out = send("log", kind="day", details=details)
    assert out["error"] in ("missing_field", "invalid_field") and said in out["message"] and out["field"] == field
    assert "all" in out["fix"] or "guide" in out["fix"]
    assert rows() == []


def test_a_day_to_come_and_parts_are_refused(send):
    assert send("log", kind="day", date=(DAY + timedelta(days=1)).isoformat(), details={"state": "rest"})["error"] == "date_in_future"
    out = send("log", kind="day", parts=[{"movement": "squat"}], details={"state": "rest"})
    assert "takes no parts" in out["message"] and rows() == []


# ---------------------------------------------------------------- one answer a day and kind

def test_the_same_answer_again_writes_nothing_and_another_is_refused_and_the_first_stands(send):
    first = say(send, "rest", 1)
    again = say(send, "day off", 1)
    assert again["duplicate"] and again["id"] == first["id"] and "Already logged" in again["summary"] and len(rows()) == 1
    other = send("log", kind="day", date=ago(1), details={"state": "missed"})
    assert other["error"] == "day_taken" and other["entry_id"] == first["id"] and other["entry"]["state"] == "rest"
    assert [(r.word, r.deleted_at is None) for r in rows()] == [("rest", True)]
    say(send, "all", 1)  # another kind of the same day stands beside it
    assert [x["state"] for x in send.day(1)["kind_of_day"]] == ["all", "rest"]


def say_after(send, first, state, n):
    """Another answer for a day, once the first is deleted: a log takes no place."""
    ok(services.delete_entry(send.uid, "day", first["id"], "web"))
    return say(send, state, n)


def test_restore_swaps_the_two_back(send):
    first = say(send, "rest", 1)
    other = say_after(send, first, "missed", 1)
    out = ok(send("restore_entry", kind="day", entry_id=first["id"], revision=2))
    assert out["restored"] and [r["id"] for r in out["replaced"]] == [other["id"]]
    assert [x["state"] for x in send.day(1)["kind_of_day"]] == ["rest"]


def test_an_answer_set_aside_moves_to_its_next_revision(send):
    first = say(send, "rest", 1)
    say_after(send, first, "missed", 1)
    assert [r.revision for r in rows()] == [2, 1]
    refused = send("restore_entry", kind="day", entry_id=first["id"], revision=1)
    assert refused["error"] == "stale_revision" and [r.deleted_at is None for r in rows()] == [False, True]
    out = ok(send("restore_entry", kind="day", entry_id=first["id"], revision=2))
    assert [r.revision for r in rows()] == [3, 2] and out["replaced"][0]["revision"] == 2


# ---------------------------------------------------------------- the record of the day wins, and both are said

def test_a_workout_logged_that_day_wins_over_rest_and_the_answer_names_the_two(send):
    lift(send, 1)
    out = say(send, "rest", 1)
    assert "rest day" in out["summary"] and "Training is logged that day" in out["summary"]
    [held] = send.day(1)["kind_of_day"]
    assert held["state"] == "rest" and "counts as a training day" in held["note"]  # kept as said
    assert "Rest day. Training is logged that day" in send.day(1)["summary"]


def test_rest_said_first_and_a_workout_after_is_said_by_every_read_of_the_day(send):
    say(send, "missed", 1)
    assert "note" not in send.day(1)["kind_of_day"][0]
    said = "Wed 16 Dec was marked missed workout. Training is logged that day, so it counts as a training day, not as missed."
    assert said in lift(send, 1)["summary"] and "was marked" not in eat(send, 500, 1)["summary"]
    assert "was marked" not in lift(send, 2)["summary"]
    assert "not as missed" in send.day(1)["kind_of_day"][0]["note"]


def test_all_with_no_food_logged_is_kept_and_its_calories_are_not_known(send):
    out = say(send, "all", 1)
    assert "its calories are not known" in out["summary"]
    day = send.day(1)
    assert day["kind_of_day"][0]["state"] == "all" and not any(day["food"]["meals"].values())
    assert "not known" in day["summary"] and "0 kcal" not in day["summary"]


def test_nothing_eaten_with_food_logged_is_kept_and_does_not_count_as_nothing(send):
    eat(send, 300, 1)
    assert "not counted as a day of nothing eaten" in say(send, "nothing", 1)["summary"]
    assert send.day(1)["kind_of_day"][0]["state"] == "nothing"
    assert "note" not in say(send, "nothing", 2) and "note" not in send.day(2)["kind_of_day"][0]


# ---------------------------------------------------------------- items, edit, delete, undo

def test_several_days_go_in_one_call_beside_other_entries(send):
    out = ok(send("log", items=[
        {"kind": "day", "date": ago(1), "details": {"state": "rest"}},
        {"kind": "day", "date": ago(2), "details": {"about": "food", "state": "all"}, "notes": "a feast"},
        {"kind": "bodyweight", "details": {"weight": 80}},
        {"kind": "day", "date": ago(3), "details": {"state": "missed"}}]))
    assert [r["kind"] for r in out["results"]] == ["day", "day", "bodyweight", "day"]
    assert "rest day" in out["results"][0]["summary"] and "4 entries written over 4 days." in out["summary"]
    assert send.day(2)["kind_of_day"][0]["notes"] == "a feast"


def test_a_call_of_several_says_once_what_a_day_was_marked_against_its_record(send):
    say(send, "rest", 1)
    out = ok(send("log", items=[
        {"kind": "lifts", "date": ago(1), "parts": [{"movement": "squat", "weight": 100, "reps": n} for n in (5, 4)]},
        {"kind": "bodyweight", "date": ago(1), "details": {"weight": 80}},
        {"kind": "day", "date": ago(1), "details": {"about": "food", "state": "part"}}]))
    assert out["summary"].count("Wed 16 Dec was marked rest day. Training is logged that day") == 1
    assert "was marked" not in ok(send("log", items=[{"kind": "bodyweight", "date": ago(1), "details": {"weight": 81}}]))["summary"]


def test_two_answers_for_one_day_in_one_call_are_refused_whole(send):
    out = send("log", items=[{"kind": "day", "details": {"state": "rest"}}, {"kind": "day", "details": {"state": "missed"}}])
    assert "items[0]" in out["message"] and "a day holds one" in out["message"] and rows() == []


def test_an_edit_changes_the_state_the_date_and_the_notes_and_is_undone(send):
    first = say(send, "rest", 1, notes="sore")
    out = ok(send("edit_entry", kind="day", entry_id=first["id"], revision=1, state="missed", date=ago(2), notes=None))
    assert out["changed"] == ["date", "state", "notes"] and "rest day to missed workout" in out["summary"]
    assert "kind_of_day" not in send.day(1)
    [held] = send.day(2)["kind_of_day"]
    assert (held["state"], held["revision"], "notes" in held) == ("missed", 2, False)
    back = ok(send("restore_entry", kind="day", entry_id=first["id"], revision=2, undo_edit=True))
    assert back["undone"] and back["entry"]["state"] == "rest" and back["entry"]["notes"] == "sore"
    assert send.day(1)["kind_of_day"][0]["state"] == "rest"
    assert ok(send("log", kind="day", date=ago(1), details={"state": "rest"}))["duplicate"]


def test_an_edit_onto_a_day_that_has_an_answer_is_refused_and_so_is_an_undo(send):
    one, two = say(send, "rest", 1), say(send, "missed", 2)
    out = send("edit_entry", kind="day", entry_id=one["id"], revision=1, date=ago(2))
    assert out["error"] == "day_taken" and out["entry_id"] == two["id"]
    ok(send("edit_entry", kind="day", entry_id=one["id"], revision=1, date=ago(3)))
    three = say(send, "missed", 1)
    out = send("restore_entry", kind="day", entry_id=one["id"], revision=2, undo_edit=True)
    assert out["error"] == "day_taken" and out["entry_id"] == three["id"]
    assert send.day(3)["kind_of_day"][0]["state"] == "rest"


def test_an_edit_takes_no_other_kinds_state_and_no_other_field(send):
    one = say(send, "rest", 1)
    assert "not one that training takes" in send("edit_entry", kind="day", entry_id=one["id"], revision=1, state="all")["message"]
    out = send("edit_entry", kind="day", entry_id=one["id"], revision=1, kcal=5)
    assert out["error"] == "invalid_field" and rows()[0].revision == 1


def test_no_revision_or_an_old_one_answers_the_entry_as_it_stands(send):
    one = say(send, "rest", 1)
    out = send("edit_entry", kind="day", entry_id=one["id"], state="missed")
    assert out["entry"]["state"] == "rest" and out["revision"] == 1 and rows()[0].word == "rest"
    ok(send("edit_entry", kind="day", entry_id=one["id"], revision=1, state="missed"))
    assert send("edit_entry", kind="day", entry_id=one["id"], revision=1, state="rest")["entry"]["state"] == "missed"


def test_delete_previews_in_words_and_restore_brings_it_back(send):
    one = say(send, "rest", 1)
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        user.claude_can, user.delete_in_chat = "log_delete", True
    shown = ok(send("delete_entry", kind="day", entry_id=one["id"], revision=1))
    assert not shown["deleted"] and "Rest day." in shown["summary"] and rows()[0].deleted_at is None
    ok(send("delete_entry", kind="day", entry_id=one["id"], revision=1, confirm=shown["confirm"]))
    assert "kind_of_day" not in send.day(1)
    ok(send("restore_entry", kind="day", entry_id=one["id"], revision=rows()[0].revision))
    assert send.day(1)["kind_of_day"][0]["state"] == "rest"


# ---------------------------------------------------------------- one person's alone

def test_one_person_never_reaches_anothers_day(send, make_user):
    mine = say(send, "rest", 1)
    other = make_user(subject="user_other", email="other@example.com")
    services.update_settings(other.id, {"time_zone": "UTC"}, "web")
    with db.new_session() as s:
        assert day_facts.said(s, other.id) == {k.name: {} for k in shapes.of(shapes.DAY)}
        assert day_facts.of_days(s, other.id, DAY - timedelta(days=9), DAY) == []
    assert services.edit_entry(other.id, "day", mine["id"], {"revision": 1, "state": "missed"}, "web")["error"] == "not_found"
    assert services.delete_entry(other.id, "day", mine["id"], "web")["error"] == "not_found"
    assert services.restore_entry(other.id, "day", mine["id"], "web")["error"] == "not_found"
    assert services.get_data(other.id, {"area": "days_said"})["rows"] == []
    day_facts.log_day(other.id, {"state": "missed", "date": ago(1)}, "web")  # the same day and kind, theirs
    assert {(r.user_id, r.word) for r in rows() if r.deleted_at is None} == {(send.uid, "rest"), (other.id, "missed")}


# ---------------------------------------------------------------- get_data, the export

def test_get_data_has_an_area_of_its_own_and_what_is_logged_names_it(send):
    say(send, "rest", 1), say(send, "missed", 3), say(send, "all", 3)
    logged = ok(send("what_is_logged"))
    [area] = [a for a in logged["areas"] if a["area"] == "days_said"]
    assert area["entries"] == 3 and "3 entries" in logged["summary"]
    out = ok(send("get_data", area="days_said", filters={"about": "training"}, group_by=["state"], totals={"days_said": ["count"]}))
    assert out["columns"] == ["state", "days_said_count"] and sorted(out["rows"]) == [["missed", 1], ["rest", 1]]
    out = ok(send("get_data", area="days_said", filters={"state": "day off"}))
    assert [dict(zip(out["columns"], row))["date"] for row in out["rows"]] == [ago(1)]
    assert "takes" in send("get_data", area="days_said", filters={"state": "blue"})["fix"]


def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def test_the_export_holds_every_answer_the_deleted_ones_and_the_versions(send):
    say_after(send, say(send, "rest", 1, notes="=sore"), "missed", 1)
    ok(send("edit_entry", kind="day", entry_id=rows()[-1].id, revision=1, state="trained"))
    files = services.export_data(send.uid)["files"]
    held = table(files["day_facts.csv"])
    assert [(r["kind"], r["about"], r["state"], r["date"], r["deleted_at"] != "") for r in held] == [
        ("day", "training", "rest", ago(1), True), ("day", "training", "trained", ago(1), False)]
    assert held[0]["notes"] == "'=sore" and "user_id" not in held[0]
    assert [r["kind"] for r in table(files["fitness_revisions.csv"])] == ["day"]
    assert "questions_asked.csv" not in files and "day_facts.csv" in files["README.txt"]


def test_a_question_asked_is_in_the_export_only_when_there_is_one(send):
    with db.session_scope() as s:
        s.add(shape_store.QuestionAsked(user_id=send.uid, name="food", about_date=DAY, asked_on=DAY, created_at=db.utcnow()))
    files = services.export_data(send.uid)["files"]
    [asked] = table(files["questions_asked.csv"])
    assert (asked["question"], asked["about_date"], asked["answered"]) == ("food", DAY.isoformat(), "")
    assert "questions_asked.csv" in files["README.txt"]


def test_a_question_asked_of_one_person_is_in_no_other_ones_export(send, make_user):
    other = make_user(time_zone="UTC").id
    with db.session_scope() as s:
        s.add(shape_store.QuestionAsked(user_id=other, name="food", about_date=DAY, asked_on=DAY, created_at=db.utcnow()))
    assert "questions_asked.csv" not in services.export_data(send.uid)["files"]
    assert "questions_asked.csv" in services.export_data(other)["files"]


def test_the_call_log_names_the_fields_and_never_what_was_said(send):
    from app.models import CallLog
    entry = say(send, "rest", 1, notes="sore")
    ok(send("edit_entry", kind="day", entry_id=entry["id"], revision=1, state="missed"))
    ok(send("log", items=[{"kind": "day", "details": {"state": "all"}}]))
    with db.new_session() as s:
        rows_ = list(s.execute(select(CallLog.function, CallLog.tried).where(CallLog.function.in_(("log", "edit_entry")))
                               .order_by(CallLog.id)))
    assert [tuple(row) for row in rows_] == [
        ("log", "date details{state} kind notes"), ("edit_entry", "entry_id kind=day revision state"),
        ("log", "items[1]{details,kind} items.kind{day=1}")]


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_date_is_refused_through_the_call_and_the_service(send, blank):
    entry = say(send, "rest", 1)
    out = send("edit_entry", kind="day", entry_id=entry["id"], revision=1, date=blank, state="missed")
    assert out["error"] == "invalid_date" and "date is empty." in out["message"], out
    alone = entries.edit_entry(send.uid, "day", entry["id"], {"date": blank}, "web")
    assert alone["error"] == "invalid_date" and "date is empty." in alone["message"], alone
    assert send.day(1)["kind_of_day"][0]["state"] == "rest"


# ---------------------------------------------------------------- the one list

def test_the_door_the_reader_and_the_schemas_take_the_shapes_that_have_a_kind():
    assert tuple(log_shape.SHAPE_DETAILS) == shapes.in_use() == tuple(mcp_schemas.SHAPE_ARGUMENTS)
    assert tuple(mcp_schemas.SHAPE_RESULTS) == shapes.in_use() and set(shapes.in_use()) <= set(entries._deletable())
    for shape, fields in log_shape.SHAPE_DETAILS.items():
        assert set(fields) <= set(mcp_schemas.SHAPE_ARGUMENTS[shape].model_fields)
        assert agent_text.guide_answer({"topic": shape}, None)["topic"] == shape
    assert {kind.record for kind in shapes.of(shapes.DAY)} - {None} <= set(day_facts.RECORDS)


def test_every_word_of_a_kind_is_read_as_one_state_of_it_and_no_two_kinds_share_a_name():
    names = [shapes.key(kind.name) for kind in shapes.KINDS]
    assert len(set(names)) == len(names) and all(len(kind.name) <= 32 for kind in shapes.KINDS)
    for kind in shapes.of(shapes.DAY):
        said = [shapes.key(word) for one in kind.states for word in {one.word, *one.others}]
        assert len(set(said)) == len(said), kind.name
        for one in kind.states:
            assert (one.logged is None) == (one.clash == "") and shapes.state(kind, one.word) is one
            assert reading.word("day", "state", one.word) in (one.word, None)


def test_the_words_of_every_kind_reach_log_edit_guide_and_get_data(send):
    tools = listed(send.client, send.token)
    log = tools["log"]["inputSchema"]["properties"]
    guide = ok(send("guide", topic="day"))
    assert "day" in [k["kind"] for k in ok(send("guide", topic="log"))["kinds"]]
    details = next(o for o in log["details"]["anyOf"] if o.get("type") == "object")["properties"]
    for kind in shapes.of(shapes.DAY):
        assert kind.name in details["about"]["description"] and kind.meaning in log["kind"]["description"]
        assert kind.name in guide["details"]["properties"]["about"]["enum"]
        for one in kind.states:
            assert one.word in details["state"]["description"] and one.when in guide["details"]["properties"]["state"]["description"]
            assert one.word in tools["edit_entry"]["inputSchema"]["properties"]["state"]["description"]
    assert "days_said by about, state" in tools["get_data"]["inputSchema"]["properties"]["area"]["description"]

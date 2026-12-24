"""One answer shape (Stage 8, package B), on the surface with every store switched: each write's answer carries kind,
id, revision at the top (the same number as its entry's own) and summary where it has them, and each read keeps its
body and has summary; every answer fits the result schema the server publishes for it (call checks that). The fixed
private save and not_allowed answers gain nothing on any path. get_data's published result is strict: rows, notes or
results, never a mix. With five stores switched and notes not, nothing changes. Synthetic data only; no network."""

import json
from datetime import timedelta

import jsonschema
import pytest

from app import answer_shape, config, context_precision, db
from app.mcp_schemas import GetDataResult, shaped, with_queries
from app.services import memory, weight
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call, lifted, listed
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, DETAILS, SHOULDER, _use, choose, ok, person, raw, save, site, switched,
)
from tests.test_rebirth_plans import DAYS, PULL, PUSH, WRITERS as PLAN_WRITERS, _migrated, _switch
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ENTRIES = ("after", "entry", "session", "weigh_in", "measurement", "note", "goal", "food", "routine", "program")


def own_revision(answer: dict):
    """The revision of the answer's own entry, as the answer nests it."""
    for key in ENTRIES:
        entry = answer.get(key)
        if isinstance(entry, dict) and "revision" in entry and entry.get("id") in (None, answer["id"]):
            return entry["revision"]
    entries = answer.get("entries") or []
    if len(entries) == 1 and "revision" in entries[0]:
        return entries[0]["revision"]
    return None


def shaped_write(answer: dict) -> dict:
    """A write's answer in the one shape: kind, id, summary, and revision equal to its entry's own when it has one."""
    assert "error" not in answer and "errors" not in answer, answer
    assert isinstance(answer["kind"], str) and type(answer["id"]) is int, answer
    assert isinstance(answer["summary"], str) and answer["summary"], answer
    nested = own_revision(answer)
    if nested is not None:
        assert answer["revision"] == nested, answer
    return answer


def test_every_write_answer_carries_kind_id_revision_and_summary_and_fits_its_published_schema(site):
    client, token, uid, _ = site
    lifts = shaped_write(call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5))))
    assert lifts["revision"] == lifts["session"]["revision"] if "session" in lifts else lifts["revision"] == 1
    weigh = shaped_write(call(client, token, "log", kind="bodyweight", details={"mode": "reading", "kg": 80.2}))
    assert weigh["revision"] >= 1
    shaped_write(call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30}]))
    shaped_write(call(client, token, "log", kind="steps", details={"value": 4000}))
    food = shaped_write(call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120))
    eaten = shaped_write(call(client, token, "log", kind="food",
                              details={"entries": [{"saved_food_id": food["food"]["id"], "servings": 2}]}))
    assert eaten["id"] == eaten["ids"][0] and eaten["revision"] == eaten["entries"][0]["revision"]
    two = call(client, token, "log", kind="food", details={"entries": [
        {"saved_food_id": food["food"]["id"], "servings": 1}, {"description": "Dal", "kcal": 200}]})
    assert len(two["ids"]) == 2 and "id" not in two and "revision" not in two and two["summary"]
    goal = shaped_write(call(client, token, "set_goal", kind="bodyweight", target_value=75,
                             target_date="2027-03-31", start_value=80))
    assert goal["summary"] == "Goal saved." and goal["revision"] == goal["goal"]["revision"]
    push = shaped_write(call(client, token, "save_routine", name="Push day", lifts=PUSH))
    shaped_write(call(client, token, "save_routine", name="Pull day", lifts=PULL))
    shaped_write(call(client, token, "save_program", name="Upper", start_on="2026-12-14",
                      blocks=[{"weeks": 8, "days": DAYS}]))
    edited = shaped_write(call(client, token, "edit_entry", kind="lift_session", entry_id=lifts["id"], revision=1,
                               notes="Felt strong."))
    assert edited["changed"] and edited["revision"] == edited["after"]["revision"] == 2
    undone = shaped_write(call(client, token, "restore_entry", kind="lift_session", entry_id=lifts["id"],
                               undo_edit=True, revision=2))
    assert undone["revision"] == undone["entry"]["revision"]
    preview = shaped_write(call(client, token, "delete_entry", kind="routine", entry_id=push["id"],
                                revision=push["revision"]))
    assert preview["dry_run"] is True and preview["links"]["delete"]
    gone = ok(weight_delete(uid, "routine", push["id"], push["revision"]))
    back = shaped_write(call(client, token, "restore_entry", kind="routine", entry_id=push["id"],
                             revision=gone["entry"]["revision"]))
    assert back["restored"] is True and back["summary"] == "Restored."
    choose(uid, True, True)
    note = shaped_write(call(client, token, "log", kind="context", details=DETAILS))
    assert note["revision"] == 1
    settings = call(client, token, "update_settings", weight_unit="lb")
    assert "error" not in settings and settings["summary"]


def weight_delete(uid, kind, entry_id, revision):
    """The person's own delete on the page (by web): no preview, no link."""
    from app import services
    return services.delete_entry(uid, kind, entry_id, "web", revision=revision)


def test_a_food_entry_delete_preview_gains_a_summary_and_a_weigh_in_answers_as_record_precision_does(site):
    client, token, uid, _ = site
    meal = call(client, token, "log", kind="food", details={"entries": [{"description": "Dal", "kcal": 200}]})
    entry = meal["entries"][0]
    preview = shaped_write(call(client, token, "delete_entry", kind="food_entry", entry_id=entry["id"],
                                revision=entry["revision"]))
    assert preview["summary"] == "Nothing was deleted: this is a preview."
    by_precision = answer_shape.shape("log", context_precision.record(uid, kind="bodyweight", on=DAY.isoformat(),
                                                                      kg=80.4), True)
    by_log = call(client, token, "log", kind="bodyweight", date=(DAY - timedelta(days=2)).isoformat(),
                  details={"mode": "reading", "kg": 80.2})
    assert set(by_precision) == set(by_log) and by_precision["revision"] == by_precision["weigh_in"]["revision"]


READS = (("whoami", {}), ("list_exercises", {}), ("guide", {"kind": "lifts"}), ("get_log", {"days": 7}),
         ("get_progress", {}), ("get_trends", {}), ("get_goals", {}), ("get_routines", {}), ("what_is_logged", {}),
         ("find_food", {"query": "roti"}), ("get_data", {"area": "food"}), ("get_data", {"area": "context"}))


def test_every_read_keeps_its_body_and_has_a_summary(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    for function, arguments in READS:
        answer = call(client, token, function, **arguments)
        assert "error" not in answer, (function, answer)
        assert isinstance(answer.get("summary"), str) and answer["summary"], function
    log = call(client, token, "get_log", days=7)
    assert log["complete"] is (log["before"] is None)


def test_a_read_that_pages_says_complete_beside_its_cursor(site):
    client, token, uid, _ = site
    first = call(client, token, "get_log", days=7)
    assert first["before"] and first["complete"] is False
    choose(uid, True, True)
    for i in range(40):
        ok(save(uid, f"{i:02d} " + "x" * 900))
    page = call(client, token, "get_data", area="context")
    assert page["complete"] is False and page["cursor"]


def test_an_edit_restore_or_delete_over_chat_without_a_revision_changes_nothing(site):
    client, token, uid, _ = site
    item = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))["id"]
    for function, arguments in (("edit_entry", {"notes": "Late."}), ("restore_entry", {"undo_edit": True}),
                                ("delete_entry", {})):
        refused = call(client, token, function, kind="lift_session", entry_id=item, **arguments)
        assert (refused["error"], refused["field"]) == ("missing_field", "revision"), function
    log = call(client, token, "get_log", days=1)
    assert log["days"][0]["sessions"][0]["revision"] == 1 and not log["days"][0]["sessions"][0].get("notes")
    assert call(client, token, "edit_entry", kind="lift_session", entry_id=item, notes="Late.", revision=1)["changed"]


def test_the_private_save_and_not_allowed_gain_no_field_on_any_path(site):
    client, token, uid, _ = site
    fixed = json.dumps(memory.saved_privately(), separators=(",", ":"), ensure_ascii=False)
    refusal = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
    choose(uid, True, False)
    assert raw(client, token, "log", kind="context", details=DETAILS) == fixed
    assert raw(client, token, "log", kind="context", details=DETAILS, key="shape-private-01") == fixed
    assert raw(client, token, "log", kind="context", details=DETAILS, key="shape-private-01") == fixed  # kept
    assert raw(client, token, "get_data", area="context") == refusal
    assert raw(client, token, "edit_entry", kind="context", entry_id=1, revision=1, text="New.") == refusal
    choose(uid, False, False)
    assert raw(client, token, "log", kind="context", details=DETAILS) == refusal
    assert raw(client, token, "get_data", queries=[{"area": "context"}]) == json.dumps(
        {"results": [memory.not_allowed()]}, separators=(",", ":"), ensure_ascii=False)


def test_atomic_still_knows_a_private_save_by_its_exact_bytes():
    from app.answer_shape import shape
    private = memory.saved_privately()
    assert shape("log", private, True) is private
    assert shape("log", memory.not_allowed(), True) is not None
    assert shape("log", memory.not_allowed(), True) == memory.not_allowed()
    assert weight._json(shape("log", private, True)) == weight._json(memory.saved_privately())


def test_get_datas_published_result_is_strict(site):
    client, token, uid, _ = site
    schema = listed(client, token)["get_data"]["outputSchema"]
    assert [branch["title"] for branch in schema["oneOf"]] == ["rows", "notes", "markdown", "results"]
    notes = {"area": "context", "relevant": [], "returned": 0, "unread_constraints": 0, "complete": True,
             "summary": "0 notes on this page."}
    jsonschema.validate(notes, schema)
    jsonschema.validate({"results": []}, schema)
    rows = call(client, token, "get_data", area="food")
    for wrong in ({**rows, "relevant": []}, {**rows, "returned": 0}, {**notes, "columns": rows["columns"]},
                  {"area": "food", "summary": "x", "relevant": [], "returned": 0, "unread_constraints": 0,
                   "complete": True}, {k: v for k, v in notes.items() if k != "unread_constraints"},
                  {"results": [], "area": "food"}, {**rows, "area": "context"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(wrong, schema)
    model = with_queries(GetDataResult)
    for wrong in ({**notes, "columns": []}, {"area": "food", "summary": "x", "relevant": []}):
        with pytest.raises(ValueError):
            model.model_validate(wrong)


def test_the_shape_models_add_only_optional_fields():
    from app.mcp_schemas import RevisedLogFoodResult, SetGoalResult
    for base, write in ((RevisedLogFoodResult, True), (SetGoalResult, True)):
        model = shaped(base, write)
        assert set(base.model_fields) <= set(model.model_fields)
        assert all(not model.model_fields[name].is_required() for name in set(model.model_fields) - set(
            base.model_fields))
        assert shaped(model, write) is model


def test_with_five_stores_switched_and_notes_not_no_answer_or_schema_changes(tmp_path, monkeypatch, web_client):
    previous = config.get_settings()
    url = _migrated(tmp_path, "five-shapes.db")
    _switch(url)
    try:
        options, _ = _use(url, monkeypatch, PLAN_WRITERS)
        client = web_client(**options)
        sign_in(client)
        token = sign(claims(sub=only_user().subject), seed=False)
        tools = listed(client, token)
        assert "oneOf" not in tools["get_data"]["outputSchema"]
        assert "summary" not in tools["set_goal"]["outputSchema"]["properties"]
        for name in ("get_progress", "get_trends", "get_goals"):
            assert "context" not in tools[name]["inputSchema"]["properties"], name
            assert "context" not in tools[name]["outputSchema"]["properties"], name
        assert "complete" not in tools["get_log"]["outputSchema"]["properties"]
        goal = call(client, token, "set_goal", kind="bodyweight", target_value=75, target_date="2027-03-31",
                    start_value=80)
        assert "summary" not in goal and "revision" not in goal
        meal = call(client, token, "log", kind="food", details={"entries": [{"description": "Dal", "kcal": 200}]})
        assert "id" not in meal and "revision" not in meal
        assert "complete" not in call(client, token, "get_log", days=7)
        assert call(client, token, "get_trends", context=True)["error"] == "invalid_field"
        item = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))["id"]
        assert "error" not in call(client, token, "edit_entry", kind="lift_session", entry_id=item, notes="x")
    finally:
        db.dispose()
        config.use_settings(previous)

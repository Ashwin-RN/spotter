"""A change over chat with no revision, on the surface with every store switched (Stage 8, pick 5): edit_entry,
delete_entry and restore_entry sent with none change nothing and answer missing_field, field revision, with the entry
as it stands and its revision, so the next call can carry it. The answer comes only after the checks the call itself
makes: the delete switch, another account's id answered as an unknown one, and a note's two choices (keep off, or
keep on and share off: the one fixed refusal, never the note). A share turned off before the reply leaves no note in
it. With any store not switched, a call with none goes on as before. Synthetic data only; no network."""

import json

import jsonschema
import pytest
from sqlalchemy import select

from app import calllog, config, db, fitness_store, services
from app.memory_store import MemoryNote
from app.models import Base, User
from app.services import context_activity, entries, memory
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call, lifted, listed
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, DETAILS, SHOULDER, _use, choose, ok, raw, save, site, switched,
)
from tests.test_rebirth_plans import DAYS, PULL, PUSH, WRITERS as PLAN_WRITERS, _migrated, _switch
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FUNCTIONS = ("edit_entry", "delete_entry", "restore_entry")
REFUSAL_KEYS = ("error", "message", "fix", "field")
# What an edit changes, per kind that edit_entry takes.
EDITS = {"bodyweight": {"kg": 80.3}, "measurement": {"value": 59}, "lift_session": {"notes": "Late."},
         "cardio_entry": {"minutes": 35}, "climb": {"attempts": 4}, "food_entry": {"kcal": 250},
         "context": {"text": "Left shoulder better: light pressing only."}}
DELETES = ("bodyweight", "measurement", "lift_session", "cardio_entry", "climb", "food_entry", "saved_food", "routine",
           "program", "context")
# The tables a call through the assistant writes whatever it does: its own row, and the account's last_seen_at.
PER_CALL = ("call_log", "user")


def make(client, token, uid, kind) -> int:
    """One entry of a kind for the signed-in account, through the assistant's own calls: its id."""
    if kind == "bodyweight":
        return ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))["id"]
    if kind == "measurement":
        return ok(call(client, token, "log", kind="measurement", details={"kind": "resting_hr", "value": 58}))["id"]
    if kind == "lift_session":
        return ok(call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5))))["id"]
    if kind == "cardio_entry":
        return ok(call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30}]))["id"]
    if kind == "climb":
        made = context_activity.record_climb(uid, on=DAY, scale="V", grade="V4", attempts=3, completed=True,
                                             key="asked-climb-01", approved=True)
        assert made["status"] == "recorded", made
        return made["id"]
    if kind == "food_entry":
        meal = ok(call(client, token, "log", kind="food", details={"entries": [{"description": "Dal", "kcal": 200}]}))
        return meal["entries"][0]["id"]
    if kind == "saved_food":
        return ok(call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120))["id"]
    if kind == "goal":
        return ok(call(client, token, "set_goal", kind="bodyweight", target_value=75, target_date="2027-03-31",
                       start_value=80))["id"]
    if kind == "routine":
        return ok(call(client, token, "save_routine", name="Push day", lifts=PUSH))["id"]
    if kind == "program":
        ok(call(client, token, "save_routine", name="Push day", lifts=PUSH))
        ok(call(client, token, "save_routine", name="Pull day", lifts=PULL))
        return ok(call(client, token, "save_program", name="Upper", start_on="2026-12-14",
                       blocks=[{"weeks": 8, "days": DAYS}]))["id"]
    assert kind == "context"
    choose(uid, True, True)
    return ok(call(client, token, "log", kind="context", details=DETAILS))["id"]


def stored(kind, entry_id):
    """The row as the database holds it."""
    model = (MemoryNote if kind == "context" else fitness_store.PlanGoal if kind == "goal" else
             entries._deletable()[kind])
    with db.new_session() as s:
        return s.get(model, entry_id)


def snapshot() -> dict:
    """Every row of every table but the two each call writes: so a call that writes nothing leaves it the same."""
    with db.new_session() as s:
        return {t.name: sorted((tuple(row) for row in s.execute(select(t)).all()), key=repr)
                for t in Base.metadata.sorted_tables if t.name not in PER_CALL}


def fits(client, token, function, answer):
    """The answer past its four refusal fields fits the result schema the server publishes for the function: kind, id
    and revision as the schema has them, and entry as its entry (edit_entry's as its after, the entry as it is)."""
    schema = listed(client, token)[function]["outputSchema"]
    props = {**schema["properties"], "entry": schema["properties"]["after" if function == "edit_entry" else "entry"]}
    body = {k: v for k, v in answer.items() if k not in REFUSAL_KEYS}
    assert set(body) == {"kind", "id", "entry", "revision"}, body
    for key, value in body.items():
        jsonschema.validate(value, {**props[key], "$defs": schema.get("$defs", {})})


def asked(client, token, uid, function, kind, entry_id, **arguments) -> dict:
    """The call with no revision: missing_field, the entry as it stands and its revision, and nothing written."""
    before = snapshot()
    answer = call(client, token, function, kind=kind, entry_id=entry_id, **arguments)
    assert (answer["error"], answer["field"]) == ("missing_field", "revision"), answer
    row = stored(kind, entry_id)
    assert (answer["kind"], answer["id"]) == (kind, entry_id)
    assert answer["revision"] == answer["entry"]["revision"] == row.revision
    assert answer["entry"]["id"] == entry_id
    fits(client, token, function, answer)
    assert snapshot() == before
    stale = call(client, token, function, kind=kind, entry_id=entry_id, revision=answer["revision"] + 7, **arguments)
    assert stale["error"] == "stale_revision" and snapshot() == before
    return answer


# ---------------------------------------------------------------- each kind, each function

@pytest.mark.parametrize("kind", sorted(EDITS))
def test_an_edit_with_no_revision_gets_the_entry_and_its_revision_and_that_revision_edits(site, kind):
    client, token, uid, _ = site
    item = make(client, token, uid, kind)
    answer = asked(client, token, uid, "edit_entry", kind, item, **EDITS[kind])
    if kind == "context":
        assert answer["entry"]["text"] == SHOULDER
    done = ok(call(client, token, "edit_entry", kind=kind, entry_id=item, revision=answer["revision"], **EDITS[kind]))
    assert done["changed"] and done["revision"] == answer["revision"] + 1 == stored(kind, item).revision


@pytest.mark.parametrize("kind", DELETES)
def test_a_delete_with_no_revision_gets_the_entry_and_its_revision_and_that_revision_previews(site, kind):
    client, token, uid, _ = site
    item = make(client, token, uid, kind)
    answer = asked(client, token, uid, "delete_entry", kind, item)
    preview = ok(call(client, token, "delete_entry", kind=kind, entry_id=item, revision=answer["revision"]))
    assert preview["dry_run"] is True and preview["links"]["delete"] and preview["entry"] == answer["entry"]
    assert stored(kind, item).deleted_at is None


@pytest.mark.parametrize("kind", DELETES)
def test_a_restore_with_no_revision_gets_the_deleted_entry_and_its_revision_and_that_revision_restores(site, kind):
    client, token, uid, _ = site
    item = make(client, token, uid, kind)
    gone = ok(services.delete_entry(uid, kind, item, "web", revision=stored(kind, item).revision))
    assert gone["deleted"] is True
    answer = asked(client, token, uid, "restore_entry", kind, item)
    assert stored(kind, item).deleted_at is not None
    assert kind == "context" or answer["entry"]["deleted_at"]  # a note as answers show it has no deleted_at
    back = ok(call(client, token, "restore_entry", kind=kind, entry_id=item, revision=answer["revision"]))
    assert back["restored"] is True and stored(kind, item).deleted_at is None


@pytest.mark.parametrize("kind", ("goal", "lift_session"))
def test_an_undo_with_no_revision_gets_the_live_entry_and_its_revision_and_that_revision_undoes(site, kind):
    client, token, uid, _ = site
    item = make(client, token, uid, kind)
    if kind == "goal":
        ok(call(client, token, "set_goal", goal_id=item, target_value=74, revision=stored(kind, item).revision))
    else:
        ok(call(client, token, "edit_entry", kind=kind, entry_id=item, notes="Late.", revision=1))
    answer = asked(client, token, uid, "restore_entry", kind, item, undo_edit=True)
    undone = ok(call(client, token, "restore_entry", kind=kind, entry_id=item, undo_edit=True,
                     revision=answer["revision"]))
    assert undone["undone"] is True and undone["revision"] == answer["revision"] + 1


@pytest.mark.parametrize("kind", ("saved_food", "goal", "routine", "program"))
def test_a_kind_edit_entry_does_not_edit_is_refused_as_with_a_revision(site, kind):
    client, token, uid, _ = site
    item = make(client, token, uid, kind)
    plain = raw(client, token, "edit_entry", kind=kind, entry_id=item, notes="x")
    assert plain == raw(client, token, "edit_entry", kind=kind, entry_id=item, notes="x", revision=1)
    assert json.loads(plain)["error"] == "unknown_kind"


def test_the_log_word_lifts_is_answered_by_its_table_word(site):
    client, token, uid, _ = site
    item = make(client, token, uid, "lift_session")
    answer = call(client, token, "edit_entry", kind="lifts", entry_id=item, notes="Late.")
    assert (answer["error"], answer["kind"], answer["revision"]) == ("missing_field", "lift_session", 1)
    assert answer["entry"]["sets"]  # a session's sets, as they stand


# ---------------------------------------------------------------- the checks before the entry

def test_another_accounts_id_is_not_found_with_the_same_bytes_as_an_unknown_one(site, make_user):
    client, token, uid, _ = site
    other = make_user(time_zone="UTC").id
    choose(uid, True, True)
    choose(other, True, True)
    theirs = {"lift_session": ok(services.log_lifts(other, {"sets": [
                  {"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]}, "claude"))["id"],
              "context": ok(save(other))["id"]}
    for kind, item in theirs.items():
        for function in FUNCTIONS:
            arguments = {"undo_edit": True} if function == "restore_entry" else {}
            if function == "edit_entry":
                arguments = EDITS[kind]
            found = raw(client, token, function, kind=kind, entry_id=item, **arguments)
            assert found == raw(client, token, function, kind=kind, entry_id=999_999, **arguments), (kind, function)
            assert found == raw(client, token, function, kind=kind, entry_id=item, revision=1, **arguments)
            assert json.loads(found)["error"] == "not_found" and SHOULDER not in found


def test_a_delete_the_person_does_not_allow_is_not_allowed_with_no_entry(site):
    client, token, uid, _ = site
    item = make(client, token, uid, "bodyweight")
    note = make(client, token, uid, "context")
    with db.session_scope() as s:
        s.get(User, uid).claude_can = "log"
    for kind, entry_id in (("bodyweight", item), ("context", note)):
        refused = raw(client, token, "delete_entry", kind=kind, entry_id=entry_id)
        assert json.loads(refused)["error"] == "not_allowed" and "entry" not in json.loads(refused)
        assert refused == raw(client, token, "delete_entry", kind=kind, entry_id=entry_id, revision=1)
        assert SHOULDER not in refused


@pytest.mark.parametrize("keep, share", [(False, False), (True, False)])
def test_a_note_with_keep_off_or_share_off_answers_the_one_refusal_and_never_the_note(site, keep, share):
    client, token, uid, _ = site
    note = make(client, token, uid, "context")
    gone = make(client, token, uid, "context")
    ok(memory.delete(uid, gone, "web", revision=1))
    choose(uid, keep, share)
    refusal = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
    before = snapshot()
    for function, entry_id, arguments in (("edit_entry", note, EDITS["context"]), ("delete_entry", note, {}),
                                          ("restore_entry", gone, {}), ("restore_entry", note, {"undo_edit": True}),
                                          ("edit_entry", 999_999, EDITS["context"])):
        assert raw(client, token, function, kind="context", entry_id=entry_id, **arguments) == refusal, function
    assert snapshot() == before


def test_a_note_with_both_on_answers_the_note_and_its_revision(site):
    client, token, uid, _ = site
    note = make(client, token, uid, "context")
    for function in FUNCTIONS:
        arguments = {"undo_edit": True} if function == "restore_entry" else {}
        answer = asked(client, token, uid, function, "context", note, **arguments)
        assert answer["entry"]["text"] == SHOULDER and answer["revision"] == 1


def test_a_share_turned_off_before_the_reply_leaves_no_note_text(site, monkeypatch):
    client, token, uid, _ = site
    note = make(client, token, uid, "context")
    real = calllog.finish

    def turned_off(*args, **kwargs):  # after the answer was built, before it leaves
        choose(uid, True, False)
        return real(*args, **kwargs)

    for function in FUNCTIONS:
        choose(uid, True, True)
        monkeypatch.setattr(calllog, "finish", turned_off)
        arguments = {"undo_edit": True} if function == "restore_entry" else {}
        text = raw(client, token, function, kind="context", entry_id=note, **arguments)
        monkeypatch.setattr(calllog, "finish", real)
        assert SHOULDER not in text and json.loads(text)["error"] == "consent_required", function
        with db.new_session() as s:
            assert memory.choices(s, uid)["share"] is False


# ---------------------------------------------------------------- any store not switched

def test_with_a_store_not_switched_a_call_with_no_revision_goes_on_as_before(tmp_path, monkeypatch, web_client):
    previous = config.get_settings()
    url = _migrated(tmp_path, "five-asked.db")
    _switch(url)  # five stores, notes not
    try:
        options, _ = _use(url, monkeypatch, PLAN_WRITERS)
        client = web_client(**options)
        sign_in(client)
        token = sign(claims(sub=only_user().subject), seed=False)
        item = ok(call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5))))["id"]
        edited = ok(call(client, token, "edit_entry", kind="lift_session", entry_id=item, notes="Late."))
        assert edited["changed"] == ["notes"] and "missing_field" not in json.dumps(edited)
        undone = ok(call(client, token, "restore_entry", kind="lift_session", entry_id=item, undo_edit=True))
        assert undone["undone"] is True
        preview = ok(call(client, token, "delete_entry", kind="lift_session", entry_id=item))
        assert preview["dry_run"] is True and "revision" not in preview
    finally:
        db.dispose()
        config.use_settings(previous)

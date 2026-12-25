"""The fix round after the independent review of Stages 6 and 7: one or more tests for each finding. Each one failed
before its fix. Synthetic data only; no network; in-process clients only.

Privacy first: nothing about a note reaches an assistant unless keep and share are on when the reply leaves. Then no
silent loss of what the person saved."""

import base64
import json
from datetime import date, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import event, func, select, text

from app import config, db, fitness_store, guide as guides, mcp_server, memory_store, services, weight_store, web
from app.context_models import ContextPermission, ContextReceipt, ContextRecord, ContextVersion
from app.mcp_schemas import GetDataResult, with_notes
from app.services import account, common, consent, memory, weight
from tests.conftest import claims, settings, sign
from tests.test_rebirth_activity_surfaces import call, listed, page_of
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DAY, DETAILS, NOW, SHOULDER, WRITERS, _populated, _switch_memory, _use, choose, count, notes, ok, person, raw,
    save, site, switched, versions,
)
from tests.test_rebirth_memory_surfaces import PAGE, location, note_form
from tests.test_rebirth_plans import PLAN, WRITERS as PLAN_WRITERS, _migrated, _switch
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures

REFUSAL = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
PILOT = ("athlete_context_record", "athlete_context_version", "athlete_context_receipt", "athlete_context_permission")
NEW_TABLES = ("plan_goal", "plan_routine", "plan_program", "plan_change", "memory_note", "memory_revision",
              "memory_choice")


def choices_now(uid) -> dict:
    with db.new_session() as s:
        return memory.choices(s, uid)


def kept_answers(uid) -> list:
    with db.session_scope() as s:
        return list(s.execute(select(weight_store.receipts.c.answer).where(weight_store.receipts.c.user_id == uid))
                    .scalars())


# ---------------------------------------------------------------- 1. key inference

def test_after_any_choice_change_a_keyed_retry_answers_the_same_whatever_the_text(site):
    client, token, uid, _ = site
    changes = (((True, True), (True, False)), ((True, False), (True, True)), ((True, True), (True, True)),
               ((True, False), (True, False)))
    for i, (before, after) in enumerate(changes):
        choose(uid, *before)
        key = f"choice-key-{i:04d}"
        first = raw(client, token, "log", kind="context", details={**DETAILS, "text": f"Kept {i}."}, key=key)
        assert "error" not in json.loads(first), first
        choose(uid, *after)
        assert kept_answers(uid) == [None] * len(kept_answers(uid))  # every kept answer scrubbed
        same = raw(client, token, "log", kind="context", details={**DETAILS, "text": f"Kept {i}."}, key=key)
        other = raw(client, token, "log", kind="context", details={**DETAILS, "text": f"Other {i}."}, key=key)
        assert same == other, (before, after, same, other)
        assert f"Kept {i}." not in same


def test_in_private_mode_a_keyed_retry_answers_the_first_bytes_whatever_its_text_and_keeps_the_note(site):
    client, token, uid, _ = site
    choose(uid, True, False)
    first = raw(client, token, "log", kind="context", details=DETAILS, key="private-key-01")
    assert json.loads(first) == memory.saved_privately()
    again = raw(client, token, "log", kind="context", details=DETAILS, key="private-key-01")
    other = raw(client, token, "log", kind="context", details={**DETAILS, "text": "Another private note."},
                key="private-key-01")
    assert again == other == first
    assert notes(uid) == 2  # the other note is kept, never lost
    assert "error" not in services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web")  # authority moves
    same = raw(client, token, "log", kind="context", details=DETAILS, key="private-key-01")
    differs = raw(client, token, "log", kind="context", details={**DETAILS, "text": "Third."}, key="private-key-01")
    assert same == differs and json.loads(same)["error"] == "already_done"


# ---------------------------------------------------------------- 2. the over-limit replay

def _flip_after_lookup(monkeypatch, uid):
    real = weight.atomic

    def looked_then_off(*args, **kwargs):
        out = real(*args, **kwargs)
        if kwargs.get("lookup_only"):
            choose(uid, True, False)
        return out

    monkeypatch.setattr(weight, "atomic", looked_then_off)
    return real


def test_over_the_limit_a_kept_answer_meets_the_same_authority_check_as_a_fresh_reply(site, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, True)
    first = call(client, token, "log", kind="context", details=DETAILS, key="over-key-0001")
    assert first["id"] and first["note"]["text"] == SHOULDER
    weighed = call(client, token, "log", kind="bodyweight", details={"mode": "reading", "kg": 80}, key="over-key-0002")
    assert weighed["id"]
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    real = _flip_after_lookup(monkeypatch, uid)
    dropped = json.loads(raw(client, token, "log", kind="context", details=DETAILS, key="over-key-0001"))
    assert dropped["error"] == "consent_required" and SHOULDER not in json.dumps(dropped)
    monkeypatch.setattr(weight, "atomic", real)
    choose(uid, True, True)
    _flip_after_lookup(monkeypatch, uid)
    other = json.loads(raw(client, token, "log", kind="bodyweight", details={"mode": "reading", "kg": 80},
                           key="over-key-0002"))
    assert other["error"] == "consent_required"  # every call, not only a note's


# ---------------------------------------------------------------- 3. the choices' revision never restarts

def test_a_purge_keeps_the_choice_revision_going_so_a_form_drawn_before_it_turns_nothing_off(site, make_user):
    client, _, uid, _ = site
    choose(uid, True, True)
    drawn_before = choices_now(uid)["revision"]
    assert drawn_before == 1
    assert account.purge(uid)["purged"]
    assert choices_now(uid) == {"keep": False, "share": False, "revision": 2}
    assert web.holds_health_data(uid) is False  # the choice row left is no health data
    choose(uid, True, True)
    ok(save(uid))
    stale = post(client, PAGE, action="choices", revision=str(drawn_before))  # keep off, from before the purge
    assert stale.status_code == 409 and notes(uid) == 1
    assert choices_now(uid) == {"keep": True, "share": True, "revision": 3}
    other = make_user(time_zone="UTC").id
    assert account.purge(other)["purged"]
    assert count(memory_store.choices, other) == 0  # no row before, none after


# ---------------------------------------------------------------- 5. duplicates

def test_a_note_that_differs_in_any_field_a_save_sets_is_not_a_duplicate(person):
    choose(person, True, True)
    later = (DAY - timedelta(days=1)).isoformat()
    pairs = (
        ("Deload.", dict(kind="intention", subject="training", for_date=DAY.isoformat()),
         dict(for_date=(DAY + timedelta(days=1)).isoformat())),
        ("Pause each rep.", dict(kind="preference", subject="training", exercise="Bench Press"),
         dict(exercise="Back Squat")),
        ("Sore.", dict(body_region="shoulders"), dict(body_region="knee")),
        ("Trains at home.", dict(kind="fact", subject="training"), dict(date=later)),
        ("Light week.", dict(kind="fact", subject="training", until=(DAY + timedelta(days=3)).isoformat()),
         dict(until=(DAY + timedelta(days=5)).isoformat())),
    )
    for text_sent, first, change in pairs:
        made = ok(save(person, text_sent, **first))
        assert ok(save(person, text_sent, **first))["duplicate"] is True, text_sent  # the same note again
        second = ok(save(person, text_sent, **{**first, **change}))
        assert second["duplicate"] is False and second["id"] != made["id"], (text_sent, change)
    assert notes(person) == 10


def test_the_page_says_the_same_note_is_already_there_and_not_note_saved(site):
    client, _, uid, _ = site
    choose(uid, True, False)
    fields = dict(text=SHOULDER, kind="constraint", subject="body", body_region="shoulders")
    assert location(post(client, PAGE, action="add", **fields)) == PAGE + "?saved=note"
    again = location(post(client, PAGE, action="add", **fields))
    assert again != PAGE + "?saved=note"
    shown = page_of(client, again)
    assert "Note saved." not in shown and "already there" in shown and notes(uid) == 1


# ---------------------------------------------------------------- 6. a cutover never replays an old id

def _activate(url, domain, floors):
    engine = db.make_engine(url)
    try:
        fitness_store.activate(engine, domain, writer="candidate", historical_max=floors)
    finally:
        engine.dispose()


def test_a_keyed_goal_kept_before_plans_switch_never_replays_its_old_id(tmp_path, monkeypatch, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "cutover-plan.db")
    _switch(url, plan=False)
    try:
        writers = {k: v for k, v in PLAN_WRITERS.items() if k != "plan_writer"}
        _use(url, monkeypatch, writers)
        uid = make_user(time_zone="UTC").id
        sent = {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31", "start_value": 80}
        work = lambda: services.set_goal(uid, dict(sent), "claude")  # noqa: E731
        first = weight.atomic(uid, "set_goal", "goal-key-0001", sent, work)
        assert first["id"] and kept_answers(uid) != [None]
        db.dispose()
        _activate(url, "plan", PLAN)
        _use(url, monkeypatch, PLAN_WRITERS)
        assert kept_answers(uid) == [None]
        again = weight.atomic(uid, "set_goal", "goal-key-0001", sent, work)
        assert again["error"] == "already_done" and "id" not in again
    finally:
        db.dispose()
        config.use_settings(previous)


def test_a_keyed_write_kept_before_notes_switch_is_scrubbed_by_the_switch(tmp_path, monkeypatch, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "cutover-notes.db")
    _switch(url)
    try:
        _use(url, monkeypatch, PLAN_WRITERS)
        uid = make_user(time_zone="UTC").id
        sent = {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31", "start_value": 80}
        work = lambda: services.set_goal(uid, dict(sent), "claude")  # noqa: E731
        assert weight.atomic(uid, "set_goal", "goal-key-0002", sent, work)["id"]
        db.dispose()
        _switch_memory(url)
        _use(url, monkeypatch)
        assert kept_answers(uid) == [None]
        assert weight.atomic(uid, "set_goal", "goal-key-0002", sent, work)["error"] == "already_done"
    finally:
        db.dispose()
        config.use_settings(previous)


def test_a_keyed_measurement_kept_before_measurements_switch_never_replays_its_old_id(tmp_path, monkeypatch,
                                                                                         make_user):
    from app import measure_store
    previous = config.get_settings()
    url = _migrated(tmp_path, "cutover-measure.db")
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
    finally:
        engine.dispose()
    try:
        _use(url, monkeypatch, {"weight_writer": "candidate"})
        uid = make_user(time_zone="UTC").id
        sent = {"kind": "waist", "value": 82}
        work = lambda: services.log_measurement(uid, dict(sent), "claude")  # noqa: E731
        assert weight.atomic(uid, "log", "waist-key-0001", sent, work)["id"]
        db.dispose()
        engine = db.make_engine(url)
        try:
            measure_store.activate(engine, writer="candidate", historical_max=600)
        finally:
            engine.dispose()
        _use(url, monkeypatch, {"weight_writer": "candidate", "measure_writer": "candidate"})
        assert kept_answers(uid) == [None]
        assert weight.atomic(uid, "log", "waist-key-0001", sent, work)["error"] == "already_done"
    finally:
        db.dispose()
        config.use_settings(previous)


# ---------------------------------------------------------------- 7. a malformed cursor

def test_any_malformed_cursor_answers_stale_cursor(person):
    choose(person, True, True)
    ok(save(person))
    broken = ("MC7DqQ", "", "=", "____", "0", "!!", "\u00e9", "a" * 4,
              base64.urlsafe_b64encode("1.\u00e9\u00e9".encode()).decode(),
              base64.urlsafe_b64encode(b"-1.abc").decode(), base64.urlsafe_b64encode(b"\xff\xfe.x").decode())
    for cursor in broken:
        answer = memory.read(person, {"area": "context", "cursor": cursor})
        assert answer.get("error") == "stale_cursor", (cursor, answer)


# ---------------------------------------------------------------- 8. one refusal first

def test_with_keep_off_a_note_call_answers_the_fixed_refusal_before_a_bad_key_deletion_off_or_a_limit(
        site, monkeypatch):
    client, token, uid, _ = site
    assert raw(client, token, "log", kind="context", details=DETAILS, key="bad key!") == REFUSAL
    assert "error" not in services.set_claude_can(uid, "log")
    assert raw(client, token, "delete_entry", kind="context", entry_id=5) == REFUSAL
    assert raw(client, token, "delete_entry", kind="context", entry_id=5, key="bad key!") == REFUSAL
    assert "error" not in services.set_claude_can(uid, "log_delete")
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    for sent in ({}, {"key": "bad key!"}, {"key": "fresh-key-0001"}):
        assert raw(client, token, "log", kind="context", details=DETAILS, **sent) == REFUSAL, sent
    monkeypatch.setattr(common, "READS_LIMIT", 1)
    assert [raw(client, token, "get_data", area="context") for _ in range(3)] == [REFUSAL] * 3
    assert notes(uid) == 0


def test_with_share_off_a_change_of_a_note_answers_the_fixed_refusal_before_a_bad_key_or_a_limit(site, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, False)
    ok(save(uid))
    assert raw(client, token, "edit_entry", kind="context", entry_id=1, revision=1, text="x", key="bad key!") == \
        REFUSAL
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    for sent in ({}, {"key": "bad key!"}, {"key": "fresh-key-0002"}):
        assert raw(client, token, "restore_entry", kind="context", entry_id=1, **sent) == REFUSAL, sent


def test_with_both_choices_on_a_note_write_still_answers_a_bad_key_as_invalid_key(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    assert "error" not in services.set_claude_can(uid, "log_delete")
    calls = (("log", dict(kind="context", details=DETAILS)),
             ("edit_entry", dict(kind="context", entry_id=1, revision=1, text="Shoulder fine")),
             ("delete_entry", dict(kind="context", entry_id=1)),
             ("restore_entry", dict(kind="context", entry_id=1)))
    for function, sent in calls:  # the wrapper leaves a note call's key to weight.atomic, after the gate
        assert '"error":"invalid_key"' in raw(client, token, function, key="bad key!", **sent), function
    assert notes(uid) == 1


# ---------------------------------------------------------------- 9. the export

def test_a_switched_export_runs_no_query_on_the_retired_pilot_tables(site):
    _, _, uid, _ = site
    choose(uid, True, True)
    ok(save(uid))
    seen = []

    def heard(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", heard)
    try:
        services.export_data(uid)
        services.export_data(uid, notes=True)
        plain = list(seen)
        seen.clear()
        services.export_data(uid, legacy=True)
    finally:
        event.remove(engine, "before_cursor_execute", heard)
    assert plain and not [s for s in plain if any(name in s for name in PILOT)]
    assert [s for s in seen if "athlete_context_record" in s]  # the legacy export still reads them


# ---------------------------------------------------------------- 10. corrections

def test_an_edit_changes_kind_subject_exercise_region_and_an_intentions_day_with_the_merged_checks(person):
    choose(person, True, True)
    note = ok(save(person, "Bench: pause every rep.", kind="preference", subject="training", exercise="Bench Press"))
    edited = ok(memory.edit(person, note["id"], {"note_kind": "constraint", "subject": "body",
                                                 "exercise": "Back Squat", "body_region": "knee", "revision": 1}))
    after = edited["after"]
    assert (after["kind"], after["subject"], after["exercise"], after["body_region"]) == (
        "constraint", "body", "Back Squat", "knee")
    assert after["family"] is not None and after["family"] != note["note"]["family"]  # the family follows
    assert set(edited["changed"]) == {"note_kind", "subject", "exercise", "body_region"}
    cleared = ok(memory.edit(person, note["id"], {"exercise": None, "body_region": None, "revision": 2}))
    assert (cleared["after"]["exercise"], cleared["after"]["family"], cleared["after"]["body_region"]) == (
        None, None, None)
    back = ok(memory.restore(person, note["id"], "claude", undo_edit=True, revision=3))
    assert back["entry"]["exercise"] == "Back Squat"

    plan = ok(save(person, "Deload.", kind="intention", subject="training", for_date=DAY.isoformat()))["id"]
    moved = ok(memory.edit(person, plan, {"for_date": (DAY + timedelta(days=2)).isoformat(), "revision": 1}))
    assert moved["after"]["for_date"] == (DAY + timedelta(days=2)).isoformat()
    refused = memory.edit(person, plan, {"note_kind": "fact", "revision": 2})  # for_date is an intention's
    assert "for_date" in json.dumps(refused) and ("error" in refused or "errors" in refused)
    assert ok(memory.edit(person, plan, {"note_kind": "fact", "for_date": None, "revision": 2}))["after"]["kind"] == \
        "fact"
    fact = ok(save(person, "Light weeks.", kind="fact", subject="training", until=DAY.isoformat()))["id"]
    late = memory.edit(person, fact, {"date": DAY.isoformat(), "revision": 1})
    assert "error" not in late
    early = memory.edit(person, fact, {"for_date": DAY.isoformat(), "revision": 1})
    assert early.get("error") == "invalid_field" or "errors" in early
    gone = ok(save(person, "Old note.", kind="fact", subject="life", date=(DAY - timedelta(days=5)).isoformat(),
                   until=(DAY - timedelta(days=3)).isoformat()))["id"]
    past = memory.edit(person, gone, {"date": (DAY - timedelta(days=1)).isoformat(), "revision": 1})
    assert "until" in json.dumps(past) and ("error" in past or "errors" in past)  # only the date moved
    ended = ok(save(person, "Sore wrist.", subject="body"))["id"]
    ok(memory.edit(person, ended, {"state": "resolved", "revision": 1}))
    wrong = memory.edit(person, ended, {"note_kind": "intention", "revision": 2})  # resolved is not an intention's
    assert "error" in wrong or "errors" in wrong
    assert memory.edit(person, ended, {"note_kind": "kind of", "revision": 2}).get("error") == "invalid_field"


def test_a_replaced_note_takes_a_text_and_date_correction_and_is_never_reopened(person):
    choose(person, True, True)
    home = ok(save(person, "Trains at home.", kind="fact", subject="training"))["id"]
    ok(save(person, "Joined a gym.", kind="fact", subject="training", supersedes=home))
    fixed = ok(memory.edit(person, home, {"text": "Trained at home.", "date": (DAY - timedelta(days=30)).isoformat(),
                                          "revision": 2}))
    assert fixed["after"]["state"] == "superseded" and fixed["after"]["text"] == "Trained at home."
    assert memory.edit(person, home, {"state": "active", "revision": 3})["error"] == "invalid_field"
    assert ok(memory.restore(person, home, "claude", undo_edit=True, revision=3))["entry"]["text"] == "Trains at home."


def test_edit_entry_takes_a_notes_fields_only_once_notes_have_switched(site, tmp_path, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, True)
    tools = listed(client, token)
    shown = tools["edit_entry"]["inputSchema"]["properties"]
    assert {"note_kind", "subject", "body_region", "for_date", "text", "state", "until"} <= set(shown)
    saved = call(client, token, "log", kind="context", details={**DETAILS, "kind": "intention",
                                                                 "for_date": DAY.isoformat()})
    edited = call(client, token, "edit_entry", kind="context", entry_id=saved["id"], revision=1,
                  note_kind="constraint", subject="training", for_date=None, body_region="knee")
    assert (edited["after"]["kind"], edited["after"]["subject"], edited["after"]["for_date"],
            edited["after"]["body_region"]) == ("constraint", "training", None, "knee")


def test_without_the_memory_switch_edit_entry_publishes_none_of_the_new_note_fields(tmp_path, monkeypatch,
                                                                                    web_client):
    previous = config.get_settings()
    url = _migrated(tmp_path, "no-memory-fields.db")
    _switch(url)
    try:
        options, _ = _use(url, monkeypatch, PLAN_WRITERS)
        client = web_client(**options)
        sign_in(client)
        token = sign(claims(sub=only_user().subject), seed=False)
        shown = listed(client, token)["edit_entry"]["inputSchema"]["properties"]
        assert not {"note_kind", "subject", "body_region", "for_date"} & set(shown)
        assert shown["exercise"]["description"] == "A cardio entry's activity, as list_exercises gives it."
        assert shown["exercise"]["default"] is None
    finally:
        db.dispose()
        config.use_settings(previous)


def test_the_page_edits_a_notes_labels_and_a_replaced_notes_text(site):
    client, _, uid, _ = site
    choose(uid, True, False)
    shoulder = ok(save(uid, by="web", body_region="shoulders"))["id"]
    form = note_form(page_of(client, PAGE), shoulder)
    for name in ('name="kind"', 'name="subject"', 'name="exercise"', 'name="body_region"', 'name="date"'):
        assert name in form, name
    edited = post(client, PAGE, action="edit", id=str(shoulder), revision="1", text=SHOULDER, kind="constraint",
                  subject="training", exercise="", body_region="shoulders", date=DAY.isoformat(), for_date="",
                  until="")
    assert location(edited) == PAGE + "?saved=edited"
    with db.session_scope() as s:
        row = s.execute(select(memory_store.notes).where(memory_store.notes.c.id == shoulder)).one()
    assert (row.subject, row.body_region, row.revision) == ("training", "shoulders", 2)
    home = ok(save(uid, "Trains at home.", by="web", kind="fact", subject="training"))["id"]
    ok(save(uid, "Joined a gym.", by="web", kind="fact", subject="training", supersedes=home))
    replaced = note_form(page_of(client, PAGE), home)
    assert 'name="text"' in replaced and 'value="reopen"' not in replaced
    fixed = post(client, PAGE, action="edit", id=str(home), revision="2", text="Trained at home.")
    assert location(fixed) == PAGE + "?saved=edited"
    with db.session_scope() as s:
        row = s.execute(select(memory_store.notes).where(memory_store.notes.c.id == home)).one()
    assert (row.text, row.state) == ("Trained at home.", "superseded")


# ---------------------------------------------------------------- 11. the purge's answer with the switches off

@pytest.mark.old_side
def test_with_both_switches_off_the_purges_answer_names_none_of_the_seven_new_tables(make_user):
    assert not fitness_store.active("plan") and not fitness_store.active("memory")
    uid = make_user().id
    done = account.purge(uid)
    assert done["purged"] and not set(NEW_TABLES) & set(done["rows"])


def test_with_notes_switched_the_purges_answer_names_the_notes_tables(person):
    done = account.purge(person)
    assert {"plan_goal", "memory_note", "memory_revision", "memory_choice"} <= set(done["rows"])


# ---------------------------------------------------------------- 12. the words an assistant reads

def test_the_context_guide_and_get_data_say_when_to_read_save_edit_and_supersede_a_note(site):
    client, token, uid, _ = site
    how = call(client, token, "guide", topic="context")["how"]
    for words in ("Before advice about training, food or the body", "only when the person asks",
                  "edit_entry", "supersedes", "until"):
        assert words in how, words
    data = listed(client, token)["get_data"]["description"]
    assert "Before advice about training, food or the body" in data


def test_topic_guides_gives_the_text_of_context_md(person):
    from pathlib import Path
    answer = mcp_server.guide_work({"topic": "guides"}, person)
    assert answer["how"] == (Path(mcp_server.__file__).resolve().parent.parent / "CONTEXT.md").read_text("utf-8")
    assert "For guides" not in mcp_server.MemoryGuideResult.model_fields["note"].description
    assert guides.answer({"topic": "guides"}, True, activities=True)["error"] == "invalid_field"  # memory off


def test_a_note_has_a_typed_shape_in_the_published_answers(site):
    client, token, uid, _ = site
    schema = json.dumps(listed(client, token)["get_data"]["outputSchema"])
    for name in ("superseded_by", "effective_on", "body_region", "ended_on"):
        assert name in schema, name
    choose(uid, True, True)
    saved = call(client, token, "log", kind="context", details=DETAILS)
    call(client, token, "get_data", area="context")
    call(client, token, "edit_entry", kind="context", entry_id=saved["id"], revision=1, text="Changed.")


def test_with_notes_still_needs_every_field_of_an_answer_that_is_not_about_notes():
    noted = with_notes(GetDataResult)
    with pytest.raises(ValidationError):
        noted.model_validate({"area": "food", "summary": "Nothing."})
    noted.model_validate({"area": "context", "summary": "1 note on this page.", "relevant": [], "returned": 0,
                          "unread_constraints": 0, "complete": True})


# ---------------------------------------------------------------- 13. the gaps the review named

def test_after_the_switch_each_pilot_table_refuses_insert_and_update_and_allows_delete(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = _populated(tmp_path)
    try:
        _use(url, monkeypatch)
        changes = {"athlete_context_permission": ("INSERT INTO athlete_context_permission (user_id,retain,share) "
                                                  "VALUES (2,1,1)", "UPDATE athlete_context_permission SET share=0"),
                   "athlete_context_record": ("INSERT INTO athlete_context_record (user_id,id,kind,scope,text,"
                                              "revision) VALUES (1,'2','fact','x','y',1)",
                                              "UPDATE athlete_context_record SET text='z'"),
                   "athlete_context_version": ("INSERT INTO athlete_context_version (user_id,record_id,revision,"
                                               "payload) VALUES (1,'00000000000000000000000000000001',2,'{}')",
                                               "UPDATE athlete_context_version SET payload='{}'"),
                   "athlete_context_receipt": ("INSERT INTO athlete_context_receipt (user_id,operation,key_hash,"
                                               "fingerprint,record_id,revision) VALUES (1,'create','x','y','z',1)",
                                               "UPDATE athlete_context_receipt SET revision=2")}
        for table, statements in changes.items():
            for statement in statements:
                with pytest.raises(Exception, match="retired"):
                    with db.session_scope() as s:
                        s.execute(text(statement))
            with db.session_scope() as s:
                s.execute(text(f"DELETE FROM {table}"))
                assert s.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
    finally:
        db.dispose()
        config.use_settings(previous)


def test_keep_needs_the_health_box(person):
    assert "error" not in consent.take_back(person, "health")
    refused = memory.set_choices(person, keep=True, share=False, revision=0)
    assert refused["error"] == "consent_required"
    assert choices_now(person) == {"keep": False, "share": False, "revision": 0}


def test_a_goal_change_and_a_program_change_are_dated_by_the_persons_own_day(switched, make_user):
    far = make_user(time_zone="Pacific/Kiritimati").id  # 12:00 UTC on 17 December is 02:00 on the 18th there
    goal = ok(services.set_goal(far, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-03-31",
                                      "start_value": 80}, "claude"))["id"]
    ok(services.set_goal(far, {"goal_id": goal, "target_value": 74}, "claude"))
    days = [{"weekday": "monday", "routine": "Push day"}]
    ok(services.save_routine(far, {"name": "Push day", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8,
                                                                  "weight_kg": 60}]}, "claude"))
    ok(services.save_program(far, {"name": "Upper", "start_on": "2026-12-21", "blocks": [{"weeks": 8, "days": days}]},
                             "claude"))
    ok(services.save_program(far, {"name": "Upper body", "start_on": "2026-12-21",
                                   "blocks": [{"weeks": 8, "days": days}]}, "claude"))
    table = fitness_store.changes
    with db.session_scope() as s:
        dated = set(s.execute(select(table.c.kind, table.c.on_date).where(table.c.user_id == far)).all())
    assert dated == {("goal", date(2026, 12, 18)), ("program", date(2026, 12, 18))}
    assert NOW.date() == date(2026, 12, 17)


# ---------------------------------------------------------------- after the fix round: no false "Saved"

def test_in_private_mode_over_the_limit_a_kept_key_never_answers_saved_for_a_note_not_written(site, monkeypatch):
    client, token, uid, _ = site
    choose(uid, True, False)
    first = raw(client, token, "log", kind="context", details=DETAILS, key="private-key-02")
    assert json.loads(first) == memory.saved_privately() and notes(uid) == 1
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)  # the window holds that write: every write from here is over
    same = raw(client, token, "log", kind="context", details=DETAILS, key="private-key-02")
    other = raw(client, token, "log", kind="context", details={**DETAILS, "text": "Not written."},
                key="private-key-02")
    assert same == other  # the text never tells
    assert json.loads(other)["error"] == "too_many_writes"  # and nothing unwritten is called saved
    assert notes(uid) == 1


def test_a_key_kept_for_another_write_is_no_private_notes_key(site):
    client, token, uid, _ = site
    choose(uid, True, False)
    routine = dict(name="Push day", lifts=[{"exercise": "Bench Press", "sets": 3, "reps": 5}], key="shared-key-0001")
    assert "error" not in json.loads(raw(client, token, "save_routine", **routine))
    answer = json.loads(raw(client, token, "log", kind="context", details=DETAILS, key="shared-key-0001"))
    assert answer["error"] == "key_reused" and notes(uid) == 0  # the ordinary answer: it says nothing of a note


def test_a_note_that_replaces_another_is_saved_even_when_its_twin_is_there(person):
    uid = person
    choose(uid, True, True)
    first = ok(save(uid, text="Trains at home."))
    twin = ok(save(uid, text="Joined a gym."))
    again = ok(save(uid, text="Joined a gym.", supersedes=first["id"]))
    assert again["duplicate"] is False and again["id"] not in (first["id"], twin["id"])
    with db.new_session() as s:
        assert s.get(memory_store.MemoryNote, first["id"]).state == "superseded"

"""Notes on the assistant's surface, T8: every note here is read in an MCP answer. With every store switched, log takes
notes for every kind, edit_entry changes them, get_log gives them back, a climb's too, and guide says where they go. A
surface with a store not switched answers as before. The evals' judge reads a log call as the surface it was sent to
does. Synthetic data only; SQLite files of the test's own; no network; in-process clients only."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import config, db, guide as guides, services
from app.models import CallLog
from app.services import context_activity, owner
from evals import judge
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call, listed, page_of
from tests.test_rebirth_agent_surface import MIXED, initialized, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

NOTE, OTHER = "slept badly before it", "felt strong all the same"
TODAY, YESTERDAY = DAY.isoformat(), (DAY - timedelta(days=1)).isoformat()
RICE = {"description": "Rice", "kcal": 500, "meal": "lunch"}
OATS = {"description": "Oats", "kcal": 300, "meal": "breakfast"}
LOGS = {
    "lifts": {"parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": 5}]},
    "cardio": {"parts": [{"movement": "Outdoor Run", "minutes": 30}]},
    "bodyweight": {"details": {"kg": 80}},
    "measurement": {"details": {"kind": "waist", "value": 80.25}},
    "food": {"details": {"entries": [RICE]}},
}
ENTRY = {"lifts": "session", "cardio": "entry", "bodyweight": "weigh_in", "measurement": "measurement"}  # in an answer
NEW = ("bodyweight", "measurement", "food")  # the kinds whose notes only the folded surface takes
CHANGE = {"lifts": {}, "cardio": {"minutes": 31}, "bodyweight": {"kg": 80.4}, "measurement": {"value": 81},
          "food": {"portion": "a bowl"}, "climb": {"attempts": 4}}


def climb(uid, key="climb-key-one", on=DAY) -> int:
    return ok(context_activity.record_climb(uid, on=on, scale="V", grade="V4", attempts=3, completed=True, key=key,
                                            approved=True))["id"]


def made(kind, out) -> int:
    return out["ids"][0] if kind == "food" else out["id"]


def day_rows(answer, on=TODAY) -> dict:
    """Each kind's entries of one day of a get_log answer."""
    [day] = [d for d in answer["days"] if d["date"] == on]
    return {"lifts": day["sessions"], "cardio": day["cardio"], "bodyweight": day.get("readings", []),
            "measurement": day["measurements"], "climb": day.get("climbs", []),
            "food": [e for meal in day["food"]["meals"].values() for e in meal]}


@pytest.fixture
def talk(site):
    """call(function, **arguments) for an account with notes kept and shared, its id and client on it."""
    client, token, uid, clock = site
    choose(uid, True, True)

    def send(function, **arguments):
        return call(client, token, function, **arguments)
    send.uid, send.client, send.token, send.clock = uid, client, token, clock
    return send


def revision_of(talk, kind, entry_id) -> int:
    [row] = [r for r in day_rows(ok(talk("get_log")))[kind] if r["id"] == entry_id]
    return row["revision"]


# ---------------------------------------------------------------- a note with an entry

@pytest.mark.parametrize("kind", LOGS)
def test_log_takes_a_note_with_every_kind_and_each_read_gives_it_back(talk, kind):
    out = ok(talk("log", kind=kind, notes=NOTE, **LOGS[kind]))
    entry_id = made(kind, out)
    entry = out["entries"][0] if kind == "food" else out[ENTRY[kind]]
    assert entry["id"] == entry_id and entry["notes"] == NOTE
    [row] = day_rows(ok(talk("get_log")))[kind]
    assert row["id"] == entry_id and row["notes"] == NOTE


def test_a_foods_own_note_and_the_logs_note_both_come_back(talk):
    out = ok(talk("log", kind="food", notes=NOTE, details={"entries": [RICE, {**OATS, "notes": OTHER}]}))
    assert [e.get("notes") for e in out["entries"]] == [NOTE, OTHER]
    rows = day_rows(ok(talk("get_log")))["food"]
    assert {r["description"]: r["notes"] for r in rows} == {"Rice": NOTE, "Oats": OTHER}


@pytest.mark.parametrize("kind", [kind for kind in LOGS if kind != "food"])
def test_log_reads_a_note_inside_details_as_the_entrys(talk, kind):
    out = ok(talk("log", kind=kind, **{**LOGS[kind], "details": {**LOGS[kind].get("details", {}), "notes": NOTE}}))
    [row] = day_rows(ok(talk("get_log")))[kind]
    assert row["id"] == made(kind, out) and row["notes"] == NOTE


@pytest.mark.parametrize("kind", ["food"])
def test_log_refuses_a_note_inside_details(talk, kind):
    sent = {**LOGS[kind], "details": {**LOGS[kind].get("details", {}), "notes": NOTE}}
    empty = ok(talk("get_log"))["totals"]
    out = talk("log", kind=kind, **sent)
    assert out["error"] == "invalid_field" and "notes" in out["message"] + str(out.get("field")), out
    assert ok(talk("get_log"))["totals"] == empty


@pytest.mark.parametrize("value", [80.25, 80, 80.0])
def test_a_measurements_number_is_kept_as_sent_with_a_note_beside_it(talk, value):
    plain = ok(talk("log", kind="waist", date=YESTERDAY, details={"value": value}))["measurement"]
    noted = ok(talk("log", kind="waist", details={"value": value}, notes=NOTE))["measurement"]
    differ = {k for k in {*plain, *noted} if plain.get(k) != noted.get(k)}
    assert differ == {"id", "date", "notes"} and noted["notes"] == NOTE
    log = ok(talk("get_log", days=2))
    [first], [second] = (day_rows(log, on)["measurement"] for on in (YESTERDAY, TODAY))
    assert first["value"] == second["value"] == value and "notes" not in first and second["notes"] == NOTE


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
@pytest.mark.parametrize("kind", NEW)
def test_mixed_log_refuses_a_note_in_the_words_it_always_had(mixed, kind):
    client, token, uid = mixed
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    out = call(client, token, "log", kind=kind, notes=NOTE, **LOGS[kind])
    assert (out["error"], out["message"], out["fix"], out["field"]) == (
        "invalid_field", f"{kind} takes no notes.", "Leave notes out: only lifts and cardio take notes.", "notes")
    out = ok(call(client, token, "log", kind=kind, **LOGS[kind]))
    assert "notes" not in json.dumps(out)


# ---------------------------------------------------------------- an edit

@pytest.mark.parametrize("nothing", [{}, {"note_kind": None, "subject": None}], ids=["left out", "null"])
@pytest.mark.parametrize("kind", CHANGE)
def test_an_edit_of_each_entry_takes_a_note_and_a_null_note_kind_or_subject_is_nothing_sent(talk, kind, nothing):
    entry_id = climb(talk.uid) if kind == "climb" else made(kind, ok(talk("log", kind=kind, **LOGS[kind])))

    def edit(**changes):
        return ok(talk("edit_entry", kind=kind, entry_id=entry_id, revision=revision_of(talk, kind, entry_id),
                       **changes, **nothing))
    out = edit(notes=NOTE, **CHANGE[kind])
    assert set(out["changed"]) >= {"notes", *CHANGE[kind]} - {"portion", "minutes"}
    assert out["after"]["notes"] == NOTE and "note_kind" not in out["changed"] and "subject" not in out["changed"]
    [row] = day_rows(ok(talk("get_log")))[kind]
    assert row["notes"] == NOTE
    out = edit(notes=None)
    assert out["changed"] == ["notes"] and out["before"]["notes"] == NOTE and not out["after"].get("notes")


def test_a_refused_edit_of_an_entry_is_the_same_with_note_kind_null_or_left_out(talk):
    entry_id = made("bodyweight", ok(talk("log", kind="bodyweight", **LOGS["bodyweight"])))
    sent = dict(kind="bodyweight", entry_id=entry_id, revision=1)
    assert talk("edit_entry", **sent, minutes=3) == talk("edit_entry", **sent, minutes=3, note_kind=None, subject=None)
    wrong = talk("edit_entry", **sent, subject="body")
    assert wrong["error"] == "invalid_field"
    [row] = day_rows(ok(talk("get_log")))["bodyweight"]
    assert row["revision"] == 1  # nothing written by any of the three


# ---------------------------------------------------------------- get_log and climbs

def test_get_log_gives_climbs_on_their_day_and_a_day_with_none_has_no_such_key(talk):
    ok(talk("log", kind="bodyweight", date=YESTERDAY, details={"kg": 80}))
    before = ok(talk("get_log", days=2))
    assert all("climbs" not in d for d in before["days"])
    entry_id = climb(talk.uid)
    ok(talk("edit_entry", kind="climb", entry_id=entry_id, revision=1, notes=NOTE))
    after = ok(talk("get_log", days=2))
    [row] = day_rows(after)["climb"]  # a day with only climbs
    assert row["id"] == entry_id and row["notes"] == NOTE and "1 climb" in after["summary"]
    [yesterday] = [d for d in after["days"] if d["date"] == YESTERDAY]
    assert yesterday == [d for d in before["days"] if d["date"] == YESTERDAY][0]
    assert after["totals"] == before["totals"]


# ---------------------------------------------------------------- a loose note, start to end

def test_a_loose_note_is_saved_read_edited_deleted_and_restored(talk):
    ok(talk("log", kind="bodyweight", **LOGS["bodyweight"]))
    saved = ok(talk("log", kind="context", date=TODAY, details={"text": NOTE}))
    assert (saved["note"]["kind"], saved["note"]["subject"], saved["note"]["text"]) == (None, None, NOTE)
    again = ok(talk("log", kind="context", date=TODAY, details={"text": NOTE}))
    assert again["duplicate"] is True and again["note"]["kind"] is None

    def reads():
        several = ok(talk("get_data", queries=[{"area": "context"}]))
        return {"get_data": ok(talk("get_data", area="context"))["relevant"],
                "in queries": several["results"][0]["result"]["relevant"],
                **{f: ok(talk(f, context=True, **more)).get("context", []) for f, more in (
                    ("get_trends", {}), ("get_goals", {}), ("get_progress", {"exercise": "Back Squat"}))}}
    ok(talk("log", kind="lifts", **LOGS["lifts"]))
    for where, found in reads().items():
        assert [(n["text"], n["kind"], n["subject"]) for n in found] == [(NOTE, None, None)], where
    assert NOTE in json.dumps(ok(talk("get_data", area="context", view="markdown")))
    note = {"kind": "context", "entry_id": saved["id"]}
    out = ok(talk("edit_entry", **note, revision=1, text=OTHER))
    assert out["after"]["text"] == OTHER and out["after"]["kind"] is None
    out = ok(talk("edit_entry", **note, revision=2, subject="body", note_kind="fact"))
    assert (out["after"]["kind"], out["after"]["subject"]) == ("fact", "body")
    out = ok(talk("edit_entry", **note, revision=3, subject=None, note_kind=None))
    assert (out["after"]["kind"], out["after"]["subject"]) == (None, None)
    asked = talk("delete_entry", **note, revision=4)
    assert asked.get("error") != "internal_error" and NOTE not in json.dumps(asked.get("links", {}))
    from app.services import memory
    ok(memory.delete(talk.uid, saved["id"], "web", revision=4))
    assert all(found == [] for found in reads().values())
    back = ok(talk("restore_entry", **note, revision=5))
    assert (back["entry"]["text"], back["entry"]["kind"], back["entry"]["subject"]) == (OTHER, None, None)
    undone = ok(talk("restore_entry", **note, revision=6, undo_edit=True))
    assert undone["entry"]["kind"] == "fact"


def models(schema) -> list:
    """Every object schema with properties, anywhere in it."""
    found = []
    if isinstance(schema, dict):
        if isinstance(schema.get("properties"), dict):
            found.append(schema)
        for value in schema.values():
            found += models(value)
    elif isinstance(schema, list):
        for value in schema:
            found += models(value)
    return found


def may_be_null(schema) -> bool:
    return schema.get("type") == "null" or any(may_be_null(s) for s in schema.get("anyOf", ()))


def test_no_folded_model_needs_a_notes_kind_or_subject_as_text(talk):
    held = 0
    for name, tool in listed(talk.client, talk.token).items():
        for model in models(tool.get("outputSchema")):
            fields = model["properties"]
            if {"text", "kind", "subject", "effective_on"} <= set(fields):
                held += 1
                assert may_be_null(fields["kind"]) and may_be_null(fields["subject"]), (name, model.get("title"))
    assert held >= 5  # get_data, get_progress, get_trends, get_goals and an edit


@pytest.mark.parametrize("mixed", ["notes, no food"], indirect=True)
def test_a_mixed_surface_publishes_a_note_as_it_was(mixed):
    client, token, _ = mixed
    seen = [m["properties"] for t in listed(client, token).values() for m in models(t.get("outputSchema"))
            if {"text", "kind", "subject", "effective_on"} <= set(m["properties"])]
    assert seen and not any(may_be_null(p["kind"]) or may_be_null(p["subject"]) for p in seen)


# ---------------------------------------------------------------- guide and the instructions

def test_the_guide_says_where_notes_go_with_each_kind(talk):
    from app import agent_text
    for kind in NEW:
        answer = ok(talk("guide", topic=kind))
        names = list(answer["top"])
        assert "notes" in names and names.index("notes") == names.index("date") + 1, (kind, names)
        assert "notes" not in answer["details"]["properties"], kind
        if kind == "food":
            item = answer["details"]["$defs"][answer["details"]["properties"]["entries"]["items"]["$ref"].split("/")[-1]]
            assert "notes" in item["properties"]
    context = ok(talk("guide", topic="context"))
    assert context["how"] == agent_text.CONTEXT_HOW and context["details"]["required"] == ["text"]
    assert context["top"]["date"].startswith("The day the note became true, YYYY-MM-DD. Send it with a remark on a day")
    fields = context["details"]["properties"]
    assert fields["kind"]["description"].startswith("Leave out unless the person's words give one: constraint")
    assert fields["subject"]["description"] == (
        "What a lasting fact is about: aims, body, food, training, or gaps (what the logged data misses).")


@pytest.mark.parametrize("mixed", ["notes, no food", "five, no notes"], indirect=True)
def test_mixed_the_guide_answers_as_it_did(mixed):
    client, token, _ = mixed
    for kind in NEW:
        assert "notes" not in ok(call(client, token, "guide", topic=kind))["top"], kind
    if config.get_settings().memory_writer:
        context = ok(call(client, token, "guide", topic="context"))
        assert set(context["details"]["required"]) >= {"text", "subject"}


def test_building_a_folded_answer_changes_no_shared_one(talk):
    before = json.dumps(guides.answer("bodyweight", measures=True, activities=True, memory=True), sort_keys=True)
    ok(talk("guide", topic="bodyweight"))
    ok(talk("guide", topic="food"))
    ok(talk("guide", topic="context"))
    assert json.dumps(guides.answer("bodyweight", measures=True, activities=True, memory=True), sort_keys=True) == before


def test_the_folded_instructions_fit(talk):
    assert len(initialized(talk.client, talk.token)["instructions"]) <= 4096


# ---------------------------------------------------------------- nobody else reads a note

def test_person_b_reads_none_of_as_entry_notes(talk, make_user):
    ids = {kind: made(kind, ok(talk("log", kind=kind, notes=NOTE, **LOGS[kind]))) for kind in LOGS}
    ids["climb"] = climb(talk.uid)
    ok(talk("edit_entry", kind="climb", entry_id=ids["climb"], revision=1, notes=NOTE))
    b = make_user(time_zone="UTC")
    token = sign(claims(sub=b.subject), seed=False)

    def other(function, **arguments):
        return call(talk.client, token, function, **arguments)
    answers = [other("get_log", days=7), other("what_is_logged"), other("get_trends"), other("get_goals"),
               other("get_progress", exercise="Back Squat"),
               *(other("get_data", area=a) for a in ("bodyweight", "measurements", "food", "cardio", "lifts"))]
    for kind, entry_id in ids.items():
        for out in (other("edit_entry", kind=kind, entry_id=entry_id, revision=1, notes="mine"),
                    other("delete_entry", kind=kind, entry_id=entry_id, revision=1),
                    other("restore_entry", kind=kind, entry_id=entry_id, revision=1)):
            assert out["error"] == "not_found", (kind, out)
            answers.append(out)
    assert NOTE not in json.dumps(answers)
    assert all(rows and rows[0]["notes"] == NOTE for rows in day_rows(ok(talk("get_log"))).values())


def test_the_owners_pages_and_the_call_log_hold_no_note(talk, web_client, switched):
    for kind in LOGS:
        ok(talk("log", kind=kind, notes=NOTE, **LOGS[kind]))
    ok(talk("log", kind="context", date=TODAY, details={"text": NOTE}))
    ok(talk("get_data", area="context", filters={"query": "slept badly"}))
    talk("log", kind="food", notes=NOTE, details={"entries": [{"description": "Rice"}]})  # refused
    talk("log", kind="bodyweight", details={"kg": 80, "notes": NOTE})  # refused
    talk("log", kind="context", details={"text": NOTE})  # refused: ask_first
    with db.new_session() as s:
        rows = [{c.name: getattr(row, c.name) for c in CallLog.__table__.columns} for row in s.scalars(select(CallLog))]
    assert len(rows) >= 10
    told = json.dumps([rows, owner.owner_calls({}), owner.owner_accounts()], default=str)
    options, _ = switched
    me = web_client(**options, owner_user_id=only_user().subject)
    sign_in(me)
    pages = [page_of(me, path) for path in ("/owner/accounts", "/owner/calls", "/owner/feedback")]
    for text in (told, *pages):
        assert NOTE not in text and "slept badly" not in text


# ---------------------------------------------------------------- the evals' judge reads a call as its surface does

FOLDED_CALLS = {
    "log_bodyweight": {"kind": "bodyweight", "notes": NOTE, "details": {"kg": 80.4, "mode": "reading"}},
    "log_measurement": {"kind": "waist", "notes": NOTE, "details": {
        "value": 32, "unit": "in", "mode": "total", "occurred_at": f"{TODAY}T06:00:00Z"}},
    "log_food": {"kind": "food", "notes": NOTE, "details": {"entries": [{**RICE, "notes": OTHER}]}},
    "log_cardio": {"kind": "cardio", "notes": NOTE, "parts": [{"movement": "Outdoor Run", "minutes": 30}],
                   "details": {"occurred_at": f"{TODAY}T06:00:00Z"}},
}


def recorded(arguments, is_error=False):
    return {"name": "log", "arguments": arguments, "is_error": is_error, "result": {}}


@pytest.mark.parametrize("function", FOLDED_CALLS)
def test_a_folded_call_is_judged_as_sent_and_an_unswitched_case_judges_as_before(function):
    sent = FOLDED_CALLS[function]
    [folded] = judge.routed([recorded(sent)], folded=True)
    assert (folded["name"], folded["is_error"]) == (function, False)
    given = folded["arguments"]
    assert given["notes"] == NOTE
    for name, value in sent["details"].items():
        assert given[name] == value, name
    assert judge.judge_calls({"function": function, "ok_calls": {function: 1}, "inputs_include": {"notes": NOTE}},
                             [folded], "") == []  # a routed call goes on as it is
    [plain] = judge.routed([recorded(sent)])
    assert plain == judge.routed([recorded(sent)], folded=False)[0] and plain["is_error"] is True


def test_a_folded_call_the_surface_refuses_is_read_with_every_folded_field_it_takes():
    [refused] = judge.routed([recorded({**FOLDED_CALLS["log_bodyweight"], "colour": "red"})], folded=True)
    assert refused["is_error"] is True and refused["arguments"]["notes"] == NOTE
    assert refused["arguments"]["mode"] == "reading" and "colour" not in refused["arguments"]


@pytest.mark.parametrize("function", FOLDED_CALLS)
def test_the_judges_folded_route_agrees_with_the_folded_server(talk, function):
    sent = FOLDED_CALLS[function]
    ok(talk("log", **sent))
    assert judge.routed([recorded(sent)], folded=True)[0]["is_error"] is False

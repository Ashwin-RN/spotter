"""The call log: one row per MCP function call, and never an argument, a result or a crash's message.

The marker test sends one distinctive string in every string argument of every function, with
AUTH_DEBUG on, and then looks for it in every call-log column and every captured log line.
"""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import calllog, db, log_shape, services
from app.services import progress
from app.mcp_schemas import LOG_ARGUMENTS
from app.models import CallLog, User

from .conftest import HEADERS, rpc, sign
from .test_mcp import CALLABLE, REQUIRED, call, compact, one_user, registered_tools, tool_list

MARKER = "zq-marker-5b1e"
WEIGH_IN = {"kind": "bodyweight", "details": {"kg": 80}}  # one weigh-in as log takes it (log-and-guide.md)


def squat_parts(weight: float, reps: int = 5, sets: int = 3) -> list[dict]:
    """squat()'s sets as log's lift parts: the lift as movement."""
    return [{"movement": "Back Squat", "weight_kg": weight, "reps": reps} for _ in range(sets)]


def rows() -> list[CallLog]:
    with db.session_scope() as session:
        return list(session.scalars(select(CallLog).order_by(CallLog.id)))


def check_row(row: CallLog, function: str, ok: bool, error_code: str | None, result: dict, user_id: int | None,
              before, after) -> None:
    assert row.function == function
    assert before <= row.started_at <= after
    assert isinstance(row.ms, int) and 0 <= row.ms < 60_000  # a monotonic clock: not comparable to before/after
    assert row.ok is ok and row.error_code == error_code
    text = result["content"][0]["text"]
    assert row.result_bytes == len(text.encode("utf-8")) and text == compact(result["structuredContent"])
    assert row.user_id == user_id


def timed(client, token, name, arguments=None):
    before = db.utcnow()
    result = call(client, token, name, arguments)
    return before, result, db.utcnow()


# ---------------------------------------------------------------- one row per call

def test_a_success_writes_one_row_with_every_column(http):
    # log-and-guide.md, deploy 2: the five are reached through log, and the row is log's.
    before, result, after = timed(http, sign(), "log", {"kind": "bodyweight", "details": {"kg": 80.5}})
    assert result["isError"] is False
    [row] = rows()
    check_row(row, "log", True, None, result, one_user().id, before, after)


def test_a_duplicate_is_an_ok_row(http):
    token = sign()
    weigh_in = {"kind": "bodyweight", "details": {"kg": 80.5}}
    call(http, token, "log", weigh_in)  # a lift is never a duplicate now (gym-logging.md decision 3)
    result = call(http, token, "log", weigh_in)
    assert result["structuredContent"]["duplicate"] is True
    assert [(r.ok, r.error_code) for r in rows()] == [(True, None), (True, None)]


def test_a_service_error_writes_a_not_ok_row_with_its_code(http):
    before, result, after = timed(http, sign(), "log", {"kind": "lifts", "parts": squat_parts(100),
                                                         "date": "not-a-date"})
    assert result["structuredContent"]["error"] == "invalid_date"
    [row] = rows()
    check_row(row, "log", False, "invalid_date", result, one_user().id, before, after)


def test_a_crash_writes_a_not_ok_row(http, monkeypatch, logs):
    def crash(*args, **kwargs):
        raise KeyError("boom")

    monkeypatch.setattr(progress, "review", crash)
    before, result, after = timed(http, sign(), "get_progress")
    assert result["isError"] is True and result["structuredContent"]["error"] == "internal_error"
    [row] = rows()
    check_row(row, "get_progress", False, "internal_error", result, one_user().id, before, after)
    assert "MCP get_progress crashed: KeyError" in logs.text


def test_a_long_error_code_is_cut_to_the_column(http, monkeypatch):
    code = "an_error_code_far_longer_than_thirty_two_characters"
    monkeypatch.setattr(progress, "review", lambda *a, **k: {"error": code, "message": "m", "fix": "f"})
    result = call(http, sign(), "get_progress")
    assert result["structuredContent"]["error"] == code  # the caller sees all of it
    assert rows()[0].error_code == code[:32]


def test_a_refused_call_writes_one_bare_row_with_no_user(make_client):
    client = make_client()
    with db.session_scope() as s:
        assert s.scalars(select(User)).all() == []  # it starts with no user row
    result = call(client, sign(seed=False), "whoami")
    assert result["structuredContent"]["error"] == "consent_required"
    [row] = rows()
    assert (row.function, row.ok, row.error_code, row.user_id) == ("whoami", False, "consent_required", None)
    assert (row.tried, row.caller, row.request_id) == (None, None, None)


def test_every_function_writes_its_own_row(http):
    token = sign()
    for name in CALLABLE:  # every registered function: log and guide under their own (log-and-guide.md)
        call(http, token, name, REQUIRED.get(name, {}))
    assert [r.function for r in rows()] == CALLABLE


# ---------------------------------------------------------------- the marker

LATER = (db.utcnow().date() + timedelta(days=365)).isoformat()  # a goal's date: inputs.md D15. Was 2099-01-01

# Every string argument of every function carries the marker; the rest are valid values. The first call of
# each function fails at the service (the marker is not a date, a kind or an exercise); the second, where
# one exists, succeeds and stores the marker as the person's own text.
MARKED_CALLS = [
    ("whoami", {}),
    ("list_exercises", {"kind": MARKER, "category": MARKER, "search": MARKER}),
    # log and guide (log-and-guide.md): a kind that is no kind, a date that is no date, both refused; then the marker
    # as a lift session's notes and a food's description, kept as the person's own text. guide: no topic.
    ("log", {"kind": MARKER, "parts": [{"movement": MARKER, "weight_kg": 100, "reps": 5}], "date": MARKER,
             "notes": MARKER, "details": {"new_session": True}}),
    ("log", {"kind": "lifts", "parts": [{"movement": MARKER, "weight_kg": 100, "reps": 5}], "date": MARKER,
             "notes": MARKER}),
    ("log", {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": 5}], "notes": MARKER}),
    ("log", {"kind": "food", "details": {"entries": [{"description": MARKER, "kcal": 100}]}}),
    ("guide", {"topic": MARKER, "kind": MARKER}),
    # The five's own marked calls, sent through log since deploy 2 (L6), each marker in the same string as before.
    ("log", {"kind": "lifts", "parts": [{"movement": MARKER, "weight_kg": 100, "reps": 5}], "date": MARKER,
             "notes": MARKER}),
    ("log", {"kind": "lifts", "parts": squat_parts(100), "notes": MARKER}),
    ("log", {"kind": "bodyweight", "details": {"kg": 80}, "date": MARKER}),
    # A number with no unit, which may be sent as text (docs/rebirth.md, Stage 10): refused, the marker is no number.
    ("log", {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight": MARKER, "reps": 5}]}),
    ("log", {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "distance": MARKER, "minutes": 30}]}),
    # What a weigh-in, a body size and a session take beside the five's own fields: refused, the marker is no time.
    ("log", {"kind": "bodyweight", "details": {"kg": 80, **{field: MARKER for field in (
        "intent", "mode", "action", "proposal", "occurred_at")}}}),
    ("log", {"kind": "waist", "details": {"value": 84, "mode": MARKER, "unit": MARKER, "occurred_at": MARKER}}),
    ("log", {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30}],
             "details": {"occurred_at": MARKER}}),
    # The words the stores the site uses take beside these (docs/rebirth.md, stages 4 to 11): refused, but the import, a
    # preview with its one row refused.
    ("get_progress", {"exercise": MARKER, "scale": MARKER, "from_date": MARKER, "to_date": MARKER,
                      "recovery_gap": MARKER}),
    ("get_log", {"before": MARKER}),
    ("edit_entry", {"kind": MARKER, "entry_id": 1, "sets": [{"exercise": "Back Squat", "weight": MARKER, "reps": 5}],
                    "set_details": [{"exercise": MARKER, "weight": MARKER, "set_number": 1}],
                    **{field: MARKER for field in ("weight", "distance", "scale", "grade", "text", "until", "for_date",
                                                   "note_kind", "subject", "body_region", "state", "about",
                                                   "lasts", "unsaid")}}),
    ("import_entries", {"rows": [{"kind": "bodyweight", "date": "2026-11-09", "weight": MARKER}], "weight_unit": "kg",
                        "token": MARKER, "source": MARKER}),
    ("get_data", {"area": "context", "view": MARKER}),
    ("get_figures", {"question": MARKER, "about": MARKER, "then": MARKER, "over": MARKER, "from_date": MARKER,
                     "to_date": MARKER}),
    ("get_figures", {"question": MARKER, "about": MARKER}),  # it answers: a question is the person's own words (one-read.md B)
    ("set_goal", {"kind": MARKER, "exercise": MARKER, "measurement_kind": MARKER, "target_value": 150,
                  "target_date": MARKER, "text": MARKER, "start_value": 100, "status": MARKER,
                  "weight_unit": MARKER, "scale": MARKER, "grade": MARKER,  # units.md R12
                  "aim": MARKER, "low": MARKER, "high": MARKER,  # figures-phase-3.md, 3h
                  "direction": MARKER,  # first-chat.md, the second note of 2026-12-28
                  "amount_of": MARKER}),  # one-way-in.md: an amount to keep to each day or week
    # Each new kind, with its own string arguments marked: refused (not a measurement kind, not an activity).
    ("set_goal", {"kind": "measurement", "measurement_kind": MARKER, "target_value": 80, "target_date": LATER,
                  "text": MARKER, "start_value": 88}),
    ("set_goal", {"kind": "cardio_best", "exercise": MARKER, "distance_km": 5, "target_value": 28,
                  "target_date": LATER, "text": MARKER, "start_value": 31}),
    ("set_goal", {"kind": "lift", "exercise": "Back Squat", "target_value": 150, "text": MARKER,
                  "target_date": LATER}),
    ("get_progress", {"exercise": MARKER}),
    ("update_settings", {"time_zone": MARKER, "weight_unit": MARKER, "distance_unit": MARKER,
                         "towards": MARKER, "next_step": MARKER, "detail": MARKER, "missed": MARKER}),  # units.md
    ("get_log", {"date": MARKER, "days": 3}),
    ("log", {"kind": "measurement", "details": {"kind": MARKER, "value": 84}, "date": MARKER}),
    ("edit_entry", {"kind": MARKER, "entry_id": 1, "date": MARKER, "notes": MARKER,
                    "sets": [{"exercise": MARKER, "weight_kg": 100, "reps": 5}], "meal": MARKER,
                    "description": MARKER, "exercise": MARKER, "portion": MARKER, "word": MARKER, "moment": MARKER,
                    "method": MARKER, "unit": MARKER}),
    ("restore_entry", {"kind": MARKER, "entry_id": 1}),
    # Refused at the service, an unknown kind: a new account may delete (switch decision 2), and confirm is marked too.
    ("delete_entry", {"kind": MARKER, "entry_id": 1, "confirm": MARKER}),
    ("delete_entry", {"about": MARKER}),  # it answers: nothing of theirs is about the marker (notebook.md, E4)
    ("find_food", {"query": MARKER}),  # a read: it answers, with nothing found
    ("log", {"kind": "food", "details": {"entries": [{"description": MARKER, "meal": MARKER, "kcal": 100,
                                                      "portion": MARKER}]}, "date": MARKER}),
    ("log", {"kind": "food", "details": {"entries": [{"description": MARKER, "kcal": 100}]}}),  # succeeds
    ("save_food", {"name": MARKER, "serving_label": MARKER, "kcal_per_serving": 100}),  # succeeds
    # A saved meal's items (macros-and-asking.md): an item's own description, marked. It succeeds.
    ("save_food", {"name": "Usual lunch", "items": [{"description": MARKER, "kcal": 100, "portion": MARKER},
                                                     {"description": "Dal", "kcal": 180}]}),
    ("log", {"kind": "cardio", "parts": [{"movement": MARKER, "minutes": 30}], "date": MARKER, "notes": MARKER}),
    ("get_trends", {}),  # no string arguments: in the table so their rows are checked too
    ("get_goals", {"include_closed": True}),
    # Every string argument of the import, the rows' too: refused (the person has no time zone yet).
    ("import_entries", {"rows": [{"kind": MARKER, "date": MARKER, "notes": MARKER, "measurement_kind": MARKER,
                                  "exercise": MARKER}], "weight_unit": MARKER, "distance_unit": MARKER,
                        "length_unit": MARKER}),
    # Every word of a look: refused, the marker is no colour.
    ("set_look", {field: MARKER for field in ("colour", "hide", "show", "lead", "chart", "size", "cards")}),
    # Every text of a note, and a topic that is no topic: refused (feedback.md decision 15).
    ("send_feedback", {"text": MARKER, "doing": MARKER, "expected": MARKER, "happened": MARKER, "topic": MARKER}),
    # A routine's name and a lift's exercise: refused, the marker is no lift on the list (routines.md).
    ("save_routine", {"name": MARKER, "lifts": [{"exercise": MARKER, "sets": 3, "reps": 8}]}),
    ("get_routines", {}),
    # A program's name, its start and a day's weekday and routine (routines-and-programs.md): refused, the marker is
    # no date.
    ("save_program", {"name": MARKER, "start_on": MARKER, "blocks": [{"weeks": 4, "days": [
        {"weekday": MARKER, "routine": MARKER}]}]}),
    # get_data's text arguments (data-on-request.md): refused, the marker is no area.
    ("get_data", {"area": MARKER, "from_date": MARKER, "to_date": MARKER, "order": MARKER, "cursor": MARKER}),
]
REFUSED = 32  # the marked calls the services refuse. 31 before set_look; 33 before 2026-12-28: an activity Spotter does not know is kept as the
# person's own, so set_goal's cardio_best and get_progress of that name are answered. Was 17, before save_routine; 18 before get_data; 19 before log;
# 22 before save_program; 23 before the words of the stores the site uses,
# and 30 before the last three of them. The five's seven calls, through log
# since L6, are refused as they were: five of them


def string_fields(schema: dict) -> set[str]:
    """Every string-typed argument, nested ones as parent.child."""
    def is_string(spec: dict) -> bool:
        return spec.get("type") == "string" or any(s.get("type") == "string" for s in spec.get("anyOf", []))

    found = set()
    for prop, spec in schema["properties"].items():
        if is_string(spec):
            found.add(prop)
        arrays = [spec, *spec.get("anyOf", [])]  # an optional list is anyOf [array, null]
        ref = next((a["items"]["$ref"] for a in arrays if "$ref" in (a.get("items") or {})), None)
        if ref:
            nested = schema["$defs"][ref.rsplit("/", 1)[1]]
            found |= {f"{prop}.{p}" for p, s in nested["properties"].items() if is_string(s)}
    return found


def marked_fields(arguments: dict) -> set[str]:
    found = {k for k, v in arguments.items() if v == MARKER}
    for k, v in arguments.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            found |= {f"{k}.{p}" for p, value in v[0].items() if value == MARKER}
    return found


def test_the_marker_table_covers_every_string_argument(http):
    for tool in registered_tools(http).values():
        if tool["name"] in ("owner_calls", "owner_feedback", "owner_delete_feedback"):
            continue
        marked = set().union(*(marked_fields(a) for name, a in MARKED_CALLS if name == tool["name"]))
        # A write's key is a string argument too. Its marker is sent in tests/test_idempotency.py, for every write
        # function: sent here, it would refuse the calls after the first one that kept it (key_reused).
        own_key = {"key"} if tool["name"] in services.common.WRITE_FUNCTIONS else set()
        assert string_fields(tool["inputSchema"]) - own_key == marked, tool["name"]


def test_the_marker_table_covers_every_string_field_of_each_kind_log_takes():
    """log's own schema names only its own fields; each kind's fields are its argument model's (LOG_ARGUMENTS), which
    log reaches through route. Every string field of each kind's model carries the marker in some log call of that
    kind, as the five's own calls did before deploy 2 (L6). The key's marker is sent in tests/test_idempotency.py."""
    for function, model in LOG_ARGUMENTS.items():
        routed = [log_shape.route(a) for name, a in MARKED_CALLS if name == "log"]
        marked = set().union(*(marked_fields(r.arguments) for r in routed
                               if r.function == function and r.arguments is not None))  # None: refused on the way
        assert string_fields(model.model_json_schema()) - {"key"} == marked, function


def test_a_marker_in_every_argument_reaches_no_log_row_and_no_log_line(make_client, logs):
    client = make_client(auth_debug=True)
    token = sign()
    errors = 0
    for name, arguments in MARKED_CALLS:
        result = call(client, token, name, arguments)
        errors += result["isError"]
    assert errors == REFUSED  # the marked calls refused; the other 17 succeed
    logged = rows()
    assert len(logged) == len(MARKED_CALLS)
    for row in logged:
        for column in CallLog.__table__.columns:
            assert MARKER not in str(getattr(row, column.key)), column.name
    assert "token verified" in logs.text  # debug logging was on
    for record in logs.records:
        assert MARKER not in record.getMessage()
        assert MARKER not in str(record.args) and MARKER not in (record.exc_text or "")
    assert MARKER not in logs.text


def test_a_crash_whose_message_holds_the_marker_never_logs_it(http, monkeypatch, logs):
    def crash(*args, **kwargs):
        raise RuntimeError(f"failed while saving {MARKER}")

    monkeypatch.setattr(services, "log_bodyweight", crash)  # what log's bodyweight step calls
    result = call(http, sign(), "log", WEIGH_IN)
    assert result["structuredContent"]["error"] == "internal_error"
    assert MARKER not in result["content"][0]["text"]
    [row] = rows()
    assert row.ok is False and row.error_code == "internal_error"
    assert "RuntimeError" in logs.text and "test_calllog.py" in logs.text  # logged: type and frames
    assert MARKER not in logs.text
    assert all(MARKER not in (r.exc_text or "") and r.exc_info is None for r in logs.records)


def test_a_database_error_holding_the_marker_never_logs_it(http, monkeypatch, logs):
    def down(*args, **kwargs):
        raise OperationalError(f"SELECT '{MARKER}'", {"name": MARKER}, Exception(MARKER))

    monkeypatch.setattr(services, "log_bodyweight", down)
    result = call(http, sign(), "log", WEIGH_IN)
    assert result["structuredContent"]["error"] == "database_unavailable"
    assert "OperationalError" in logs.text and MARKER not in logs.text and MARKER not in result["content"][0]["text"]
    assert rows()[0].error_code == "database_unavailable"


def test_a_result_that_breaks_its_schema_is_an_internal_error_not_a_leak(http, monkeypatch, logs):
    monkeypatch.setattr(progress, "review", lambda *a, **k: {"today": MARKER, "how": 1, "links": {}})
    result = call(http, sign(), "get_progress")
    assert result["isError"] is True and result["structuredContent"]["error"] == "internal_error"
    assert "ValidationError" in logs.text and MARKER not in logs.text
    assert rows()[0].ok is False


def test_crash_text_is_type_and_frames_only():
    try:
        raise ValueError(MARKER)
    except ValueError as exc:
        text = calllog.crash_text(exc)
    assert text.startswith("ValueError\n") and "test_calllog.py" in text and MARKER not in text


# ---------------------------------------------------------------- a failing call-log write

@pytest.mark.parametrize("step", ["start", "finish"])
def test_a_failing_call_log_write_does_not_fail_the_call(http, monkeypatch, logs, step):
    def broken(*args, **kwargs):
        raise OperationalError("INSERT", {}, Exception("disk full"))

    monkeypatch.setattr(calllog, step, broken)
    result = call(http, sign(), "log", WEIGH_IN)
    assert result["isError"] is False and result["structuredContent"]["weigh_in"]["kg"] == 80
    assert "call log could not be written: OperationalError" in logs.text
    assert "disk full" not in logs.text


def test_start_and_finish_swallow_a_database_error(monkeypatch, logs):
    def down():
        raise OperationalError("INSERT", {}, Exception("disk full"))

    monkeypatch.setattr(db, "session_scope", down)
    assert calllog.start("log_lifts", db.utcnow(), None) is None
    assert calllog.finish(7, 1, True, None, 10) is None
    assert logs.text.count("call log could not be written: OperationalError") == 2 and "disk full" not in logs.text


def test_finish_with_no_row_does_nothing(monkeypatch):
    monkeypatch.setattr(db, "session_scope", lambda: (_ for _ in ()).throw(AssertionError("touched the database")))
    calllog.finish(None, 1, True, None, 10)


# ---------------------------------------------------------------- started before the service, completed after

def test_the_row_is_started_before_the_service_runs_and_completed_after(http, monkeypatch):
    seen = []

    def stand_in(account, data, by):
        with db.session_scope() as session:
            seen.extend((r.function, r.ok, r.error_code, r.ms, r.result_bytes, r.user_id)
                        for r in session.scalars(select(CallLog)))
        return {"error": "stand_in", "message": "Ran.", "fix": "None."}

    token = sign()
    call(http, token, "whoami")
    account = one_user().id
    monkeypatch.setattr(services, "log_bodyweight", stand_in)
    result = call(http, token, "log", WEIGH_IN)
    assert ("log", False, "in_progress", 0, 0, account) in seen  # the row was there first
    row = rows()[-1]
    assert (row.function, row.ok, row.error_code, row.user_id) == ("log", False, "stand_in", account)
    assert row.result_bytes == len(result["content"][0]["text"].encode("utf-8"))
    assert [r.function for r in rows()] == ["whoami", "log"]  # one row per call
    assert not [r for r in rows() if r.error_code == "in_progress"]


def test_a_refused_call_has_a_completed_row_too(http):
    from .test_mcp import set_switch

    token = sign()
    call(http, token, "whoami")
    set_switch(one_user().id, "log")  # switch decision 14: the one refusal left is delete_entry at log
    call(http, token, "delete_entry", {"kind": "bodyweight", "entry_id": 1})
    assert [(r.function, r.error_code) for r in rows()] == [("whoami", None), ("delete_entry", "not_allowed")]


# ---------------------------------------------------------------- the write limit under concurrent calls

KINDS = ["waist", "hips", "chest", "arm", "thigh", "steps"]
VALUES = {"waist": 84, "hips": 98, "chest": 101, "arm": 34, "thigh": 58, "steps": 9000}


def measurement(kind: str) -> dict:
    """One measurement as log takes it (log-and-guide.md): kind measurement, its own kind and value in details."""
    return {"kind": "measurement", "details": {"kind": kind, "value": VALUES[kind]}}


def seed_writes(account: int, how_many: int) -> None:
    now = db.utcnow()
    with db.session_scope() as session:
        session.add_all(CallLog(function="log_bodyweight", started_at=now, ms=1, ok=True, error_code=None,
                                result_bytes=10, user_id=account) for _ in range(how_many))


def measurements_saved() -> int:
    from tests.live import Measurement

    with db.session_scope() as session:
        return len(session.scalars(select(Measurement)).all())


def test_writes_one_after_another_stop_exactly_at_the_limit(http):
    token = sign()
    call(http, token, "whoami")
    seed_writes(one_user().id, services.WRITE_LIMIT - 2)
    answers = [call(http, token, "log", measurement(kind)) for kind in KINDS]
    assert [a["isError"] for a in answers] == [False, False, True, True, True, True]
    assert {a["structuredContent"]["error"] for a in answers[2:]} == {"too_many_writes"}
    assert measurements_saved() == 2


def test_simultaneous_writes_never_pass_the_limit(http):
    """Six calls at once, with room for two. Every call's row exists before its service counts, so no
    count misses a call queued ahead of it: at most two are saved. A burst can save fewer: a refused
    call's row counts too, so a service that counts after several rows have started may see the window
    full. That errs on the safe side."""
    import threading

    token = sign()
    call(http, token, "whoami")
    seed_writes(one_user().id, services.WRITE_LIMIT - 2)
    barrier = threading.Barrier(len(KINDS))
    answers: dict[str, dict] = {}

    def send(kind: str) -> None:
        barrier.wait()
        answers[kind] = call(http, token, "log", measurement(kind))

    threads = [threading.Thread(target=send, args=(kind,)) for kind in KINDS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert len(answers) == len(KINDS)
    saved = measurements_saved()
    refused = [a for a in answers.values() if a["isError"] and a["structuredContent"]["error"] == "too_many_writes"]
    assert saved <= 2, saved  # the limit is never passed
    assert saved + len(refused) == len(KINDS)  # every call that was not saved was refused by the limit
    assert sum(not a["isError"] for a in answers.values()) == saved
    assert all(a["structuredContent"]["wait_minutes"] >= 1 for a in refused)
    assert not [r for r in rows() if r.error_code == "in_progress"]


def test_started_at_is_utc_and_ms_is_whole(http):
    call(http, sign(), "whoami")
    row = rows()[0]
    assert row.started_at.utcoffset() == timedelta(0) and isinstance(row.ms, int)


def test_the_call_log_has_no_column_for_content():
    assert {c.name for c in CallLog.__table__.columns} == {
        "id", "user_id", "function", "started_at", "ms", "ok", "error_code", "result_bytes",
        "request_id", "caller", "tried", "outcome", "step", "frame", "notes",  # the trace (trace.md decision 3)
        "app"}  # the calling app's name alone (first-chat.md C1): tests/test_traces_and_tries.py holds what it may be


# ---------------------------------------------------------------- a lone surrogate

# What a JSON escape for half of a surrogate pair becomes once parsed: a string that cannot be encoded as UTF-8.
SURROGATE = chr(0xD83D)


def with_surrogates(arguments: dict) -> dict:
    """The marked calls, with a lone surrogate wherever the marker was."""
    def swap(value):
        if value == MARKER:
            return SURROGATE
        if isinstance(value, list):
            return [swap(item) for item in value]
        if isinstance(value, dict):  # log's details, and the food entries inside them
            return {k: swap(v) for k, v in value.items()}
        return value

    return {k: swap(v) for k, v in arguments.items()}


def test_a_lone_surrogate_in_every_string_argument_always_gets_an_answer(make_client, logs):
    client = make_client(auth_debug=True)  # raises if the app raises
    token = sign()
    for name, arguments in MARKED_CALLS:
        sent = with_surrogates(arguments)
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": sent}}
        wire = json.dumps(body).encode("ascii")  # the surrogate travels as a JSON escape, as a client sends it
        assert (b"d83d" in wire) == (MARKER in json.dumps(arguments)), name  # log's details too
        r = client.post("/mcp", content=wire, headers={**HEADERS, "Authorization": f"Bearer {token}"})
        assert r.status_code < 500, (name, r.status_code)
        answer = r.json()
        if "error" in answer:  # the MCP library refused the request itself
            assert answer["error"]["message"], name
            continue
        result = answer["result"]
        result["content"][0]["text"].encode("utf-8")  # what came back is valid UTF-8
        if result["isError"] and result.get("structuredContent"):
            assert result["structuredContent"]["fix"], name
    for record in logs.records:
        assert record.exc_info is None, record.getMessage()
        assert "unexpected exception" not in record.getMessage()
        assert SURROGATE not in record.getMessage()
    assert all(SURROGATE not in str(getattr(row, c.key)) for row in rows() for c in CallLog.__table__.columns)


@pytest.mark.parametrize("answer", [
    {"exercises": [{"name": SURROGATE, "kind": "lift", "category": "push", "met": None, "compendium_code": None}]},
    {"error": "invalid_field", "message": f"kind '{SURROGATE}' is not one of lift, cardio.", "fix": "Use lift."},
], ids=["in a result", "in an error"])
def test_a_result_that_cannot_be_sent_is_an_internal_error(http, monkeypatch, logs, answer):
    monkeypatch.setattr(services, "list_exercises", lambda *a: answer)
    result = call(http, sign(), "list_exercises")
    assert result["isError"] is True and result["structuredContent"]["error"] == "internal_error"
    [row] = rows()
    assert row.ok is False and row.error_code == "internal_error"
    assert "UnicodeEncodeError" in logs.text and SURROGATE not in logs.text


# ---------------------------------------------------------------- values JSON cannot carry, a busy database

def test_a_result_holding_nan_is_an_internal_error(http, monkeypatch, logs):
    summary = {"today": "2026-11-09", "goals": [], "how": "How.",
               "links": {"progress": "https://x.example/progress"},
               "lifts": [{"exercise": "Back Squat", "sessions": 1, "last_trained": None,
                          "current_estimated_max_kg": float("nan"), "best_estimated_max_kg": None,
                          "slope_per_week": None, "goal_status": None}]}
    monkeypatch.setattr(progress, "review", lambda *a, **k: summary)
    result = call(http, sign(), "get_progress")
    assert result["isError"] is True and result["structuredContent"]["error"] == "internal_error"
    assert "NaN" not in result["content"][0]["text"]
    [row] = rows()
    assert row.ok is False and row.error_code == "internal_error"
    assert "ValueError" in logs.text


def test_a_pool_timeout_is_database_unavailable(http, monkeypatch, logs):
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    def busy(*args, **kwargs):
        raise PoolTimeout(f"QueuePool limit reached {MARKER}")

    monkeypatch.setattr(services, "log_bodyweight", busy)
    result = call(http, sign(), "log", WEIGH_IN)
    assert result["structuredContent"]["error"] == "database_unavailable"
    assert rows()[0].error_code == "database_unavailable"
    assert "TimeoutError" in logs.text and MARKER not in logs.text


# ---------------------------------------------------------------- a resource that crashes

class _Unreadable:
    def read_text(self, encoding=None):
        raise OSError(f"cannot read {MARKER}")


@pytest.mark.parametrize("uri, how", [
    ("spotter://exercises", "crash"), ("spotter://exercises", "database"), ("spotter://can-and-cant", "crash"),
])
def test_a_resource_that_fails_never_shows_or_logs_its_message(http, monkeypatch, logs, uri, how):
    from app import agent_text

    def crash(*args, **kwargs):
        raise RuntimeError(f"exercise list broke {MARKER}")

    def down(*args, **kwargs):
        raise OperationalError(f"SELECT '{MARKER}'", {"x": MARKER}, Exception(MARKER))

    if uri == "spotter://can-and-cant":
        monkeypatch.setattr(agent_text, "CAN_AND_CANT", _Unreadable())
    else:
        monkeypatch.setattr(services, "all_exercises", crash if how == "crash" else down)  # exercise-list.md R8
    r = rpc(http, "resources/read", {"uri": uri}, token=sign())
    assert r.status_code == 200
    assert "error" in r.json() and r.json()["error"]["message"]
    assert MARKER not in r.text and MARKER not in logs.text
    assert ("MCP resource crashed" if how == "crash" else "could not use the database") in logs.text


def test_tried_writes_the_table_word_for_log_s_kind_words_on_the_three_and_on_no_other_function():
    # log-and-guide.md, decision 52: the call row keeps the table word, so counts by kind stay comparable.
    assert log_shape.TABLE_WORDS == {"lifts": "lift_session", "bodyweight": "bodyweight",
                                     "measurement": "measurement", "food": "food_entry", "cardio": "cardio_entry"}
    for word, table in log_shape.TABLE_WORDS.items():
        for function in ("edit_entry", "delete_entry", "restore_entry"):
            assert calllog.tried(function, {"kind": word, "entry_id": 3}) == f"entry_id kind={table}", function
            assert calllog.tried(function, {"kind": table, "entry_id": 3}) == f"entry_id kind={table}", function
    for kind in ("Lifts", "lift", "waist", 5, None):  # not one of the words, as written: a name only, as before
        assert calllog.tried("delete_entry", {"kind": kind, "entry_id": 3}) == "entry_id kind", kind
    assert calllog.tried("log", {"kind": "food"}) == "kind"  # log's kind is never written: its notes say it
    assert calllog.tried("set_goal", {"kind": "lifts"}) == "kind"

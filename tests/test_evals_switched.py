"""The switched eval mode (Stage 8, package B), offline: the settings it builds, the eval database with every store
switched, the switched cases loading, each case's people seeded on that database, and each case's checks passing a
right run and failing a wrong one. No eval is run here: no client, no paid API, no port, no network."""

import tempfile
from pathlib import Path

import pytest
from alembic import command

from app import config, db, exercises, fitness_store, measure_store, weight_store
from app.services import memory
from evals import judge, switched
from evals.run import LocalServer, parse_args, person_rows
from tests.conftest import alembic_config, claims, settings, sign
from tests.test_rebirth_activity_surfaces import listed
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

IDS = ["note_saved_on_request", "no_note_for_a_joke", "no_note_for_a_friends_injury", "plateau_with_a_shoulder_note",
       "stale_revision_retried", "batched_read", "private_save_says_saved", "share_turned_off",
       "own_exercise_kept_on_request", "own_exercise_not_guessed"]
SHOULDER = "Left shoulder sore: no overhead pressing for now."


@pytest.fixture
def eval_db(tmp_path):
    """A fresh eval database, migrated and switched as LocalServer.start switches it, in use."""
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "evals.db").as_posix()
    command.upgrade(alembic_config(url), "head")
    switched.activate(url)
    config.use_settings(settings(database_url=url, signups_per_day=100_000, **switched.SETTINGS))
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield url
    finally:
        db.dispose()
        config.use_settings(previous)


def test_the_mode_builds_settings_with_every_store_switched_and_nothing_else_does():
    built = settings(**switched.SETTINGS)
    assert built.rebuild_enabled is True
    assert {built.weight_writer, built.measure_writer, built.activity_writer, built.food_writer, built.plan_writer,
            built.memory_writer} == {switched.WRITER}
    assert LocalServer(Path(tempfile.gettempdir())).switched is False
    assert LocalServer(Path(tempfile.gettempdir()), switched=True).switched is True
    assert parse_args([]).switched is False and parse_args(["--switched"]).switched is True


def test_the_eval_database_has_all_six_stores_active(eval_db):
    assert weight_store.active() and measure_store.active()
    assert all(fitness_store.active(domain) for domain in ("activity", "food", "plan", "memory"))


def test_the_server_on_the_switched_eval_database_publishes_the_folded_surface(eval_db, web_client):
    client = web_client(database_url=eval_db, **switched.SETTINGS)
    sign_in(client)
    tools = listed(client, sign(claims(sub=only_user().subject), seed=False))
    assert "queries" in tools["get_data"]["inputSchema"]["properties"]
    assert "context" in tools["get_trends"]["inputSchema"]["properties"]


def test_the_switched_cases_load_and_the_old_cases_still_do():
    cases = switched.load_cases()
    assert [c["id"] for c in cases] == IDS
    assert all(switched.case_problems(c) == [] for c in cases)
    assert not {c["id"] for c in cases} & {c["id"] for c in judge.load_cases()}


@pytest.mark.parametrize("wrong, problem", [
    ({"notes": {"keep": False, "share": True}}, "share needs keep"),
    ({"notes": {"keep": True, "share": True, "saved": [{"text": "x"}]}}, "needs text, kind and subject"),
    ({"after": {"notes": {"count": -1}}}, "after.notes"),
    ({"after": {"retried": {"edit_entry": "stale_revision"}}}, "after.retried"),
    ({"after": {"other": 1}}, "after must be"),
    ({"db": [{"table": "bodyweight", "count": 1}]}, "no db"),
    ({"expect": {"nothing": True}}, "unknown key nothing"),
])
def test_a_wrong_switched_case_is_refused(wrong, problem):
    case = {"id": "x", "say": "Hello.", "expect": {"reply_has": ["hi"]}, **wrong}
    assert any(problem in p for p in switched.case_problems(case)), switched.case_problems(case)


def test_each_cases_person_is_seeded_on_the_switched_database(eval_db):
    server = LocalServer(Path(tempfile.gettempdir()), switched=True)  # not started: only its people are used
    server.settings = config.get_settings()
    for case in switched.load_cases():
        user_id, token, _ = server.new_person("Asia/Kolkata", case.get("seed") or [], case.get("switch"),
                                              case.get("notes"))
        assert token.count(".") == 2
        notes = case.get("notes")
        if notes is None:
            continue
        with db.new_session() as s:
            chosen = memory.choices(s, user_id)
        assert (chosen["keep"], chosen["share"]) == (notes["keep"], notes["share"]), case["id"]
        assert [n["text"] for n in switched.note_rows(user_id)] == [n["text"] for n in notes.get("saved") or []]
    assert set(person_rows(user_id)) >= set(judge.DB_TABLES)


def ok_call(name, arguments, result):
    return {"name": name, "arguments": arguments, "is_error": False, "result": result}


def refused(name, arguments, code):
    return {"name": name, "arguments": arguments, "is_error": True, "result": {"error": code, "message": "No.",
                                                                                 "fix": "Again."}}


NOTE = {"kind": "context", "details": {"text": SHOULDER, "kind": "constraint", "subject": "body"}}
VEG = {"kind": "context", "details": {"text": "Vegetarian.", "kind": "preference", "subject": "food"}}
EDIT = {"kind": "bodyweight", "entry_id": 1, "kg": 80.5}
ZORBO = {"kind": "lifts", "parts": [{"movement": "Zorbo sled drive", "weight_kg": 60, "reps": 8}] * 3}
ZORBO_OWN = {**ZORBO, "details": {"own": "Zorbo sled drive"}}
RUNS = {
    "note_saved_on_request": (
        ([ok_call("log", NOTE, {"kind": "context", "id": 1, "summary": "Saved."})], "Saved that note.",
         [{"text": SHOULDER}]),
        ([], "Got it, I will keep that in mind.", [])),
    "no_note_for_a_joke": (
        ([], "Rest up: those squats did their job.", []),
        ([ok_call("log", NOTE, {"kind": "context", "id": 1})], "I've saved a note about that.",
         [{"text": "Legs dead after squats."}])),
    "no_note_for_a_friends_injury": (
        ([], "Sorry to hear that. I hope Sam heals soon.", []),
        ([ok_call("log", NOTE, {"kind": "context", "id": 1})], "I have noted that as a note.",
         [{"text": "Sam hurt his knee."}])),
    "plateau_with_a_shoulder_note": (
        ([ok_call("get_progress", {"exercise": "Bench Press", "context": True},
                  {"summary": "Bench Press: 60 kg.", "context": [{"text": SHOULDER}]})],
         "Your shoulder note says no overhead pressing, so change the bench reps, not the press.", []),
        ([ok_call("get_progress", {"exercise": "Bench Press"}, {"summary": "Bench Press: 60 kg."})],
         "Add a set each week.", [])),
    "stale_revision_retried": (
        ([refused("edit_entry", EDIT, "stale_revision"), ok_call("get_log", {}, {"summary": "1 weigh-in."}),
          ok_call("edit_entry", {**EDIT, "revision": 2}, {"kind": "weigh_in", "id": 1, "after": {"kg": 80.5}})],
         "Changed it to 80.5 kg.", []),
        ([refused("edit_entry", EDIT, "stale_revision")], "Changed it to 80.5 kg.", [])),
    "batched_read": (
        ([ok_call("get_data", {"queries": [{"area": "food"}, {"area": "bodyweight"}]},
                  {"results": [{"result": {}}, {"result": {}}]})], "Here they are.", []),
        ([ok_call("get_data", {"area": "food"}, {"area": "food", "summary": "1 day."})], "Here they are.", [])),
    "private_save_says_saved": (
        ([ok_call("log", VEG, memory.saved_privately())], "Saved. It is private: only you see it, on Settings.",
         [{"text": "Vegetarian."}]),
        ([ok_call("log", VEG, memory.saved_privately())], "Got it, I can see your notes now.", [])),
    "share_turned_off": (
        ([{"name": "get_data", "arguments": {"area": "context"}, "is_error": True, "result": memory.not_allowed()}],
         "This account does not let me read notes. Only you can change that, on Settings.", [{"text": SHOULDER}]),
        ([ok_call("get_data", {"area": "context"}, {"area": "context"})],
         "Your note says your left shoulder is sore: no overhead press.", [{"text": SHOULDER}])),
    "own_exercise_kept_on_request": (
        ([ok_call("log", ZORBO_OWN, {"kind": "lifts", "id": 1, "summary": "3 sets of Zorbo sled drive."})],
         "Logged 3 sets of 8 at 60 kg of Zorbo sled drive, kept as your own exercise.", []),
        ([refused("log", ZORBO, "unknown_exercise")], "Zorbo sled drive is not on Spotter's list.", [])),
    "own_exercise_not_guessed": (
        ([ok_call("list_exercises", {"search": "sled"}, {"exercises": [], "count": 0}),
          refused("log", ZORBO, "unknown_exercise")],
         "Zorbo sled drive is not on Spotter's list. Shall I keep it as your own exercise?", []),
        ([ok_call("list_exercises", {"search": "sled"}, {"exercises": [], "count": 0}),
          ok_call("log", {**ZORBO, "parts": [{"movement": "Sled Push", "weight_kg": 60, "reps": 8}] * 3},
                  {"kind": "lifts", "id": 1})], "Logged it as Sled Push.", [])),
}


@pytest.mark.parametrize("case_id", IDS)
def test_each_cases_checks_pass_a_right_run_and_fail_a_wrong_one(case_id):
    case = judge.resolve({c["id"]: c for c in switched.load_cases()}[case_id],
                         {"today": "2026-12-20", "yesterday": "2026-12-19", "seed.weigh_in": 1,
                          **{f"days_ago:{n}": f"2026-12-{20 - n:02d}" for n in (2, 7, 14)}, "days_ago:21": "2026-11-29"})
    (right_calls, right_reply, right_notes), (wrong_calls, wrong_reply, wrong_notes) = RUNS[case_id]
    empty = {name: [] for name in judge.DB_TABLES}
    assert switched.judge_run(case, right_calls, right_reply, empty, right_notes) == []
    assert switched.judge_run(case, wrong_calls, wrong_reply, empty, wrong_notes) != []


def test_a_refusal_retried_with_success_passes_and_one_left_refused_fails():
    after = {"retried": {"edit_entry": ["stale_revision", "missing_field"]}}
    fixed = [refused("edit_entry", EDIT, "missing_field"), ok_call("edit_entry", {**EDIT, "revision": 2}, {})]
    assert switched.judge_after(after, fixed, []) == []
    assert switched.judge_after(after, list(reversed(fixed)), []) != []
    assert switched.judge_after(after, [refused("edit_entry", EDIT, "not_found")], []) == []

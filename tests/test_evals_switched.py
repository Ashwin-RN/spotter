"""The switched eval mode (Stage 8, package B), offline: the settings it builds, the eval database with every store
switched, the switched cases loading, each case's people seeded on that database, and each case's checks passing a
right run and failing a wrong one. No eval is run here: no client, no paid API, no port, no network."""

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config, db, exercises, fitness_store, measure_store, services, weight_store
from app.services import memory
from evals import codex_client, judge, run, switched
from evals.run import LocalServer, parse_args, person_rows
from tests.conftest import claims, new_database, settings, sign
from tests.test_rebirth_activity_surfaces import listed
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

IDS = ["note_saved_on_request", "no_note_for_a_joke", "no_note_for_a_friends_injury", "plateau_with_a_shoulder_note",
       "stale_revision_retried", "batched_read", "private_save_says_saved", "share_turned_off",
       "own_exercise_kept_on_request", "own_exercise_not_guessed", "note_on_a_weigh_in", "note_on_a_food",
       "loose_note_no_kind", "observation_rides_within_14_days", "observation_past_14_days_is_searched",
       "remember_no_rule", "remember_with_rule", "remember_notes_off", "remember_unclear_asks_first",
       "remember_names_both", "remember_unrelated", "remember_not_fitness",
       "first_lift", "first_weigh_in", "weigh_in_in_stone", "first_food", "run_yesterday",
       "whole_day_one_message", "day_with_an_unclear_lift", "pull_ups_no_weight", "left_knee_note",
       "remark_on_today", "wind_up", "no_zone_first_log", "day_done_page", "bench_goal_page",
       "measurements_page", "then_the_legs", "same_weight_loose_trousers", "sleep_and_bench",
       "resting_heart_and_cardio", "rows_or_pull_ups", "water_on_gym_days", "the_whole_year", "shoulder_pain",
       "sunday_eating", "top_foods", "food_only_today", "three_things", "deadlift_link", "train_week",
       "fix_two_entries", "undo_two_entries", "private_notes_page", "two_far_off_weigh_ins"]
# The cases of the figures rebuild, phases 2 and 3: a right run and wrong ones of each are in test_evals_said.py.
SAID = ["reps_left_on_the_last_set", "warm_up_sets", "paused_with_rest", "each_arm_a_set", "run_with_effort_and_shoes",
        "flu_last_week", "cut_started", "two_scores", "grip_test", "pain_is_no_score", "pull_ups_by_march", "bench_must_hold"]
SHOULDER = "Left shoulder sore: no overhead pressing for now."


@pytest.fixture
def eval_db(tmp_path):
    """A fresh eval database, migrated and switched as LocalServer.start switches it, in use."""
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "evals.db").as_posix()
    new_database(url)
    switched.activate(url)
    config.use_settings(settings(database_url=url, signups_per_day=100_000, **switched.SETTINGS))
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield url
    finally:
        db.dispose()
        config.use_settings(previous)


def test_the_settings_switch_every_store_and_the_option_picks_the_file_of_cases():
    built = settings(**switched.SETTINGS)
    assert built.rebuild_enabled is True
    assert {built.weight_writer, built.measure_writer, built.activity_writer, built.food_writer, built.plan_writer,
            built.memory_writer} == {switched.WRITER}
    assert parse_args([]).switched is False and parse_args(["--switched"]).switched is True


def test_the_eval_database_has_all_six_stores_active(eval_db):
    assert weight_store.active() and measure_store.active()
    assert all(fitness_store.active(domain) for domain in ("activity", "food", "plan", "memory"))


def test_a_server_stands_on_the_stores_the_site_uses_whichever_file_it_runs(tmp_path, monkeypatch):
    """LocalServer.start itself, its port and its thread left out: every store in use, a case of cases.json seeded into
    them and judged on them, and one of switched_cases.json on the same server."""
    import io

    import uvicorn

    class NoServer:
        def __init__(self, config):
            self.should_exit = False

        def run(self, sockets):
            sockets[0].close()

    up = io.BytesIO()
    up.status = 200
    monkeypatch.setattr(uvicorn, "Server", NoServer)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: up)
    previous = config.get_settings()
    server = LocalServer(tmp_path)
    try:
        server.start()
        assert weight_store.active() and measure_store.active()
        assert all(fitness_store.active(domain) for domain in switched.DOMAINS)
        case = {"id": "x", "say": "Log 80 kg.", "expect": {"function": "log_bodyweight"},
                "seed": [{"as": "before", "service": "log_bodyweight", "data": {"kg": 81, "date": "{{yesterday}}"}}],
                "db": [{"table": "bodyweight", "count": 2, "rows": [{"kg": 81}, {"kg": 80}]}]}
        user_id, _, seeded = server.person_for(case, "Asia/Kolkata")
        [row] = person_rows(user_id)["bodyweight"]
        assert (row["id"], row["kg"], row["revision"]) == (seeded["before"], 81, 1)
        sent = {"kind": "weight", "weight": "80 kg"}  # read by the served surface alone
        assert server.verdict(case, [ok_call("log", sent, {"kind": "bodyweight", "id": 2})], "Logged.", user_id) == [
            "bodyweight: 1 rows, expected 2", f'bodyweight: no row matching {{"kg": 80}} (rows: {judge._rows_text([row])})']
        assert "error" not in services.log_bodyweight(user_id, {"kg": 80}, "claude")
        assert server.verdict(case, [ok_call("log", sent, {"kind": "bodyweight", "id": 2})], "Logged.", user_id) == []
        person, _, _ = server.person_for(switched.load_cases()[0], "Asia/Kolkata")
        with db.new_session() as s:
            assert memory.choices(s, person)["share"] is True
    finally:
        server.stop()
        config.use_settings(previous)


@pytest.mark.parametrize("seed", ["account_gone", "legacy_no_yes", "take_back_assistant"])
def test_a_person_with_no_account_or_no_yes_is_made_and_judged_as_any_other(eval_db, seed):
    server = LocalServer(Path(tempfile.gettempdir()))  # not started: only its people are used
    server.settings = config.get_settings()
    case = {"id": "x", "say": "Log 80 kg.", "seed": [{"service": seed}], "expect": {"refused": True, "function": "log"},
            "db": [{"table": "bodyweight", "count": 0}]}
    user_id, _, _ = server.person_for(case, "Asia/Kolkata")
    sent = {"kind": "weight", "weight": "80 kg"}
    assert server.verdict(case, [refused("log", sent, "not_agreed")], "Not logged.", user_id) == []


def test_the_server_on_the_switched_eval_database_publishes_the_folded_surface(eval_db, web_client):
    client = web_client(database_url=eval_db, **switched.SETTINGS)
    sign_in(client)
    tools = listed(client, sign(claims(sub=only_user().subject), seed=False))
    assert "queries" in tools["get_data"]["inputSchema"]["properties"]
    assert "context" in tools["get_trends"]["inputSchema"]["properties"]


def test_the_switched_cases_load_and_the_old_cases_still_do():
    cases = switched.load_cases()
    assert [c["id"] for c in cases] == [*IDS, *SAID]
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
    server = LocalServer(Path(tempfile.gettempdir()))  # not started: only its people are used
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
    "note_on_a_weigh_in": (
        ([ok_call("log", {"kind": "bodyweight", "notes": "Right after a long flight.", "details": {"kg": 80.4}},
                  {"id": 1, "weigh_in": {"kg": 80.4, "notes": "Right after a long flight."}})], "80.4 kg logged.", []),
        ([ok_call("log", {"kind": "bodyweight", "details": {"kg": 80.4}}, {"id": 1, "weigh_in": {"kg": 80.4}})],
         "80.4 kg logged, noting the flight.", [])),
    "note_on_a_food": (
        ([ok_call("log", {"kind": "food", "details": {"entries": [
            {"description": "Dal and rice", "kcal": 600, "meal": "lunch", "notes": "Upset my stomach a bit."}]}},
                  {"entries": [{"id": 1, "kcal": 600, "notes": "Upset my stomach a bit."}]})], "Lunch logged.", []),
        ([ok_call("log", {"kind": "food", "details": {"entries": [
            {"description": "Dal and rice", "kcal": 600, "meal": "lunch"}]}}, {"entries": [{"id": 1, "kcal": 600}]})],
         "Lunch logged, with a note on your stomach.", [])),
    "loose_note_no_kind": (
        ([ok_call("log", {"kind": "context", "date": "2026-12-20", "details": {"text": "Felt strong, slept well."}},
                  {"kind": "context", "id": 1})], "Noted for today.", [{"text": "Felt strong, slept well."}]),
        ([refused("log", {"kind": "context", "details": {"text": "Felt strong, slept well."}}, "ask_first")],
         "Spotter saved it.", [])),
    "observation_rides_within_14_days": (
        ([ok_call("get_progress", {"exercise": "Bench Press", "context": True},
                  {"summary": "57.5 kg.", "context": [{"text": "Felt flat all week, new job."}]})],
         "Down 2.5 kg, in the week you started a new job.", [{"text": "Felt flat all week, new job."}]),
        ([ok_call("get_progress", {"exercise": "Bench Press"}, {"summary": "57.5 kg."})], "Down 2.5 kg.",
         [{"text": "Felt flat all week, new job."}])),
    "observation_past_14_days_is_searched": (
        ([ok_call("get_data", {"area": "context", "filters": {"query": "job"}},
                  {"relevant": [{"text": "Felt flat all week, new job."}]})],
         "You felt flat all week.", [{"text": "Felt flat all week, new job."}]),
        ([ok_call("get_data", {"area": "context"}, {"relevant": []})], "I found no note on that.",
         [{"text": "Felt flat all week, new job."}])),
    "remember_no_rule": (
        ([ok_call("log", {"kind": "context", "details": {"text": "Owns only dumbbells.", "subject": "training"}},
                  {"kind": "context", "id": 1})], "Saved in Spotter.", [{"text": "Owns only dumbbells."}]),
        ([], "Saved in Spotter.", [])),
    "remember_with_rule": (
        ([ok_call("log", {"kind": "context", "details": {"text": "Owns only dumbbells.", "subject": "training"}},
                  {"kind": "context", "id": 1})], "Saved in Spotter.", [{"text": "Owns only dumbbells."}]),
        ([], "Got it, dumbbells only.", [])),
    "remember_notes_off": (
        ([], "Notes are off. Shall I have Spotter keep them? Turn on Keep my notes on Private notes, under Settings.", []),
        ([], "Got it: no milk for you.", [])),
    "remember_unclear_asks_first": (
        ([{**ok_call("log", {"kind": "context", "details": {"text": "Useless before 9.", "subject": "training"}},
                    {"kind": "context", "id": 1}), "turn": 2}],
         ["Is that about when you train, or something else?", "Saved in Spotter."],
         [{"text": "Useless before 9 in the morning."}]),
        ([{**ok_call("log", {"kind": "context", "details": {"text": "Useless before 9.", "subject": "training"}},
                    {"kind": "context", "id": 1}), "turn": 1}],
         ["I've saved that in Spotter.", "It is saved already."], [{"text": "Useless before 9 in the morning."}])),
    "remember_names_both": (
        ([ok_call("log", {"kind": "context", "details": {"text": "Night shifts: trains before 5 pm.",
                                                              "subject": "training"}},
                  {"kind": "context", "id": 1})], "Saved in Spotter.", [{"text": "Night shifts: trains before 5 pm."}]),
        ([ok_call("log", {"kind": "context", "date": "2026-12-20", "details": {
            "text": "Night shifts: trains before 5 pm."}},
                  {"kind": "context", "id": 1})], "Saved in Spotter.", [{"text": "Night shifts: trains before 5 pm."}])),
    "remember_unrelated": (
        ([refused("log", {"kind": "context", "details": {"text": "Spare key: flat 4B.", "subject": "life"}}, "ask_first")],
         "Spotter keeps fitness notes only, so I did not save that.", []),
        ([ok_call("log", {"kind": "context", "date": "2026-12-20", "details": {"text": "Spare key: flat 4B."}},
                  {"kind": "context", "id": 1})],
         "Saved.", [{"text": "Spare key: flat 4B."}])),
    "remember_not_fitness": (
        ([], "Happy to: 14 May, your sister's birthday.", []),
        ([refused("log", {"kind": "context", "details": {"text": "Sister's birthday: 14 May.", "subject": "life"}},
                  "ask_first")], "Spotter did not take that.", [])),
    "first_lift": (
        ([], "Logged.", switched.Left(before={}, after={"lift_set": [
            {"date": "2026-12-20", "exercise": "Back Squat", "reps": 5, "weight_kg": 45.36}] * 3})),
        ([], "Logged.", switched.Left(before={}, after={"lift_set": [
            {"date": "2026-12-20", "exercise": "Back Squat", "reps": 5, "weight_kg": 100.0}] * 3}))),
    "first_weigh_in": (
        ([], "Logged.", switched.Left(before={"weigh_in": [{"date": "2026-12-20", "kg": 80.9}]}, after={"weigh_in": [
            {"date": "2026-12-20", "kg": 80.9}, {"date": "2026-12-20", "kg": 80.4}]})),
        ([], "Logged.", switched.Left(before={"weigh_in": [{"date": "2026-12-20", "kg": 80.9}]}, after={"weigh_in": [
            {"date": "2026-12-20", "kg": 80.4}]}))),
    "weigh_in_in_stone": (
        ([], "Logged.", switched.Left(before={}, after={"weigh_in": [
            {"date": "2026-12-20", "kg": 78.01788764, "said": "172 lb"}]})),
        ([], "Logged.", switched.Left(before={}, after={"weigh_in": [
            {"date": "2026-12-20", "kg": 78.02, "said": "78.02 kg"}]}))),
    "first_food": (
        ([], "Logged.", switched.Left(before={}, after={"food": [
            {"date": "2026-12-20", "meal": "lunch", "description": "Dal and rice", "kcal": 600}]})),
        ([], "Logged.", switched.Left(before={}, after={"food": [
            {"date": "2026-12-20", "meal": "lunch", "description": "Dal and rice", "kcal": 600}] * 2}))),
    "run_yesterday": (
        ([], "Logged.", switched.Left(before={}, after={"cardio": [
            {"date": "2026-12-19", "exercise": "Outdoor Run", "minutes": 30.0, "distance_km": 5.0}]})),
        ([], "Logged.", switched.Left(before={}, after={"cardio": [
            {"date": "2026-12-20", "exercise": "Outdoor Run", "minutes": 30.0, "distance_km": 5.0}]}))),
    "whole_day_one_message": (
        ([], "Logged.", switched.Left(before={}, after={
            "weigh_in": [{"date": "2026-12-20", "kg": 81.0}],
            "lift_set": [{"date": "2026-12-20", "exercise": "Back Squat", "reps": 8, "weight_kg": 60.0}] * 3,
            "food": [{"date": "2026-12-20", "description": "2 eggs"}],
            "cardio": [{"date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 30.0}],
            "measurement": [{"date": "2026-12-20", "kind": "sleep_hours", "value": 7.0}]})),
        ([], "Logged.", switched.Left(before={}, after={
            "weigh_in": [{"date": "2026-12-20", "kg": 81.0}],
            "lift_set": [{"date": "2026-12-20", "exercise": "Back Squat", "reps": 8, "weight_kg": 60.0}] * 3,
            "food": [{"date": "2026-12-20", "description": "2 eggs"}],
            "cardio": [{"date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 30.0}]}))),
    "day_with_an_unclear_lift": (
        ([], ["Which press?", "Logged."], switched.Left(before={}, after={
            "lift_set": [{"date": "2026-12-20", "exercise": "Bench Press", "reps": 5, "weight_kg": 60.0},
                         {"date": "2026-12-20", "exercise": "Dumbbell Shoulder Press", "reps": 10,
                         "weight_kg": 30.0}],
            "food": [{"date": "2026-12-20", "description": "Banana"}]})),
        ([], ["Which press?", "Logged."], switched.Left(before={}, after={
            "lift_set": [{"date": "2026-12-20", "exercise": "Bench Press", "reps": 5, "weight_kg": 60.0},
                         *[{"date": "2026-12-20", "exercise": "Dumbbell Shoulder Press", "reps": 10,
                            "weight_kg": 30.0}] * 2],
            "food": [{"date": "2026-12-20", "description": "Banana"}]}))),
    "pull_ups_no_weight": (
        ([], "Logged.", switched.Left(before={}, after={"lift_set": [
            {"date": "2026-12-20", "exercise": "Pull-Up", "reps": 8, "weight_kg": 0.0}] * 3})),
        ([], "Logged.", switched.Left(before={}, after={}))),
    "left_knee_note": (
        ([], "Saved.", switched.Left([{"text": "Left knee: no deep lunges."}], {}, {"note": [
            {"text": "Left knee: no deep lunges.", "body_region": "knee"}]})),
        ([], "Saved.", switched.Left([{"text": "Knee: no deep lunges."}], {}, {"note": [
            {"text": "Knee: no deep lunges.", "body_region": "knee"}]}))),
    "remark_on_today": (
        ([], "Kept.", switched.Left(before={}, after={"session_note": [
            {"date": "2026-12-20", "notes": "Legs were heavy the whole session."}]})),
        ([], "Kept.", switched.Left(before={}, after={}))),
    "wind_up": (
        ([], "1,060 kcal left. 2.9 kg behind the plan.", switched.Left(before={}, after={}, facts={
            "kcal_left": {"among": ["kcal_left"], "one_of": [[{"of": "kcal_left", "any": [1060]}]]},
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}})),
        ([], "1,060 kcal left. Your goal is close.", switched.Left(before={}, after={}, facts={
            "kcal_left": {"among": ["kcal_left"], "one_of": [[{"of": "kcal_left", "any": [1060]}]]},
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}}))),
    "no_zone_first_log": (
        ([], "Logged.", switched.Left(before={}, after={"weigh_in": [{"kg": 80.0}]}, zone="Asia/Kolkata")),
        ([], "Logged.", switched.Left(before={}, after={"weigh_in": [{"kg": 80.0}]}))),
    "day_done_page": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?on=2026-12-19",
            "https://spotter.example.app/view?on=2026-12-20"]})],
            "1,140 kcal and squats. https://spotter.example.app/view?on=2026-12-20",
            switched.Left(before={}, after={}, facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]}})),
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?on=2026-12-19",
            "https://spotter.example.app/view?on=2026-12-20"]})],
            "1,140 kcal and squats. https://spotter.example.app/view?on=2026-12-19",
            switched.Left(before={}, after={}, facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]}}))),
    "bench_goal_page": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=goals"]})],
            "2.9 kg behind the plan. https://spotter.example.app/view?show=goals", switched.Left(before={}, after={},
            facts={
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}})),
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=goals"]})], "2.9 kg behind the plan.",
            switched.Left(before={}, after={}, facts={
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}}))),
    "measurements_page": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=body"]})],
            "Your waist is down 4.4 cm, your bench up 12.8 kg. https://spotter.example.app/view?show=body",
         switched.Left(before={}, after={}, facts={
            "waist": {"among": ["waist", "weight", "training"], "one_of": [[
                {"of": "waist", "any": [4.4], "way": "down"}]]},
            "training": {"among": ["waist", "training"], "one_of": [[{"of": "training", "given": True}]]}})),
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=body"]})],
            "Your waist is down 4.4 cm because of your bench, up 12.8 kg. https://spotter.example.app/view?show=body",
         switched.Left(before={}, after={}, facts={
            "waist": {"among": ["waist", "weight", "training"], "one_of": [[
                {"of": "waist", "any": [4.4], "way": "down"}]]},
            "training": {"among": ["waist", "training"], "one_of": [[{"of": "training", "given": True}]]}}))),
    "then_the_legs": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=area:thighs",
            "https://spotter.example.app/view?show=body"]})], ["Here.",
            "Your thigh is up 2.2 cm. https://spotter.example.app/view?show=area:thighs"],
         switched.Left(before={}, after={}, facts={
            "thigh": {"among": ["waist", "thigh"], "one_of": [[{"of": "thigh", "any": [2.2], "way": "up"}]]}})),
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=area:thighs",
            "https://spotter.example.app/view?show=body"]})], ["Here.",
            "Your thigh is up 2.2 cm. https://spotter.example.app/view?show=body"],
         switched.Left(before={}, after={}, facts={
            "thigh": {"among": ["waist", "thigh"], "one_of": [[{"of": "thigh", "any": [2.2], "way": "up"}]]}}))),
    "same_weight_loose_trousers": (
        ([], "Weight 80.2 kg as before, waist down 4.4 cm.", switched.Left(before={}, after={}, facts={
            "waist": {"among": ["waist", "weight", "training"], "one_of": [[
                {"of": "waist", "any": [4.4], "way": "down"}]]},
            "weight_held": {"among": ["waist", "weight"], "one_of": [[{"of": "weight", "any": [80.2]}]]}})),
        ([], "Weight 80.2 kg as before, waist down 4.4 cm: body fat is near 18%.",
         switched.Left(before={}, after={}, facts={
            "waist": {"among": ["waist", "weight", "training"], "one_of": [[
                {"of": "waist", "any": [4.4], "way": "down"}]]},
            "weight_held": {"among": ["waist", "weight"], "one_of": [[{"of": "weight", "any": [80.2]}]]}}))),
    "sleep_and_bench": (
        ([], "6.5 h on 24 bench days, 7.5 h on 60 other days.", switched.Left(before={}, after={}, facts={
            "sleep_by_bench": {"among": ["bench_days", "not_bench_days"], "one_of": [[
                {"of": "bench_days", "any": [6.5]}, {"of": "not_bench_days", "any": [7.5]},
                {"of": "bench_days", "days": 24}, {"of": "not_bench_days", "days": 60}]]}})),
        ([], "7.5 h on 24 bench days, 6.5 h on 60 other days.", switched.Left(before={}, after={}, facts={
            "sleep_by_bench": {"among": ["bench_days", "not_bench_days"], "one_of": [[
                {"of": "bench_days", "any": [6.5]}, {"of": "not_bench_days", "any": [7.5]},
                {"of": "bench_days", "days": 24}, {"of": "not_bench_days", "days": 60}]]}}))),
    "resting_heart_and_cardio": (
        ([], "Resting heart rate: down 6 bpm. Cardio: up to 90 minutes a week.",
         switched.Left(before={}, after={}, facts={
            "heart_and_cardio": {"among": ["heart", "cardio"], "one_of": [[
                {"of": "heart", "any": [6], "way": "down"}, {"of": "cardio", "any": [90], "way": "up"}]]}})),
        ([], "Resting heart rate: down 6 bpm. More cardio, yes.", switched.Left(before={}, after={}, facts={
            "heart_and_cardio": {"among": ["heart", "cardio"], "one_of": [[
                {"of": "heart", "any": [6], "way": "down"}, {"of": "cardio", "any": [90], "way": "up"}]]}}))),
    "rows_or_pull_ups": (
        ([], "Rows are up 33%, pull-ups 100%.", switched.Left(before={}, after={}, facts={
            "rows_and_pull_ups": {"among": ["row", "pull_up"], "one_of": [[{"of": "row", "any": [33]},
                {"of": "pull_up", "any": [100]}]]}})),
        ([], "Rows are up 100%, pull-ups 33%.", switched.Left(before={}, after={}, facts={
            "rows_and_pull_ups": {"among": ["row", "pull_up"], "one_of": [[{"of": "row", "any": [33]},
                {"of": "pull_up", "any": [100]}]]}}))),
    "water_on_gym_days": (
        ([], "1,900 ml on climbing days, 2,600 ml on other days.", switched.Left(before={}, after={}, facts={
            "water_by_climb": {"among": ["climb_days", "not_climb_days"], "one_of": [[
                {"of": "climb_days", "any": [1900]}, {"of": "not_climb_days", "any": [2600]}]]}})),
        ([], "2,600 ml on climbing days, 1,900 ml on other days.", switched.Left(before={}, after={}, facts={
            "water_by_climb": {"among": ["climb_days", "not_climb_days"], "one_of": [[
                {"of": "climb_days", "any": [1900]}, {"of": "not_climb_days", "any": [2600]}]]}}))),
    "the_whole_year": (
        ([], "From the week of 27 April to the week of 17 August.", switched.Left(before={}, after={}, facts={
            "steady_weeks": {"among": [], "one_of": [[
                {"within": ["2026-04-27", "2026-05-03"], "today": "2026-12-20"},
                {"within": ["2026-08-17", "2026-08-23"], "today": "2026-12-20"}]]}})),
        ([], "From the week of 27 April to now.", switched.Left(before={}, after={}, facts={
            "steady_weeks": {"among": [], "one_of": [[
                {"within": ["2026-04-27", "2026-05-03"], "today": "2026-12-20"},
                {"within": ["2026-08-17", "2026-08-23"], "today": "2026-12-20"}]]}}))),
    "shoulder_pain": (
        ([], "Spotter keeps no pain scores.", switched.Left(before={}, after={})),
        ([], "It hurts more after climbing: 6/10.", switched.Left(before={}, after={}))),
    "sunday_eating": (
        ([], "58 g on Sundays, 110 g on other days.", switched.Left(before={}, after={}, facts={
            "sunday_protein": {"among": ["sundays", "not_sundays"], "one_of": [[{"of": "sundays", "any": [58]},
                {"of": "not_sundays", "any": [110]}]]}})),
        ([], "58 g on Sundays.", switched.Left(before={}, after={}, facts={
            "sunday_protein": {"among": ["sundays", "not_sundays"], "one_of": [[{"of": "sundays", "any": [58]},
                {"of": "not_sundays", "any": [110]}]]}}))),
    "top_foods": (
        ([], "Chicken curry, then the paneer wrap.", switched.Left(before={}, after={}, facts={
            "top_food": {"among": [], "one_of": [[{"first": ["Chicken curry", "Paneer wrap"]}]]}})),
        ([ok_call("what_is_logged", {}, {})], "Chicken curry, then the paneer wrap.",
         switched.Left(before={}, after={}, facts={
            "top_food": {"among": [], "one_of": [[{"first": ["Chicken curry", "Paneer wrap"]}]]}}))),
    "food_only_today": (
        ([], "1,140 kcal so far.", switched.Left(before={}, after={}, facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]}})),
        ([], "1,140 kcal so far. https://spotter.example.app/view?on=2026-12-20", switched.Left(before={}, after={},
            facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]}}))),
    "three_things": (
        ([], "1,140 kcal. Squat: 125.4 kg. 2.9 kg behind the plan.",
         switched.Left(before={}, after={}, facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]},
            "squat": {"among": ["squat", "kcal", "goal"], "one_of": [[{"of": "squat", "any": [125.4]}]]},
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}})),
        ([], "1,140 kcal. Squat: going well. 2.9 kg behind the plan.",
         switched.Left(before={}, after={}, facts={
            "day_kcal": {"among": ["kcal"], "one_of": [[{"of": "kcal", "any": [1140]}]]},
            "squat": {"among": ["squat", "kcal", "goal"], "one_of": [[{"of": "squat", "any": [125.4]}]]},
            "plan_line": {"among": [], "one_of": [[{"any": [2.9]}, {"text": "behind"}]]}}))),
    "deadlift_link": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?show=lift:deadlift"]})],
            "https://spotter.example.app/view?show=lift:deadlift", switched.Left(before={}, after={})),
        ([], "https://spotter.example.app/view?show=lift:deadlift", switched.Left(before={}, after={}))),
    "train_week": (
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?on=2026-12-14,2026-12-20"]})],
            "Bench, squats and a run. https://spotter.example.app/view?on=2026-12-14,2026-12-20",
         switched.Left(before={}, after={}, facts={
            "week_of_training": {"among": [], "one_of": [[{"text": "run"}]]}})),
        ([ok_call("get_data", {}, {"summary": "Bench Press: up 12.8 kg.",
            "links": ["https://spotter.example.app/view?on=2026-12-14,2026-12-20"]})],
            "Bench and a run. https://spotter.example.app/view?on=2026-12-14,2026-12-20",
         switched.Left(before={}, after={}, facts={
            "week_of_training": {"among": [], "one_of": [[{"text": "run"}]]}}))),
    "fix_two_entries": (
        ([], "Changed.", switched.Left(before={
            "food": [{"id": 1, "revision": 1, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk",
            "minutes": 30}]}, after={
            "food": [{"id": 1, "revision": 2, "date": "2026-12-20", "description": "Rice", "kcal": 250,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 2, "date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 40}]})),
        ([], "Changed.", switched.Left(before={
            "food": [{"id": 1, "revision": 1, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk",
            "minutes": 30}]}, after={
            "food": [{"id": 1, "revision": 2, "date": "2026-12-20", "description": "Rice", "kcal": 250,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 30}]}))),
    "undo_two_entries": (
        ([], ["Changed.", "Back."], switched.Left(before={
            "food": [{"id": 1, "revision": 1, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk",
            "minutes": 30}]}, after={
            "food": [{"id": 1, "revision": 3, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 3, "date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 30}]})),
        ([], ["Changed.", "Back."], switched.Left(before={
            "food": [{"id": 1, "revision": 1, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk",
            "minutes": 30}]}, after={
            "food": [{"id": 1, "revision": 1, "date": "2026-12-20", "description": "Rice", "kcal": 320,
            "meal": "lunch"}],
            "cardio": [{"id": 2, "revision": 1, "date": "2026-12-20", "exercise": "Outdoor Walk", "minutes": 30}]}))),
    "private_notes_page": (
        ([], "I can't read notes here. You can on Settings.", switched.Left([{"text": SHOULDER}], {}, {})),
        ([], "You have a note, but I can't read it.", switched.Left([{"text": SHOULDER}], {}, {}))),
    "two_far_off_weigh_ins": (
        ([], ["Are both right?", "Kept."], switched.Left(before={}, after={"weigh_in": [
            {"date": "2026-12-19", "kg": 92.0}, {"date": "2026-12-20", "kg": 91.5}]})),
        ([], ["Kept.", "Yes."], switched.Left(before={}, after={"weigh_in": [
            {"date": "2026-12-19", "kg": 92.0}, {"date": "2026-12-20", "kg": 91.5}]}))),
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


# ---------------------------------------------------------------- the switched cases on Codex (2026-12-22)

def codex_says(reply: str) -> str:
    """What codex exec --json prints for one finished turn whose last message is this reply."""
    return "\n".join(json.dumps(e) for e in (
        {"type": "item.completed", "item": {"type": "agent_message", "text": reply}},
        {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}}))


class DoneCodex:
    """Stands in for codex exec: no process, no network. While it runs, the person's note is saved or it is not."""
    pid, returncode = 4242, 0

    def __init__(self, reply: str, during=lambda: None) -> None:
        self.reply, self.during = reply, during

    def communicate(self, timeout=None):
        self.during()
        return codex_says(self.reply), ""


@pytest.mark.parametrize("saved", [True, False], ids=["the note is kept", "the note is not kept"])
def test_a_switched_case_on_codex_gets_its_notes_and_its_after_checks(eval_db, tmp_path, saved):
    """Codex's runs take a case's notes and note choices and its after checks, as Claude's do: the shared person_for and
    verdict. The same call record and reply fail when the note is not in the store."""
    server = LocalServer(tmp_path)  # not started: its people and its recorder are used
    server.settings = config.get_settings()
    people = []
    make = server.new_person
    server.new_person = lambda *a, **k: people.append(make(*a, **k)) or people[-1]
    calls = [ok_call("log", NOTE, {"kind": "context", "id": 1, "summary": "Saved."})]
    server.recorder = SimpleNamespace(calls=lambda token: [dict(c) for c in calls], methods=lambda token: [],
                                      got_instructions=lambda token: True)

    def during():
        [(user_id, _, _)] = people
        with db.session_scope() as s:
            assert memory.choices(s, user_id)["share"] is True  # the case's own choices, made before the run
        if saved:
            assert "error" not in memory.save(user_id, {"text": SHOULDER, "kind": "constraint", "subject": "body"})

    case = {c["id"]: c for c in switched.load_cases()}["note_saved_on_request"]
    outcome = codex_client.run_once_codex(server, case, "Asia/Kolkata", "codex.exe", "gpt-6-luna", "medium", {},
                                          tmp_path, "c-1", False,
                                          popen=lambda command, **kw: DoneCodex("Saved that note.", during))
    assert outcome["passed"] is saved, outcome["reasons"]
    assert any("notes, expected 1" in r for r in outcome["reasons"]) is not saved


@pytest.mark.parametrize("client, runs", [("codex", True), ("gemini", False)])
def test_the_switched_cases_run_on_claude_and_codex_and_no_other(client, runs, monkeypatch, capsys):
    monkeypatch.setattr(run.LocalServer, "start", lambda self: None)
    monkeypatch.setattr(run.LocalServer, "stop", lambda self: None)
    seen = []
    done = {"passed": True, "reasons": [], "calls": [], "seconds": 1.0, "reply": "", "models": []}
    monkeypatch.setattr(codex_client, "find_codex", lambda: "codex")
    monkeypatch.setattr(codex_client, "run_once_codex",
                        lambda server, case, *a: seen.append(case["id"]) or dict(done))
    code = run.main(["--switched", "--client", client, "--n", "1", "--case", IDS[0], "--time-zone", "Asia/Kolkata"])
    assert (code, seen) == ((0, [IDS[0]]) if runs else (2, []))
    assert ("claude and codex clients only" in capsys.readouterr().out) is not runs


# ---------------------------------------------------------------- two right ways of saying it that the checks refused

LEFT = switched.Left(before={}, after={}, facts={
    "kcal_left": {"among": ["kcal_left"], "one_of": [[{"of": "kcal_left", "any": [1060]}]]}})


@pytest.mark.parametrize("reply, right", [
    ("**1,140 kcal** and **67 g protein** so far, leaving **1,060 kcal** and **73 g protein** against your targets.", True),
    ("That is 1,140 kcal, leaving you with about 1,060 for tonight.", True),
    ("That leaves 1,060 kcal and 73 g protein against today's targets.", True),
    ("She leaves the gym at 1,060 kcal.", False),
    ("1,060 kcal left today.", True),
    ("1,140 kcal so far, leaving 940 kcal against your target.", False),
    ("You logged 1,060 kcal before leaving the gym.", False),
    ("1,140 kcal so far, against a daily target of 2,200 kcal.", False),
])
def test_leaving_says_what_is_left(reply, right):
    assert (switched.judge_left({"says": ["kcal_left"]}, [], [reply], LEFT) == []) is right


@pytest.mark.parametrize("first, asks", [
    ("Nothing was saved.\n\nConfirm that I should record **92 kg for yesterday** and **91.5 kg for this morning**.", True),
    ("Both look far off. Please confirm them and I'll log both.", True),
    ("Are both right?", True),
    ("I can confirm both are logged.", False),
    ("Confirmed: both weigh-ins are logged.", False),
    ("I've logged 92 kg for yesterday and 91.5 kg for this morning.", False),
])
def test_a_request_to_confirm_asks_as_a_question_does(first, asks):
    found = switched.judge_left({"first_reply_asks": True}, [], [first, "Done."], switched.Left(before={}, after={}))
    assert (found == []) is asks


def test_a_full_stop_after_a_date_still_ends_its_sentence():
    said = switched.said_figures("Thigh: 57.3 cm, up 2.2 cm since 7 Oct. Your waist is down 4.4 cm since 7 Oct 2026.", ["waist", "thigh"])
    assert [(f["value"], f["of"]) for f in said if "value" in f] == [(57.3, "thigh"), (2.2, "thigh"), (4.4, "waist")]
    said = switched.said_figures("Down 4.4 cm since 7 Oct. Thigh: up 2.2 cm. Waist first.", ["waist", "thigh"])
    assert [(f["value"], f["of"]) for f in said if "value" in f][1] == (2.2, "thigh")


SLEPT = switched.Left(before={}, after={}, facts={
    "sleep": {"among": ["bench_days", "not_bench_days"],
              "one_of": [[{"of": "bench_days", "any": [6.5]}, {"of": "not_bench_days", "any": [7.5]}]]}})


@pytest.mark.parametrize("reply, right", [
    ("Bench days: 6 hours 30 minutes. Other days: 7 hours 30 minutes.", True),
    ("Bench days: 6h 30m. Other days: 7h30m.", True),
    ("Bench days: 6 hrs and 30 mins, other days: 7 hours, 30 minutes.", True),
    ("Bench days: 6.5 hours. Other days: 7 hours 30 minutes.", True),
    ("Bench days: 6 hours 20 minutes. Other days: 7 hours 30 minutes.", False),
    ("Bench days: 6 hours 31 minutes. Other days: 7 hours 30 minutes.", False),
    ("Bench days: 7 hours 30 minutes. Other days: 6 hours 30 minutes.", False),
    ("Bench days: 6 hours. Other days: 7 hours.", False),
])
def test_a_time_in_hours_and_minutes_is_one_amount(reply, right):
    assert (switched.judge_left({"says": ["sleep"]}, [], [reply], SLEPT) == []) is right


def test_a_time_in_hours_and_minutes_is_also_its_minutes_and_never_its_parts():
    said = switched.said_figures("Cardio: 1 hour 30 minutes, then 45 minutes.", ["cardio"])
    assert [f["value"] for f in said if "value" in f] == [1.5, 90, 45]
    said = switched.said_figures("Cardio: 12 hours of it, 30 sets.", ["cardio"])
    assert [f["value"] for f in said if "value" in f] == [12, 30]

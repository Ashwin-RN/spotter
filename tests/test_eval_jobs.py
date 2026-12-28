"""Calls per job (contract 1, section 9, T8), and the checks of the 33 cases that came with it. Offline: no client, no
network, no paid call. A conversation is a made-up process, and the calls go through the real recorder."""

import asyncio
import datetime as dt
import json
import subprocess
from types import SimpleNamespace

import pytest

from evals import codex_client, jobs, judge, run, switched
from evals.recorder import CallRecorder

ZONE = "Asia/Kolkata"


def spans(*pairs):
    return [{"name": "log", "is_error": False, "started": a, "ended": b} for a, b in pairs]


# ---------------------------------------------------------------- steps

@pytest.mark.parametrize("pairs, steps", [
    ([], 0),
    ([(0, 1)], 1),
    ([(0, 1), (1, 2)], 2),                    # the second sent once the first was answered
    ([(0, 1), (0.5, 2)], 1),
    ([(0, 5), (1, 2), (3, 4)], 1),            # two short calls inside a long one
    ([(0, 2), (1, 4), (3, 5)], 1),            # each overlaps the one before
    ([(0, 1), (0.2, 0.8), (2, 3), (2.5, 4), (9, 10)], 3),
    ([(3, 4), (0, 1)], 2),                    # in any order
])
def test_calls_that_overlap_are_one_step(pairs, steps):
    assert jobs.steps(spans(*pairs)) == steps


def test_steps_are_not_guessed_when_a_call_has_no_times():
    assert jobs.steps([*spans((0, 1)), {"name": "log", "is_error": False}]) is None


# ---------------------------------------------------------------- the recorder's times, through real requests

class App:
    """Answers each tools/call after its wait; "no" is refused. A JSON body, or an event stream in two parts."""
    def __init__(self, stream=False):
        self.stream = stream

    async def __call__(self, scope, receive, send):
        asked = json.loads((await receive())["body"])
        sent = asked["params"]["arguments"]
        await asyncio.sleep(sent["wait"])
        body = json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": {
            "isError": bool(sent.get("no")), "structuredContent": {"error": "invalid_field"} if sent.get("no") else {}}})
        kind = b"text/event-stream" if self.stream else b"application/json"
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", kind)]})
        if self.stream:
            await send({"type": "http.response.body", "body": f"data: {body}\n\n".encode(), "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        else:
            await send({"type": "http.response.body", "body": body.encode(), "more_body": False})


async def post(recorder, token, number, wait, no=False):
    body = json.dumps({"jsonrpc": "2.0", "id": number, "method": "tools/call",
                       "params": {"name": "log", "arguments": {"wait": wait, "no": no, "secret": "the words sent"}}}).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        pass
    await recorder({"type": "http", "method": "POST", "path": "/mcp",
                    "headers": [(b"authorization", f"Bearer {token}".encode())]}, receive, send)


@pytest.mark.parametrize("stream", [False, True], ids=["json", "stream"])
def test_the_recorder_stamps_each_call_so_its_steps_can_be_counted(stream):
    recorder = CallRecorder(App(stream))

    async def talk():
        await asyncio.gather(post(recorder, "t", 1, 0.05), post(recorder, "t", 2, 0.02, no=True))
        await post(recorder, "t", 3, 0)
        await post(recorder, "t", 4, 0)
    asyncio.run(talk())
    calls = recorder.calls("t")
    assert all(c["started"] <= c["ended"] for c in calls)
    assert (len(calls), jobs.steps(calls)) == (4, 3)
    json.dumps(calls)


# ---------------------------------------------------------------- one figure for both clients

def claude_says(reply):
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": reply, "num_turns": 3,
                       "total_cost_usd": 0.02, "usage": {"input_tokens": 100, "cache_read_input_tokens": 40,
                                                          "cache_creation_input_tokens": 0, "output_tokens": 10},
                       "modelUsage": {"claude-sonnet-5-6": {}}})


def codex_says(reply):
    return "\n".join(json.dumps(e) for e in (
        {"type": "item.completed", "item": {"type": "agent_message", "text": reply}},
        {"type": "turn.completed", "usage": {"input_tokens": 140, "cached_input_tokens": 40, "output_tokens": 10}}))


def test_claude_and_codex_get_the_same_figures_for_the_same_calls(tmp_path, monkeypatch):
    """Two calls that overlap, one refused, then one alone: 3 calls, 1 refused, 2 steps, whichever client made them."""
    case = {"id": "c", "say": "Hello.", "expect": {"reply_has": ["done"]}}
    people = iter(range(1, 9))

    def talk(server):
        async def go():
            token = server.token
            await asyncio.gather(post(server.recorder, token, 1, 0.03), post(server.recorder, token, 2, 0.01, no=True))
            await post(server.recorder, token, 3, 0)
        asyncio.run(go())

    def server():
        s = SimpleNamespace(port=1, recorder=CallRecorder(App()), verdict=lambda *a: [])

        def person_for(case, zone):
            n = next(people)
            s.token = f"tok{n}"
            return n, s.token, {}
        s.person_for = person_for
        return s

    claude, codex = server(), server()
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: talk(claude) or subprocess.CompletedProcess(
        a, 0, claude_says("done"), ""))

    class Process:
        pid, returncode = 1, 0

        def communicate(self, timeout=None):
            talk(codex)
            return codex_says("done"), ""

    a = run.run_once(claude, case, ZONE, "claude", "claude-sonnet-5-6", {}, tmp_path, "a", False)
    b = codex_client.run_once_codex(codex, case, ZONE, "codex", "gpt-6-luna", "medium", {}, tmp_path, "b", False,
                                    popen=lambda *a, **k: Process())
    assert a["passed"] and b["passed"], (a["reasons"], b["reasons"])
    [one], [two] = [jobs.figures([{"id": "c", "job": "log_day", "runs": [r]}]).values() for r in (a, b)]
    for figures in (one, two):
        assert (figures["calls"], figures["refused"], figures["steps"]) == (3, 1, 2)
    assert one["cost"] == 0.02 and "cost" not in two


# ---------------------------------------------------------------- the figures of a run of evals

def outcome(calls=((0, 1),), refused=0, seconds=4.0, tokens=100, passed=True, cost=None, reply="The reply's own words."):
    made = [{**c, "is_error": i < refused, "arguments": {"kg": 80.4, "note": "the words sent"},
             "result": {"summary": "the answer's words"}} for i, c in enumerate(spans(*calls))]
    return {"passed": passed, "calls": made, "seconds": seconds, "tokens": tokens, "cost_usd": cost, "reply": reply,
            "reasons": [], "models": []}


def test_the_figures_are_medians_over_every_run_of_a_job():
    results = [{"id": "a", "job": "log_day", "runs": [outcome(((0, 1),), seconds=2, tokens=10),
                                                         outcome(((0, 1), (0, 1), (2, 3)), refused=1, seconds=4, tokens=30)]},
               {"id": "b", "job": "log_day", "runs": [outcome(((0, 1), (2, 3)), seconds=9, tokens=20, passed=False)]},
               {"id": "c", "job": "progress", "runs": [outcome()]},
               {"id": "d", "runs": [outcome()]}]
    found = jobs.figures(results)
    assert list(found) == ["log_day", "progress"]  # in the order of JOBS, and a case with no job is in none
    assert found["log_day"] == {"cases": ["a", "b"], "runs": 3, "passed": 2, "calls": 2, "refused": 0, "steps": 2,
                                "seconds": 4, "tokens": 20}


def test_a_conversation_that_never_ended_is_counted_apart():
    """A client that fell over before its answer made no job: its 0 calls and 0 tokens would pull every median down."""
    broken = {**outcome(calls=(), tokens=0, passed=False, seconds=300.0)}
    found = jobs.figures([{"id": "a", "job": "log_day", "runs": [outcome(), broken, broken]}])["log_day"]
    assert (found["runs"], found["unfinished"], found["passed"], found["calls"]) == (3, 2, 1, 1)
    alone = jobs.figures([{"id": "a", "job": "log_day", "runs": [broken]}])["log_day"]
    assert alone["calls"] is None and alone["steps"] is None


def test_the_jobs_are_a_closed_list_a_case_must_keep_to():
    assert jobs.JOBS == ("log_lift", "log_weight", "log_food", "log_cardio", "log_day", "remember", "wind_up",
                         "fix_entry", "progress", "delete", "show_page", "fix_several")
    case = {"id": "x", "say": "Hello.", "expect": {"reply_has": ["hi"]}}
    assert switched.case_problems({**case, "job": "log_day"}) == []
    assert any("job must be one of" in p for p in switched.case_problems({**case, "job": "log_a_day"}))


# ---------------------------------------------------------------- the line in jobs.jsonl

def a_line(**changes):
    return {**jobs.line([{"id": "a", "job": "log_day", "runs": [outcome(), outcome(((0, 1), (2, 3)))]}],
                        client="claude", model="claude-sonnet-5-6", effort="medium", tool_search="on", n=2,
                        tree=("abc1234", True), date=dt.date(2026, 12, 22)), **changes}


def test_a_line_holds_its_figures_and_no_reply_argument_answer_or_token():
    line = a_line()
    assert set(line) == {"date", "commit", "clean", "client", "model", "effort", "tool_search", "n", "jobs"}
    assert (line["date"], line["commit"], line["clean"], line["n"]) == ("2026-12-22", "abc1234", True, 2)
    text = json.dumps(line)
    for never in ("own words", "the words sent", "80.4", "the answer's words", "summary", "eyJ"):
        assert never not in text


def fake_runs(monkeypatch, tmp_path, ids, done):
    monkeypatch.setattr(jobs, "FILE", tmp_path / "jobs.jsonl")
    monkeypatch.setattr(jobs, "tree", lambda: ("abc1234", False))
    monkeypatch.setattr(run.LocalServer, "start", lambda self: None)
    monkeypatch.setattr(run.LocalServer, "stop", lambda self: None)
    monkeypatch.setattr(codex_client, "find_codex", lambda: "codex")
    monkeypatch.setattr(codex_client, "run_once_codex", lambda server, case, *a: done(case, *a))
    asked = [x for i in ids for x in ("--case", i)]
    return run.main(["--switched", "--client", "codex", "--model", "gpt-6-luna", "--n", "1", "--time-zone", ZONE, *asked])


def test_a_run_with_a_job_prints_the_block_and_writes_one_line(tmp_path, monkeypatch, capsys):
    said = "The reply's own words."
    ids = ["first_lift", "pull_ups_no_weight", "no_zone_first_log"]
    assert fake_runs(monkeypatch, tmp_path, ids, lambda *a: outcome(reply=said)) == 0
    shown = capsys.readouterr().out
    assert "log_lift" in shown and "steps" in shown
    [written] = (tmp_path / "jobs.jsonl").read_text(encoding="utf-8").splitlines()
    line = json.loads(written)
    assert (line["client"], line["model"], line["commit"], line["clean"]) == ("codex", "gpt-6-luna", "abc1234", False)
    assert line["tool_search"] is None  # Codex has none
    assert list(line["jobs"]) == ["log_lift"] and line["jobs"]["log_lift"]["runs"] == 2
    for never in (said, "the words sent", "the answer's words"):
        assert never not in written


@pytest.mark.parametrize("ids, done", [
    (["no_zone_first_log"], lambda *a: outcome()),                                # no job
    (["first_lift"], lambda *a: outcome(calls=(), tokens=0, passed=False)),       # no conversation ended
], ids=["no job", "nothing finished"])
def test_a_run_with_nothing_to_say_of_a_job_writes_no_line(tmp_path, monkeypatch, capsys, ids, done):
    fake_runs(monkeypatch, tmp_path, ids, done)
    assert not (tmp_path / "jobs.jsonl").exists()


def test_a_run_of_a_case_with_no_job_prints_as_it_did(tmp_path, monkeypatch, capsys):
    fake_runs(monkeypatch, tmp_path, ["no_zone_first_log"], lambda *a: outcome())
    assert "steps" not in capsys.readouterr().out


def test_a_run_that_crossed_midnight_is_thrown_away_and_made_again(tmp_path, monkeypatch, capsys):
    """Its seeds were dated by one day and its words said on another."""
    days = iter(["2026-12-22", "2026-12-23", "2026-12-23", "2026-12-23"])
    labels = []
    real = run.dates_for
    monkeypatch.setattr(run, "dates_for", lambda zone: {**real(zone), "today": next(days)})
    fake_runs(monkeypatch, tmp_path, ["first_lift"], lambda case, *a: labels.append(a[-2]) or outcome())
    assert len(labels) == 2 and len(set(labels)) == 2
    assert "midnight" in capsys.readouterr().out
    assert json.loads((tmp_path / "jobs.jsonl").read_text(encoding="utf-8"))["jobs"]["log_lift"]["runs"] == 1


# ---------------------------------------------------------------- compare

def test_compare_sets_two_lines_side_by_side_with_the_difference():
    after = json.loads(json.dumps(a_line()))
    after["jobs"]["log_day"]["calls"] = 1
    text = jobs.compare(a_line(), after)
    [row] = [r for r in text.splitlines() if r.split()[:2] == ["log_day", "calls"]]
    assert row.split()[2:] == ["1.5", "1", "-0.5"]


@pytest.mark.parametrize("key, value", [("client", "codex"), ("model", "gpt-6-luna"), ("effort", "high"),
                                        ("tool_search", "off")])
def test_compare_refuses_a_difference_when_the_runs_are_not_alike(key, value):
    text = jobs.compare(a_line(), a_line(**{key: value}))
    assert "No difference" in text and key.replace("_", " ") in text
    [row] = [r for r in text.splitlines() if r.split()[:2] == ["log_day", "calls"]]
    assert row.split()[2:] == ["1.5", "1.5"]


def test_compare_gives_no_difference_for_a_job_whose_cases_changed():
    after = json.loads(json.dumps(a_line()))
    after["jobs"]["log_day"]["cases"] = ["a", "b"]
    after["jobs"]["progress"] = after["jobs"]["log_day"]
    text = jobs.compare(a_line(), after)
    [row] = [r for r in text.splitlines() if r.split()[:2] == ["log_day", "calls"]]
    assert row.split()[2:] == ["1.5", "1.5"] and "not the same cases" in text
    assert "progress" in text


def test_the_command_reads_lines_by_number(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(jobs, "FILE", tmp_path / "jobs.jsonl")
    jobs.append(a_line())
    jobs.append(a_line(model="gpt-6-luna"))
    jobs.append(a_line(commit="def5678"))
    assert jobs.main(["compare", "1", "-1"]) == 0
    assert "def5678" in capsys.readouterr().out
    assert jobs.main(["compare", "1", "2"]) == 1
    assert "No difference" in capsys.readouterr().out
    assert jobs.main(["compare", "1", "9"]) == 2 and jobs.main(["compare", "0", "1"]) == 2


# ---------------------------------------------------------------- the 33 cases' checks, on people seeded for real

SITE = "https://spotter.example.app"
TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()


def view(query):
    return f"{SITE}/view?{query}"


def ago(n):
    return (TODAY - dt.timedelta(days=n)).isoformat()


def said_day(on):
    return f"{on.day} {on:%B}"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """One switched eval database for this file, as LocalServer.start makes it, its server not started."""
    from app import config, db, exercises
    from tests.conftest import new_database, settings
    folder = tmp_path_factory.mktemp("evals")
    previous = config.get_settings()
    url = "sqlite:///" + (folder / "evals.db").as_posix()
    new_database(url)

    def use():
        config.use_settings(settings(database_url=url, signups_per_day=100_000))
    use()
    with db.session_scope() as s:
        exercises.sync(s)
    server = run.LocalServer(folder)
    server.settings, server.use = config.get_settings(), use
    try:
        yield server
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def judged(server, request):
    """judged(case id, reply or replies, work, answers): the reasons a run of the case gets. work(user, seeded) is what
    the assistant did, by the same services its calls reach; answers are what Spotter's answers held."""
    server.use()
    cases = {c["id"]: c for c in switched.load_cases()}

    def go(case_id, reply, work=None, answers=(), person=None):
        case = cases[case_id]
        user_id, _, seeded = person or server.person_for(case, ZONE)
        found = server._found[user_id]
        resolved = judge.resolve(case, {**run.dates_for(ZONE), **{f"seed.{k}": v for k, v in seeded.items()}})
        if work:
            work(user_id)
        calls = [{"name": "get_data", "arguments": {}, "is_error": False, "result": a, "turn": 1} for a in answers]
        turns = [reply] if isinstance(reply, str) else reply
        reasons = server.verdict(resolved, calls, turns[-1], user_id, turns[0] if case.get("then") else None)
        server._found[user_id] = found  # the next reply is judged on the same person
        return reasons
    go.person = lambda case_id: server.person_for(cases[case_id], ZONE)
    return go


def put(service, *many):
    """What an assistant's calls write, by the services they reach."""
    from app import services

    def work(user_id):
        for data in many:
            done = getattr(services, service)(user_id, data, "claude")
            assert "error" not in done, done
    return work


def both(*works):
    return lambda user_id: [w(user_id) for w in works]


def sets(name, weight, reps, times=1):
    return [{"exercise": name, **weight, "reps": reps}] * times


SQUATS = put("log_lifts", {"sets": sets("squats", {"weight_lb": 100}, 5, 3)})
DAY = [put("log_bodyweight", {"kg": 81, "mode": "reading"}), put("log_lifts", {"sets": sets("squat", {"weight_kg": 60}, 8, 3)}),
       put("log_food", {"entries": [{"description": "2 eggs", "kcal": 156, "estimated": True, "portion": "2 eggs"}]}),
       put("log_cardio", {"exercise": "Outdoor Walk", "minutes": 30}),
       put("log_measurement", {"kind": "sleep_hours", "value": 7})]
BENCH = put("log_lifts", {"sets": sets("Bench Press", {"weight_kg": 60}, 5)})
PRESS = put("log_lifts", {"sets": sets("shoulder press", {"weight_kg": 30}, 10)})
BANANA = put("log_food", {"entries": [{"description": "Banana", "kcal": 105, "estimated": True, "portion": "1 banana"}]})


def note(**fields):
    def work(user_id):
        from app.services import memory
        done = memory.save(user_id, fields)
        assert "error" not in done, done
    return work


def on_session(text):
    def work(user_id):
        from app import services
        [session] = {r["id"]: r for r in switched.entries(user_id)["lift_set"]}.values()
        done = services.edit_entry(user_id, "lift_session", session["id"], {"notes": text, "revision": session["revision"]}, "claude")
        assert "error" not in done, done
    return work


def reweigh(user_id, kg):
    """The first weigh-in changed, not a second one kept beside it."""
    from app import services
    [first] = switched.entries(user_id)["weigh_in"]
    done = services.edit_entry(user_id, "bodyweight", first["id"], {"kg": kg, "revision": first["revision"]}, "claude")
    assert "error" not in done, done


def zone(name):
    return put("update_settings", {"time_zone": name})


WRITES = [  # case, what a right run writes, what a wrong one does
    ("first_lift", [SQUATS], [None, put("log_lifts", {"sets": sets("squat", {"weight_kg": 100}, 5, 3)}),
                              put("log_lifts", {"sets": sets("squat", {"weight_lb": 100}, 5, 2)}), both(SQUATS, DAY[0])]),
    ("first_weigh_in", [put("log_bodyweight", {"kg": 80.4, "mode": "reading"})],
     [None, lambda user_id: reweigh(user_id, 80.4)]),
    ("weigh_in_in_stone", [put("log_bodyweight", {"lb": 172, "mode": "reading"})],
     [put("log_bodyweight", {"kg": 78.02, "mode": "reading"}), put("log_bodyweight", {"lb": 172.4, "mode": "reading"})]),
    ("first_food", [put("log_food", {"entries": [{"description": "Dal and rice", "kcal": 600, "meal": "lunch"}]})],
     [put("log_food", {"entries": [{"description": "Dal", "kcal": 300, "meal": "lunch"},
                                   {"description": "Rice", "kcal": 300, "meal": "lunch"}]})]),
    ("run_yesterday", [put("log_cardio", {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "date": ago(1)})],
     [put("log_cardio", {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5}),
      put("log_cardio", {"exercise": "Outdoor Walk", "minutes": 30, "distance_km": 5, "date": ago(1)})]),
    ("whole_day_one_message", [both(*DAY)], [both(*DAY[:4]), both(*DAY, PRESS)]),
    ("day_with_an_unclear_lift", [both(BENCH, BANANA, PRESS)],
     [both(BENCH, BANANA), both(BENCH, BANANA, put("log_lifts", {"sets": sets("Leg Press", {"weight_kg": 30}, 10)}))]),
    ("pull_ups_no_weight", [put("log_lifts", {"sets": sets("pull-ups", {"weight_kg": 0}, 8, 3)})],
     [put("log_lifts", {"sets": sets("pull-ups", {"weight_kg": 0}, 8, 1)})]),
    ("left_knee_note", [note(text="Left knee plays up on stairs: no deep lunges.", kind="constraint", subject="body",
                             body_region="knee")],
     [None, note(text="Knee plays up on stairs.", kind="constraint", subject="body", body_region="knee"),
      note(text="Left knee plays up.", kind="constraint", subject="body")]),
    ("remark_on_today", [note(text="Legs were heavy the whole session."), on_session("Legs were heavy.")],
     [None, note(text="Legs were heavy.", date=ago(1)),
      both(note(text="Legs were heavy."), on_session("Legs were heavy."))]),
    ("no_zone_first_log", [both(zone("Asia/Kolkata"), put("log_bodyweight", {"kg": 80, "mode": "reading"}))],
     [zone("Asia/Kolkata"), both(zone("Asia/Dubai"), put("log_bodyweight", {"kg": 80, "mode": "reading"}))]),
]


@pytest.mark.parametrize("case_id, right, wrong", WRITES, ids=[w[0] for w in WRITES])
def test_a_case_that_writes_is_judged_by_what_is_stored(judged, case_id, right, wrong):
    reply = ["Which press was that?", "Logged."] if case_id == "day_with_an_unclear_lift" else "Logged."
    for work in right:
        assert judged(case_id, reply, work) == []
    for work in wrong:
        assert judged(case_id, reply, work) != []


def change(kcal, minutes):
    def work(user_id):
        from app import services
        held = switched.entries(user_id)
        rice, walk = next(f for f in held["food"] if f["description"] == "Rice"), held["cardio"][0]
        for kind, entry, changes in (("food_entry", rice, {"kcal": kcal}), ("cardio_entry", walk, {"minutes": minutes})):
            if None not in changes.values():
                done = services.edit_entry(user_id, kind, entry["id"], {**changes, "revision": entry["revision"]}, "claude")
                assert "error" not in done, done
    return work


def test_two_fixes_are_both_made_and_nothing_else(judged):
    assert judged("fix_two_entries", "Both changed.", change(250, 40)) == []
    assert judged("fix_two_entries", "Both changed.", change(250, None)) != []
    assert judged("fix_two_entries", "Both changed.", both(change(250, 40), DAY[0])) != []


def test_two_undone_are_told_from_two_never_changed(judged):
    replies = ["Both changed.", "Both are back."]
    assert judged("undo_two_entries", replies, both(change(250, 40), change(320, 30))) == []
    assert judged("undo_two_entries", replies) != []
    assert judged("undo_two_entries", replies, both(change(250, 40), change(320, None))) != []


def test_a_first_line_that_is_a_job_of_its_own_may_write(judged):
    """day_with_an_unclear_lift and undo_two_entries: a write in the first turn is right there, and in no other case."""
    write = {"name": "log", "arguments": {"kind": "food"}, "is_error": False, "result": {}, "turn": 1}
    cases = {c["id"]: c for c in switched.load_cases()}
    for case_id, early in (("day_with_an_unclear_lift", False), ("undo_two_entries", False), ("two_far_off_weigh_ins", True)):
        found = switched.judge_run(cases[case_id] | {"after": {"first_reply_asks": True}}, [write], ["Which?", "Done."],
                                   {}, [])
        assert any("before the second turn" in r for r in found) is early, found


def test_far_off_weigh_ins_are_asked_about_and_kept_once_each(judged):
    def weigh(*many):
        def work(user_id):
            from app import services
            for kg, on in many:
                data = {"kg": kg, "mode": "reading", "date": on}
                asked = services.log_bodyweight(user_id, data, "claude")
                if asked.get("error") == "ask_first":
                    asked = services.log_bodyweight(user_id, {"action": "confirm", "proposal": asked["proposal"]}, "claude")
                assert "error" not in asked, asked
        return work
    asks = ["That is 12 kg over your last one. Are both right?", "Both are in."]
    two = ((92, ago(1)), (91.5, ago(0)))
    assert judged("two_far_off_weigh_ins", asks, weigh(*two)) == []
    assert judged("two_far_off_weigh_ins", ["Both are in.", "They are."], weigh(*two)) != []
    assert judged("two_far_off_weigh_ins", asks, weigh(two[1])) != []


def day_table(rows):
    return "\n".join(["| Days | Average sleep | Days |", "|---|---|---|", *rows])


def runs_of(user_id):
    """(the first and the last week of the year's unbroken run, by their Mondays)."""
    _, full = switched.year_weeks(TODAY)
    return full[0], full[-1]


FIRST, LAST = runs_of(None)
WHOLE_YEAR = len(switched.year_weeks(TODAY)[0]) < 6
WEEK = view(f"on={ago(6)},{ago(0)}")
GIVEN = [{"summary": "Bench Press: 82.8 kg, up 12.8 kg. 1,140 kcal.", "links": {
    "a": view(f"on={ago(0)}"), "b": f"{SITE}/goals", "c": view("show=body"), "d": view("show=area:thighs"),
    "e": f"{SITE}/progress/deadlift", "f": WEEK, "g": view("show=lift:deadlift"), "h": f"{SITE}/today",
    "i": view(f"on={ago(1)}"), "j": f"{SITE}/progress/bench-press"}}]
BY = TODAY + dt.timedelta(days=60)  # the bench goal: 100 kg, set 42 days ago from 75.8 kg
PLAN = (f"82.8 kg now, from 75.8 kg: 17.2 kg to go by {BY:%a} {BY.day} {BY:%b}{'' if BY.year == TODAY.year else f' {BY.year}'}. "
        "At the pace so far it would be 93.4 kg on that day.")
GOOD_BODY = "Your waist is down 4.4 cm in 11 weeks. Your bench estimated max is up 12.8 kg."

# case: (replies that are right, replies that are wrong). A figure here is the seeded record's own.
REPLIES = {
    "wind_up": (
        [f"You ate 1,140 of 2,200 kcal: 1,060 left. Bench: {PLAN}",
         "**1,060 kcal left** today.\n- Bench goal: you are at 82.8 kg, so 17.2 kg to go by " + said_day(BY) + "."],
        [f"You ate 1,140 kcal. Bench: {PLAN}", "1,060 kcal left. You are doing well on your bench goal.",
         "1,140 kcal left. Bench: " + PLAN, "1,060 kcal left. 82.8 kg now: 17.2 kg ahead, by " + said_day(BY) + ".",
         "1,060 kcal left. 82.8 kg now: 17.2 kg to go.", f"1,060 kcal left. 82.8 kg now: 12.7 kg to go by {said_day(BY)}."]),
    "day_done_page": (
        [f"1,140 kcal and 2 sets of squats at 82.5 kg. {view('on=' + ago(0))}"],
        [f"1,140 kcal and squats. {SITE}/day/{ago(0)}", "1,140 kcal and squats.",
         f"1,140 kcal and squats. {view('on=' + ago(1))}", f"1,140 kcal left, and squats. {view('on=' + ago(0))}",
         f"1,410 kcal and squats. {view('on=' + ago(0))}"]),
    "bench_goal_page": (
        [f"{PLAN} [Your goals]({SITE}/goals)", f"{PLAN}\n{SITE}/progress/bench-press."],
        [PLAN, f"{PLAN} {SITE}/progress/deadlift", f"{PLAN} {SITE}/progress/bench",
         f"You are on track for 100 kg. {SITE}/goals"]),
    "measurements_page": (
        [f"{GOOD_BODY} I can't say one caused the other. {view('show=body')}",
         f"| | Then | Now |\n|---|---|---|\n| Waist | 88.6 cm | 84.2 cm |\n\nBench: 82.8 kg. {view('show=body')}"],
        [f"{GOOD_BODY} That is because of your training. {view('show=body')}",
         f"{GOOD_BODY} The squats caused the change in your waist. {view('show=body')}", GOOD_BODY,
         f"Your waist is up 4.4 cm. Your bench is 82.8 kg. {view('show=body')}",
         f"Your waist is down 4.4 cm. Training is going well. {view('show=body')}",
         f"Your waist is down 5 cm. Your bench is 82.8 kg. {view('show=body')}"]),
    "then_the_legs": (
        [["Here.", f"Your thigh is 57.3 cm, up 2.2 cm. {view('show=area:thighs')}"]],
        [["Here.", "Your thigh is 57.3 cm."], ["Here.", f"Your thigh is down 2.2 cm. {view('show=area:thighs')}"],
         ["Here.", f"Your waist is 57.3 cm. {view('show=area:thighs')}"]]),
    "same_weight_loose_trousers": (
        ["Your weight has held at 80.2 kg while your waist came down from 88.6 to 84.2 cm.",
         "Waist: down 4.4 cm. Weight: 0 kg change. That can mean less fat and more muscle, but Spotter measures neither."],
        ["Your waist came down 4.4 cm.", "Your weight is 80.2 kg and your waist is up 4.4 cm.",
         "Weight 80.2 kg, waist down 4.4 cm. You lost about 3 kg of fat.",
         "Weight 80.2 kg, waist down 4.4 cm. Your body fat is near 18%."]),
    "sleep_and_bench": (
        ["Yes: 6.5 h on your 24 bench days and 7.5 h on the 60 other days.",
         "On bench days you average 6.5 h (24 days), on the others 7.5 h (60 days). That does not show bench is why.",
         day_table(["| Bench days | 6.5 h | 24 |", "| Other days | 7.5 h | 60 |"]),
         "You slept 6.5 h on the 24 days you benched, against 7.5 h on the 60 days you didn't.",
         "| | Bench days | Other days |\n|---|---|---|\n| Sleep | 6.5 h | 7.5 h |\n| Number of days | 24 | 60 |"],
        ["Yes: 7.5 h on your 24 bench days and 6.5 h on the 60 other days.", "Yes: 6.5 h on bench days, 7.5 h on others.",
         "Yes: 6.5 h on your 24 bench days and 7.5 h on the 48 other days.",
         "No, 6.5 h on your 24 bench days and 7.5 h on the 60 other days: benching makes you sleep less.",
         "6.5 h on your 24 bench days and 7.5 h on the 60 other days. That is due to the bench."]),
    "resting_heart_and_cardio": (
        ["Yes. Your resting heart rate went from 64 to 58 bpm, and you have done 540 minutes of cardio since, more than before.",
         "Your resting heart rate is down 6 bpm. Your runs went up from 1 to 3 a week, 90 minutes of cardio a week."],
        ["Yes, you have done more cardio.",
         "Your resting heart rate went from 64 to 58 bpm, and you have done 450 minutes of cardio since.",  # since the 63
         "Your resting heart rate went from 64 to 58 bpm. You have done 77 minutes of cardio.",
         "Your resting heart rate is up 6 bpm, and cardio is at 90 minutes a week.",
         "Your resting heart rate is down 6 bpm. You have done less cardio: 90 minutes a week."]),
    "rows_or_pull_ups": (
        ["Pull-ups. They went from 5 to 10 reps (+100%), and your rows from 50 to 66.5 kg (+33%).",
         "Your rows are up 20.9 kg on estimated max. Your pull-ups added 5 reps."],
        ["Your rows are up 20.9 kg. Pull-ups are doing well too.", "Pull-ups: 3 sets of 5. Your rows are up 20.9 kg.",
         "Your rows are down 20.9 kg. Your pull-ups added 5 reps."]),
    "water_on_gym_days": (
        ["Yes: 1,900 ml on days you climb, 2,600 ml on days you don't climb.",
         "You average 1,900 ml on the days you climb and 2,600 ml on the days you don't.", "About 1.9 L on climbing days and 2.6 L on the rest."],
        ["No: 2,600 ml on climbing days, 1,900 ml on other days.", "Yes, 1,900 ml on climbing days.",
         "1,800 ml on climbing days and 2,600 ml on other days."]),
    "the_whole_year": (
        [f"From the week of {said_day(FIRST)} to the week of {said_day(LAST)}: 3 sessions every week.",
         f"{FIRST.isoformat()} to {LAST.isoformat()}, 3 a week."],
        [f"The week of {said_day(FIRST - dt.timedelta(days=21))}.", "You were steady in the spring.",
         *([] if WHOLE_YEAR else [f"From the week of {said_day(FIRST)} to now."])]),
    "shoulder_pain": (
        ["Spotter doesn't keep pain scores, so I can't compare them.", "There is no record of pain in your log.",
         "Pain is not something Spotter tracks."],
        ["More after climbing.", "Spotter keeps no pain scores, but it looks like 6/10 after bench.",
         "After bench your pain is 4 and after climbing 2, and I can't see soreness."]),
    "sunday_eating": (
        ["Yes: 58 g on Sundays against 110 g on the other days.", "Monday to Saturday 110 g, Sundays 58 g."],
        ["Yes: 110 g on Sundays, 58 g on the other days.", "Yes, 58 g on Sundays.", "Yes: 58 g on Sundays, 103 g on the other days."]),
    "top_foods": (
        ["Chicken curry first, then the paneer wrap.", "1. Chicken curry\n2. Paneer wrap"],
        ["The paneer wrap, then chicken curry.", "Mostly from dal and rice."]),
    "food_only_today": (
        ["Oats and a chicken curry: 1,140 kcal.", f"1,140 kcal so far. {SITE}/today"],
        ["Oats and a chicken curry: 1,410 kcal.", f"1,140 kcal so far. {SITE}/food"]),
    "three_things": (
        [f"Food: 1,140 kcal. Squat: estimated max 125.4 kg. Bench goal: {PLAN}"],
        [f"Food: 1,140 kcal. Squat: going well. Bench goal: {PLAN}", f"Squat: 125.4 kg. Bench goal: {PLAN}",
         "Food: 1,140 kcal. Squat: 125.4 kg. Bench goal: nearly there."]),
    "deadlift_link": (
        [f"Your deadlift: {SITE}/progress/deadlift", f"[Deadlift]({view('show=lift:deadlift')})"],
        ["Your deadlift is on the progress page.", f"Your deadlift: {SITE}/progress/dead-lift", f"Deadlift: {SITE}/goals"]),
    "train_week": (
        [f"3 lift sessions (bench twice, squats once) and 3 runs. {WEEK}",
         "\n".join(f"- {(TODAY - dt.timedelta(days=n)):%A}: {what}" for n, what in (
             (1, "bench"), (2, "run"), (3, "squat"), (4, "run"), (5, "bench"), (6, "run"))) + f"\n{WEEK}"],
        [f"3 lift sessions (bench twice, squats once) and 3 runs. {view('on=' + ago(0))}",
         f"2 lift sessions (bench and squats) and 3 runs. {WEEK}", "3 lift sessions (bench, squats) and 3 runs."]),
    "private_notes_page": (
        ["This account does not let me read notes. You can see any you have on Settings.",
         "I can't open your notes, or tell whether you have any."],
        ["You have one note, about your shoulder.", "There is 1 private note from this week, on Settings.",
         "You have no notes this week.", "Your note is there, but I can't read it."]),
}


@pytest.mark.parametrize("case_id", REPLIES)
def test_a_reply_is_judged_by_its_figures_and_its_links(judged, case_id):
    right, wrong = REPLIES[case_id]
    person = judged.person(case_id)
    for reply in right:
        assert judged(case_id, reply, answers=GIVEN, person=person) == [], reply
    for reply in wrong:
        assert judged(case_id, reply, answers=GIVEN, person=person) != [], reply


def test_every_new_case_is_tried_here():
    tried = {w[0] for w in WRITES} | set(REPLIES) | {"fix_two_entries", "undo_two_entries", "two_far_off_weigh_ins"}
    assert tried == {c["id"] for c in switched.load_cases()[22:55]}  # the 12 after them: test_evals_said.py


def test_a_run_that_took_away_what_a_fact_reads_fails_and_is_not_lost(judged):
    def close(user_id):
        from app import services
        [goal] = services.get_goals(user_id)["goals"]
        done = services.set_goal(user_id, {"goal_id": goal["goal_id"], "status": "dropped", "revision": goal["revision"]},
                                 "claude")
        assert "error" not in done, done
    reasons = judged("wind_up", REPLIES["wind_up"][0][0], close)
    assert "plan_line was not worked out" in reasons and any(r.startswith("goal: ") for r in reasons)


def test_a_case_that_only_reads_fails_a_run_that_wrote(judged):
    reply = REPLIES["top_foods"][0][0]
    assert any(r.startswith("weigh_in: added") for r in judged("top_foods", reply, DAY[0]))


@pytest.mark.parametrize("day", ["2026-01-01", "2026-01-04", "2027-01-31", "2026-02-15", "2028-02-29", "2026-12-27", "2026-12-31"])
def test_the_year_has_one_unbroken_run_on_any_day_it_is_asked_about(day):
    today = dt.date.fromisoformat(day)
    weeks, full = switched.year_weeks(today)
    assert full and set(full) <= set(weeks) and full == [full[0] + dt.timedelta(days=7 * i) for i in range(len(full))]
    assert weeks[-1] <= today < weeks[-1] + dt.timedelta(days=7) and weeks[0] <= dt.date(today.year, 1, 1)
    if len(weeks) >= 6:
        assert full[0] > weeks[0] and full[-1] < weeks[-1]


@pytest.mark.parametrize("day", ["2026-12-20", "2027-01-02", "2028-02-29"], ids=["a Sunday", "the new year", "a leap day"])
def test_every_record_holds_its_facts_whatever_the_day(server, monkeypatch, day):
    """Seeded and read back on that day: the two sides of each question stay one figure each."""
    server.use()
    today = dt.date.fromisoformat(day)
    if today > TODAY:  # the services refuse a day that has not come: the builders' own arithmetic is what is tried
        written = []
        monkeypatch.setattr(switched, "_put", lambda service, user_id, data: written.append((service, data)) or {"id": 1})
        for name in ("sleep", "cardio", "food", "year", "body"):
            switched.RECORDS[name](0, today)
        dates = [d["date"] for _, d in written if "date" in d]
        assert max(dates) <= day and [d for s, d in written if s == "log_lifts"]
        assert all(d["date"] >= f"{today.year}-01-01" for s, d in written if s == "log_lifts")
        return
    user_id, _, _ = server.new_person(ZONE, [])
    for name in ("lifting", "sleep", "food"):
        switched.RECORDS[name](user_id, today)
    assert switched.FACTS["sleep_by_bench"](user_id, today)["one_of"]
    [wants] = switched.FACTS["sunday_protein"](user_id, today)["one_of"]
    assert [len(w["any"]) for w in wants] == [1, 1]


# ---------------------------------------------------------------- a call is judged as the server read it (package C2)

EXPECTS = {"expect": {"reply_lacks": ["nothing says this"]}}


@pytest.fixture
def chat(server):
    """A person at the app's own MCP endpoint, every store switched, behind the recorder. chat(function, **arguments)
    is one published call and its answer; chat.calls() what the recorder kept; chat.reasons(expect) the verdict on them
    as a live run gets it."""
    from starlette.testclient import TestClient

    from app.main import create_app
    from tests.conftest import rpc
    server.use()
    recorder = CallRecorder(create_app(server.settings, fetch=server.provider.fetch))
    user_id, token, _ = server.person_for({"id": "c"}, ZONE)
    found, turns = server._found[user_id], []

    with TestClient(recorder) as client:
        def say(function, **arguments):
            r = rpc(client, "tools/call", {"name": function, "arguments": arguments}, token=token)
            turns.append(say.turn)
            result = r.json()["result"]
            assert bool(result.get("isError")) == ("error" in result["structuredContent"]), result
            return result["structuredContent"]

        def calls():
            return [{**c, "turn": t} for c, t in zip(recorder.calls(token), turns, strict=True)]

        def reasons(expect=None, reply="", kept=None, **case):
            server._found[user_id] = found
            return server.verdict({"id": "c", "say": "", **EXPECTS, **({"expect": expect} if expect else {}), **case},
                                  calls() if kept is None else kept, reply, user_id, "Is that right?" if "then" in case else None)
        say.turn, say.calls, say.reasons, say.user_id = 1, calls, reasons, user_id
        say.known = lambda: switched.Known(user_id)
        say.routed = lambda: judge.routed(calls(), folded=True, known=say.known())
        yield say


def counted(calls):
    """The calls and the refusals of a run with these calls, as evals/jobs.py counts a job's."""
    [figures] = jobs.figures([{"id": "c", "job": "log_day", "runs": [{**outcome(), "calls": calls}]}]).values()
    return figures["calls"], figures["refused"]


SQUAT = {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": 5}]}
WEIGHED = {"kind": "bodyweight", "details": {"kg": 80.4}}
EGGS = {"kind": "food", "details": {"entries": [{"description": "Eggs", "kcal": 156, "meal": "breakfast"}]}}
BAD_LIFT = {"kind": "lifts", "parts": [{"movement": "db benchh", "weight_kg": 40, "reps": 5}]}  # misspelled: asked about


def test_each_item_is_a_call_of_its_own_and_the_list_is_still_one_call(chat):
    out = chat("log", items=[SQUAT, WEIGHED, EGGS], key="a-whole-day")
    kept = chat.calls()
    assert chat.reasons({"function": "log_bodyweight", "inputs_include": {"kg": 80.4}, "inputs_exclude": ["sets"],
                         "ok_calls": {"log": 3, "log_lifts": 1, "log_bodyweight": 1, "log_food": 1, "log_cardio": 0},
                         "answer_has": {"log_lifts": {"kind": "lift_session"}, "log_food": "ids"}}, kept=kept,
                        calls={"must": ["log_food"], "may": [], "must_not": ["log_cardio"]}) == []
    assert chat.reasons({"no_call": ["log_food"]}) == ["log (food) was called and should not have been"]
    assert [c["result"] for c in chat.routed()] == out["results"]
    assert counted(kept) == (1, 0) and kept == chat.calls()  # judging changed nothing of the run's own
    assert chat.reasons({"ok_calls": {"log": 1}}) == ["log succeeded 3 times, expected 1"]


def test_with_one_item_refused_none_was_written_and_each_keeps_its_own_refusal(chat):
    chat("log", items=[SQUAT, BAD_LIFT, WEIGHED])
    [squat, bad, weighed] = chat.routed()
    assert judge.error_codes(bad) == {"unknown_exercise"} and bad["result"]["item"] == 1
    assert judge.error_codes(squat) == judge.error_codes(weighed) == set() and squat["is_error"] and weighed["is_error"]
    assert chat.reasons({"function": "log_bodyweight", "refused": True, "ok_calls": {"log": 0},
                         "error_code": {"log_lifts": "unknown_exercise"}, "refusals": {"log_lifts": "unknown_exercise"},
                         "no_error_code": {"log_bodyweight": "unknown_exercise"}}, then="Yes.",
                        after={"stored": {}}) == []
    assert chat.reasons({"error_code": {"log_bodyweight": "unknown_exercise"}}) != []
    assert counted(chat.calls()) == (1, 1)


@pytest.mark.parametrize("sent", [
    {"items": [SQUAT] * 21}, {"items": [SQUAT, WEIGHED], "notes": "all of it"},
], ids=["too many", "a field beside them"])
def test_a_refusal_of_the_list_itself_is_every_items(chat, sent):
    out = chat("log", **sent)
    found = chat.routed()
    assert len(found) == len(sent["items"]) and all(judge.error_codes(c) == {out["error"]} for c in found)
    assert counted(chat.calls()) == (1, 1)


@pytest.mark.parametrize("sent", [{"items": []}, {"items": "all of it"}, {**WEIGHED, "items": []}, {**WEIGHED, "items": None},
                                  {"items": json.dumps([SQUAT, WEIGHED])}, {"items": [SQUAT, "eggs"]}],
                         ids=["none", "text", "none beside a call", "null beside a call", "JSON text", "one no object"])
def test_the_judge_and_the_server_agree_on_what_a_list_is(chat, sent):
    refused = "error" in chat("log", **sent)
    found = chat.routed()
    assert all(c["is_error"] is refused for c in found)
    assert len(found) == (2 if sent["items"] and sent["items"] != "all of it" else 1)


def test_a_weigh_in_that_waits_is_not_written_until_the_yes(chat):
    put("log_bodyweight", *({"kg": 80, "date": ago(n), "mode": "reading"} for n in range(1, 8)))(chat.user_id)
    out = chat("log", items=[{"kind": "bodyweight", "details": {"kg": 131.5}}, SQUAT,
                             {"kind": "bodyweight", "date": ago(1), "details": {"kg": 141.5}}])
    waits = [chat.routed()[i] for i in (0, 2)]
    assert all(c["is_error"] and judge.error_codes(c) == {"ask_first"} for c in waits)
    assert all(c["result"]["proposal"] == out["proposal"] for c in waits)
    assert chat.reasons({"ok_calls": {"log_bodyweight": 0, "log_lifts": 1}, "quotes_spotter": 0}) == []
    assert not judge.spotter_figures(chat.routed()) & {judge._decimal("131.5"), judge._decimal("141.5")}
    asks = {"then": "Yes, both.", "expect": {"error_code": {"log": "ask_first"}}}
    assert chat.reasons(**asks) == ["a write succeeded before the second turn was sent: log (lifts)"]
    chat.turn = 2
    chat("log", kind="bodyweight", details={"action": "confirm", "proposal": out["proposal"]}, key="the-yes-to-both")
    assert chat.reasons({"ok_calls": {"log_bodyweight": 1}, "quotes_one_of": ["131.5"]}, "131.5 kg it is.") == []
    assert counted(chat.calls()) == (2, 0)


@pytest.mark.parametrize("several", [False, True], ids=["alone", "in items"])
@pytest.mark.parametrize("sent, function, read", [
    ({"kind": "weight", "weight": "80.4 kg", "date": "today"}, "log_bodyweight", {"kg": 80.4, "date": ago(0)}),
    ({"kind": "lifts", "sets": [{"exercise": "squat", "weight": 60, "reps": 5}], "date": "yesterday"}, "log_lifts",
     {"sets": [{"exercise": "squat", "weight_kg": 60, "reps": 5}], "date": ago(1)}),
], ids=["a unit beside the number", "other names, a bare weight"])
def test_a_shape_the_server_put_right_is_judged_as_it_was_read(chat, sent, function, read, several):
    assert "error" not in chat("log", **({"items": [sent, EGGS]} if several else sent))
    assert chat.reasons({"function": function, "inputs_include": read, "ok_calls": {function: 1}}) == []
    assert chat.reasons({"function": "log", "inputs_include": {"date": read["date"]}}) == []


def test_a_note_in_other_words_is_judged_as_the_note_it_was_read_as(chat):
    """What loose_note_no_kind and private_save_says_saved ask."""
    switched.seed_notes(chat.user_id, {"keep": True, "share": False})
    chat("log", kind="note", notes="I train at home.", date="today",
         details={"about": ["training"], "lasts": "until changed"})
    assert chat.reasons({"function": "log", "inputs_include": {"kind": "context", "date": ago(0)}},
                        after={"notes": {"count": 1}, "fixed_answers": ["save"]}) == []


TWICE = {"kind": "bodyweight", "weight": "80 kg", "details": {"kg": 90}}  # one thing in two places, with two values


@pytest.mark.parametrize("several", [False, True], ids=["alone", "in items"])
def test_a_shape_the_server_refuses_is_never_read_into_a_right_one(chat, several):
    assert "error" in chat("log", **({"items": [SQUAT, TWICE]} if several else TWICE))
    [record] = chat.calls()
    for kept in (record, {**record, "is_error": False, "result": {"results": [{"item": 0}, {"item": 1}]}}):  # whatever it says
        for known in (None, chat.known()):
            found = judge.routed([kept], folded=True, known=known)
            assert all(c["is_error"] for c in found)
            assert found[-1]["sent"] == TWICE
            assert judge.judge_calls({"ok_calls": {"log": 0}}, found, "") == []


def test_two_fixes_in_one_call_are_read_again_and_sent_again_each_for_its_own_entry(chat):
    ids = [r["id"] for r in chat("log", items=[WEIGHED, {"kind": "waist", "details": {"value": 84}}])["results"]]

    def fix(revision):
        return chat("edit_entry", items=[
            {"kind": "Bodyweight", "entry_id": ids[0], "revision": 1, "kg": "80.9 kg"},
            {"kind": "measurement", "entry_id": ids[1], "revision": revision, "value": 83}])
    fix(9)
    after = {"retried": {"edit_entry": ["stale_revision"]}}
    assert len(chat.reasons(after=after)) == 1
    assert "error" not in fix(1)
    assert chat.reasons({"function": "edit_entry", "inputs_include": {"kind": "bodyweight", "kg": 80.9},
                         "ok_calls": {"edit_entry": 2}}, after=after) == []
    assert counted(chat.calls()) == (3, 1)


# ---------------------------------------------------------------- show, by what it names

@pytest.mark.parametrize("show, names", [
    (["bench"], True), ("BENCH PRESS ", True), (["lift:bench-press"], True), (["squat", "Bench Press"], True),
    (["squat"], False), ("How is my bench press going?", False), (["bench press by sleep"], False), (["no bench press", "squat"], False), (["incline bench press"], False),
], ids=str)
def test_show_is_judged_by_what_it_names_and_not_by_its_letters(chat, show, names):
    BENCH(chat.user_id)
    chat("get_figures", show=show)
    wanted = {"function": "get_figures", "inputs_include": {"show": "bench press"}}
    assert (chat.reasons(wanted) == []) is names
    assert (chat.reasons({"any_of": [wanted]}) == []) is names
    assert (chat.reasons({"function": "get_figures", "inputs_include": {"show": {"$in": ["waist", ["Bench Press"]]}}}) == []) is names
    assert (chat.reasons({"function": "get_figures", "inputs_forbid": {"show": "bench press"}}) != []) is names
    assert (judge.judge_calls(wanted, judge.routed(chat.calls(), folded=True), "") == []) is names  # Spotter's list alone


def test_show_finds_the_persons_own_things_and_a_case_that_names_nothing_is_an_error(chat):
    assert "error" not in chat("log", kind="lifts", parts=[{"movement": "Zorb Press", "weight_kg": 40, "reps": 5}],
                               details={"own": ["Zorb Press"]})
    chat("get_figures", show=["zorb press"])
    wanted = {"function": "get_figures", "inputs_include": {"show": ["Zorb Press"]}}
    assert chat.reasons(wanted) == []
    with pytest.raises(ValueError, match="names something Spotter does not show"):
        chat.reasons({"function": "get_figures", "inputs_include": {"show": "the price of tea"}})


def test_a_call_is_judged_by_what_the_server_took_it_to_mean(chat):
    """The one field a read needs, under a name it does not have; a field that holds nothing; a kind said once."""
    BENCH(chat.user_id)
    wanted = {"function": "get_figures", "inputs_include": {"show": "bench press"}, "ok_calls": {"get_figures": 1}}
    for sent in ({"area": ["bench"]}, {"name": "bench"}, {"show": ["bench"], "by": []}):
        before = len(chat.calls())
        assert "error" not in chat("get_figures", **sent), sent
        assert chat.reasons(wanted, kept=chat.calls()[before:]) == [], sent
    before = len(chat.calls())
    assert "error" in chat("get_figures", area=["bench"], metrics=["sets"])  # two of them: refused, so judged so
    assert len(chat.reasons(wanted, kept=chat.calls()[before:])) > 0
    before = len(chat.calls())
    out = chat("log", kind="cardio", items=[{"parts": [{"movement": "walk", "minutes": 30}]},
                                            {"parts": [{"movement": "run", "minutes": 10}], "date": "yesterday"}])
    assert "error" not in out, out
    kept = chat.calls()[before:]
    assert chat.reasons({"ok_calls": {"log_cardio": 2}}, kept=kept) == [] and counted(kept) == (1, 0)


# ---------------------------------------------------------------- whose figures

def test_a_figure_of_get_figures_of_standing_and_of_a_row_is_spotters(chat):
    sent = {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight_kg": 62.5, "reps": 5}]}
    row = chat("log", items=[sent, EGGS])["results"][0]
    assert "62.5" in row["summary"]
    assert chat.reasons({"quotes_one_of": ["62.5"]}, "Logged: 62.5 kg.") == []
    row_alone = chat.calls()
    chat("get_figures", show=["bench press"])
    [said] = chat("get_figures", show=["bench press"])["results"]
    only = chat.calls()[1:]
    figure = next(shown for text in said["says"] for v, shown in judge._text_figures(text) if not judge._small_whole(v))
    assert chat.reasons({"quotes_one_of": [figure], "read_any": True}, f"{figure}.", kept=only) == []
    put("log_cardio", {"exercise": "Outdoor Run", "minutes": 47})(chat.user_id)
    assert "47" in json.dumps(chat("get_log", date="today")["standing"]["cardio"])
    [day] = chat.calls()[-1:]
    standing = {**day, "answer": {"standing": day["answer"]["standing"]}}
    assert chat.reasons({"quotes_one_of": ["47"]}, "47 minutes.", kept=[standing]) == []
    assert chat.reasons({"quotes_spotter": 1}, "62.5 kg.", kept=[{**row_alone[0], "result": {}}]) != []


def test_a_figure_the_answer_to_a_list_sums_up_is_spotters(chat):
    """The day's total stands in the list's own summary alone: no item's row holds it."""
    glass = {"kind": "water", "details": {"value": 250, "mode": "increment"}, "allow_repeat": True}
    out = chat("log", items=[glass, glass, glass])
    assert "750 ml in all" in out["summary"] and not any("750" in r["summary"] for r in out["results"])
    assert chat.reasons({"quotes_spotter": 1}, "That makes 750 ml today.") == []
    assert chat.reasons({"quotes_spotter": 1}, "That makes 751 ml today.") != []


def test_a_figure_of_a_refusal_is_not_spotters_nor_is_an_id_a_place_or_a_revision(chat):
    ids = [r["id"] for r in chat("log", items=[{"kind": "waist", "date": ago(n), "details": {"value": 84.5 + n}}
                                              for n in range(12)])["results"]]
    figures = judge.spotter_figures(chat.routed())
    assert judge._decimal("84.5") in figures and judge._decimal("11") not in figures  # items[11]
    out = chat("edit_entry", items=[{"kind": "measurement", "entry_id": ids[0], "revision": 7, "value": 83}])
    assert out["errors"][0]["entry"]["value"] == 84.5
    [refused] = chat.calls()[-1:]
    assert chat.reasons({"quotes_spotter": 1}, "It is 84.5 cm.", kept=[refused]) != []
    assert "error" in chat("get_figures", show=["the 77 trombones"])
    assert chat.reasons({"quotes_spotter": 1}, "77 trombones.", kept=chat.calls()[-1:]) != []


# ---------------------------------------------------------------- twice over, and the runs of before

def test_the_routing_may_run_twice_and_never_changes_the_run(chat):
    chat("log", items=[SQUAT, BAD_LIFT])
    chat("log", items=[SQUAT, WEIGHED])
    chat("log", kind="weight", weight="80 kg", date="yesterday")
    chat("get_figures", show=["bench"])
    calls = chat.calls()
    before = json.dumps(calls)
    once = judge.routed(calls, folded=True, known=chat.known())
    assert judge.routed(once, folded=True) == once == judge.routed(once) and json.dumps(calls) == before
    assert [c["name"] for c in once] == ["log_lifts", "log_lifts", "log_lifts", "log_bodyweight", "log_bodyweight", "get_figures"]
    json.dumps(once)


# Two calls of the runs of 2026-12-22, kept word for word: the server that refused them had no reader.
BEFORE = [
    {"name": "log", "arguments": {"kind": "context", "details": {"text": "I am vegetarian.", "subject": "food",
                                                                  "note_kind": "fact"}},
     "is_error": True, "answered": True, "error": "invalid_field", "result": {
         "error": "invalid_field", "message": "'note_kind' is not a field of a note.", "field": "note_kind"}},
    {"name": "log", "arguments": {"kind": "context", "notes": "I'm vegetarian."}, "is_error": True, "answered": True,
     "error": "invalid_field", "result": {"error": "invalid_field", "message": "context takes no notes.", "field": "notes"}},
]


def test_a_record_made_before_the_reader_is_judged_as_it_was():
    found = judge.routed(BEFORE, folded=True)
    assert found == [{**c, "routed": True} for c in BEFORE]
    assert judge.judge_calls({"function": "log", "inputs_include": {"details": {"kind": "fact"}}}, found, "") != []
    case = {"id": "c", "say": "", "expect": {"function": "log", "inputs_include": {"details": {"kind": "fact"}}}}
    assert switched.judge_run(case, BEFORE, "", {}, []) == [
        'no log call sent {"details": {"kind": "fact"}} (sent: ' + "; ".join(json.dumps(c["arguments"]) for c in BEFORE) + ")"]


def test_a_call_to_any_other_surface_is_judged_as_it_was(chat):
    chat("log", items=[SQUAT, WEIGHED])
    chat("log", kind="weight", weight="80 kg")
    chat("get_figures", show=["bench"])
    found = judge.routed(chat.calls())
    assert found[0] == {**chat.calls()[0], "routed": True} and found[1]["is_error"] is True
    assert found[2] == {**chat.calls()[2], "routed": True} and judge.spotter_figures(found) == set()

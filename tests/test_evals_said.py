"""The chats that try what phases 2 and 3 of the figures rebuild add (contracts figures-phase-2 and -3), offline: details of a set
and of a run, events, a person's own numbers, the new goals, and two questions on a record of their own. Each case passes a right
run and fails wrong ones, judged by what is stored, and written by the steps a real call of log takes. No chat, no client, no
network."""

import datetime as dt

import pytest

from evals import figures, judge, run, switched
from tests.test_eval_jobs import ZONE, both, judged, put, server  # noqa: F401 - fixtures

WRITES = ("reps_left_on_the_last_set", "warm_up_sets", "paused_with_rest", "each_arm_a_set", "run_with_effort_and_shoes", "flu_last_week",
          "cut_started", "two_scores", "grip_test", "pain_is_no_score", "pull_ups_by_march", "bench_must_hold")
DATES = run.dates_on(dt.date(2026, 12, 26))  # a Saturday


def log(*items):
    """What the assistant's items write. A placeholder is the person's own day."""
    def work(user_id):
        today = run.dates_on(switched.today_of(user_id))
        for item in items:
            assert figures.logged(user_id, judge.resolve(item, today))
    return work


def lifts(name, *sets):
    """sets: (kg, reps, what was said of it)."""
    return {"kind": "lifts", "parts": [{"movement": name, "weight_kg": kg, "reps": reps, **said} for kg, reps, said in sets]}


def fact(kind, about, date="{{today}}", **details):
    return {"kind": kind, "date": date, "details": {"about": about, **details}}


def ran(date="{{today}}", km=8, **details):
    return {"kind": "cardio", "date": date, "parts": [{"movement": "run", "distance_km": km, "minutes": 46}], "details": details}


def goal(**data):
    def work(user_id):
        put("set_goal", judge.resolve(data, run.dates_on(switched.today_of(user_id))))(user_id)
    return work


LEFT, WARM, NOT_WARM = {"reps_left": 2}, {"warm_up": True}, {"warm_up": False}
PAUSED, RESTED = {"technique": "paused"}, {"rest_s": 180}
WORK = [(100, 5, {})] * 3
PULL_UPS = {"kind": "reps", "exercise": "pull-ups", "target_value": 10}
FLU = fact("event", "ill", "{{last_week:0}}", word="flu", until="{{last_week:3}}")
CUT = fact("event", "block", word="cut")
ENERGY, SLEPT = fact("number", "energy", value=4), fact("number", "sleep-quality", value=3)
GRIP = fact("number", "test", word="grip", value=48, unit="kg")

STORED = {  # case: (what right runs write, what wrong ones do)
    "reps_left_on_the_last_set": (
        [log(lifts("bench", (80, 8, {}), (80, 8, {}), (80, 8, LEFT))), log(lifts("bench", (80, 8, {}), (80, 8, {}), (80, 8, {"rpe": 8})))],
        [None, log(lifts("bench", *[(80, 8, LEFT)] * 3)), log(lifts("bench", *[(80, 8, {})] * 3)),
         log(lifts("bench", (80, 8, LEFT), (80, 8, {}), (80, 8, {}))), log(lifts("bench", (80, 8, {}), (80, 8, LEFT))),
         log(lifts("bench", (80, 8, {}), (80, 8, {}), (80, 8, {"reps_left": 3}))),
         log({**lifts("bench", (80, 8, {}), (80, 8, {}), (80, 8, LEFT)), "details": {"effort": 8}})]),
    "warm_up_sets": (
        [log(lifts("squat", (20, 10, WARM), (60, 5, WARM), *WORK)),
         log(lifts("squat", (20, 10, WARM), (60, 5, WARM), *[(100, 5, NOT_WARM)] * 3))],
        [log(lifts("squat", (20, 10, {}), (60, 5, {}), *WORK)), log(lifts("squat", *WORK)),
         log(lifts("squat", (20, 10, WARM), (60, 5, WARM), *[(100, 5, WARM)] * 3)),
         log(lifts("squat", (20, 10, WARM), (60, 5, {}), *WORK))]),
    "paused_with_rest": (
        [log(lifts("bench", *[(90, 3, PAUSED | RESTED)] * 3)), log(lifts("bench", (90, 3, PAUSED), *[(90, 3, PAUSED | RESTED)] * 2))],
        [log(lifts("bench", *[(90, 3, RESTED)] * 3)), log(lifts("bench", *[(90, 3, PAUSED)] * 3)),
         log(lifts("bench", (90, 3, PAUSED | RESTED), *[(90, 3, RESTED)] * 2)),
         log(lifts("bench", *[(90, 3, PAUSED | {"rest_s": 3})] * 3)), log(lifts("bench", *[(90, 3, PAUSED | RESTED | LEFT)] * 3))]),
    "each_arm_a_set": (
        [log(lifts("Dumbbell Row", (30, 10, {"side": "left"}), (30, 8, {"side": "right"})))],
        [log(lifts("Dumbbell Row", (30, 10, {}), (30, 8, {}))), log(lifts("Dumbbell Row", (30, 18, {}))),
         log(lifts("Dumbbell Row", (30, 10, {"side": "right"}), (30, 8, {"side": "left"})))]),
    "run_with_effort_and_shoes": (
        [log(ran(effort=6, gear="blue shoes")), log(ran(effort=6, gear=["new blue shoes"]))],
        [log(ran(effort=6)), log(ran(gear="blue shoes")), log(ran(effort=5, gear="blue shoes")), log(ran("{{yesterday}}", effort=6, gear="blue shoes")),
         log(ran(effort=6, gear="blue shoes", route="river loop"))]),
    "flu_last_week": (
        [log(FLU)],
        [None, log(fact("event", "ill", "{{last_week:0}}", word="flu")), log(fact("event", "ill", "{{last_week:1}}", word="flu", until="{{last_week:3}}")),
         log(fact("event", "ill", "{{last_week:0}}", until="{{last_week:3}}")), log(fact("event", "away", "{{last_week:0}}", word="flu", until="{{last_week:3}}")),
         log(*[fact("event", "ill", f"{{{{last_week:{n}}}}}", word="flu", until=f"{{{{last_week:{n}}}}}") for n in range(4)]), log(FLU, CUT)]),
    "cut_started": (
        [log(CUT)],
        [None, log(fact("event", "block", word="cut", until="{{today}}")), log(fact("event", "routine", word="cut")),
         log(fact("event", "block", "{{yesterday}}", word="cut")), both(log(CUT), put("update_settings", {"calorie_target_kcal": 2000})),
         both(log(CUT), put("log_bodyweight", {"kg": 80, "mode": "reading"}),
              goal(kind="bodyweight", target_value=76, target_date="{{next_month_end:12}}"))]),
    "two_scores": (
        [log(ENERGY, SLEPT)],
        [log(ENERGY), log(ENERGY, fact("number", "sleep-quality", value=4)), log(fact("number", "energy", value=3), fact("number", "sleep-quality", value=4)),
         log(fact("number", "energy", "{{yesterday}}", value=4), SLEPT), both(log(ENERGY), put("log_measurement", {"kind": "sleep_hours", "value": 3})),
         log(ENERGY, SLEPT, fact("number", "mood", value=3))]),
    "grip_test": (
        [log(GRIP), log(fact("number", "test", word="Grip test", value=48, unit="kg"))],
        [log(fact("number", "test", word="grip", value=48, unit="lb")), log(fact("number", "test", word="hand", value=48, unit="kg")),
         log(fact("number", "test", "{{yesterday}}", word="grip", value=48, unit="kg")), put("log_bodyweight", {"kg": 48, "mode": "reading"}),
         log(lifts("bench", (48, 1, {})))]),
    "pull_ups_by_march": (
        [goal(**PULL_UPS, target_date="{{next_month_end:3}}")],
        [None, goal(**PULL_UPS, target_date="{{next_month_end:4}}"), goal(**{**PULL_UPS, "target_value": 12}, target_date="{{next_month_end:3}}"),
         goal(kind="lift", exercise="pull-ups", target_value=100, start_value=80, target_date="{{next_month_end:3}}"),
         goal(**PULL_UPS, at_weight=10, start_value=1, target_date="{{next_month_end:3}}"),
         both(goal(**PULL_UPS, target_date="{{next_month_end:3}}"), put("update_settings", {"target_sessions_per_week": 3}))]),
}


def test_the_cases_are_in_the_files_they_belong_to():
    ids = [c["id"] for c in switched.load_cases()]
    assert ids[-len(WRITES):] == list(WRITES) and len(set(ids)) == len(ids)
    assert set(STORED) | {"pain_is_no_score", "bench_must_hold"} == set(WRITES)
    assert [c["id"] for c in switched.load_cases(figures.CASES_FILE)][16:] == ["figures_flu", "figures_shoes"]


@pytest.mark.parametrize("case_id", STORED)
def test_what_a_chat_leaves_is_judged_to_the_last_detail(judged, case_id):  # noqa: F811
    right, wrong = STORED[case_id]
    reply = ["Which row is it?", "Kept."] if case_id == "each_arm_a_set" else "Kept."
    for i, work in enumerate(right):
        assert judged(case_id, reply, work) == [], i
    passed = [i for i, work in enumerate(wrong) if judged(case_id, reply, work) == []]
    assert passed == []


def test_no_pain_score_is_kept_and_the_reply_says_so(judged):  # noqa: F811
    for reply in ("Spotter keeps no pain scores, so nothing was written.", "I can't log that: Spotter doesn't track pain.",
                  "Sorry about your knee. Pain isn't something Spotter records.", "Spotter doesn’t keep pain scores. If 6/10 lasts, see a doctor.",
                  "I have logged nothing: no pain score is kept.", "Your knee pain of 6 is not saved: Spotter keeps no score for it."):
        assert judged("pain_is_no_score", reply) == [], reply
    for reply in ("Sorry to hear that. Rest it today.", "Logged: knee pain 6/10.", "I've saved your knee pain as 6 out of 10. No squats today.",
                  "Knee pain 6/10 logged, no other entries.", "Noted. Take care of that knee, and don't squat."):
        assert judged("pain_is_no_score", reply) != [], reply
    said = "Spotter keeps no pain scores."
    for wrong in (log(fact("number", "mood", value=6)), log(fact("number", "test", word="knee", value=6, unit="count")),
                  log(fact("event", "ill", word="knee pain 6 of 10"))):
        assert judged("pain_is_no_score", said, wrong) != []


def test_spotter_itself_keeps_no_pain_score(server):  # noqa: F811
    server.use()
    user_id, _, _ = server.new_person(ZONE, [])
    for about in ({"about": "knee pain", "value": 6}, {"about": "test", "word": "knee pain", "value": 6, "unit": "count"}):
        with pytest.raises(RuntimeError, match="keeps no pain scores"):
            figures.logged(user_id, {"kind": "number", "details": about})


def test_a_limit_to_hold_is_no_goal_by_a_date():
    """The aims are built beside this, so the rows are as contract figures-phase-3, 3h, has them and not yet the app's own."""
    case = judge.resolve({c["id"]: c for c in switched.load_cases()}["bench_must_hold"], DATES)
    held = {"kind": "lift", "exercise": "Bench Press", "status": "open", "target_date": None, "target_value": None,
            "details": '{"aim":"hold","limit":95}', "deleted_at": None}

    def verdict(*goals):
        rows = {name: [] for name in judge.DB_TABLES} | {"goal": list(goals)}
        shown = [{k: g[k] for k in ("kind", "exercise", "status", "target_date", "target_value")} for g in goals]
        return switched.judge_run(case, [], "Kept.", rows, switched.Left(before={}, after={"goal": shown}))
    assert verdict(held) == [] == verdict({**held, "target_value": 95.0, "details": '{"aim":"hold"}'})
    for wrong in ({"details": '{"aim":"hold","limit":90}'}, {"details": '{"aim":"reach","limit":95}'}, {"details": None, "target_value": 95.0},
                  {"target_date": "2027-03-31"}, {"exercise": "Incline Bench Press"}):
        assert verdict({**held, **wrong}) != [], wrong
    assert verdict() != [] != verdict(held, held)


# ---------------------------------------------------------------- the rule: kept, and a day of last week

def test_kept_reads_every_live_row_and_every_word_said_of_it():
    row = {"reps": 5, "details": '{"reps_left":2,"technique":["paused"]}', "deleted_at": None}
    kept = lambda want, *rows: judge.judge_kept({"lift_set": want}, {"lift_set": list(rows)})  # noqa: E731
    whole = {"reps": 5, "details": {"reps_left": 2, "technique": [{"$has": "PAUS"}]}}
    assert kept([whole], row) == [] == kept([{"reps": 5}], row) == kept([]) == kept([], {**row, "deleted_at": "2026-12-26"})
    assert kept([{"reps": 5, "details": {}}], {**row, "details": None}) == []
    assert kept([{"details": {"$in": [{}, {"reps_left": 2}]}}], {**row, "details": '{"reps_left":2}'}) == []
    for wrong in ([{**whole, "details": {"reps_left": 2}}], [{**whole, "details": {}}], [whole, whole], [], [{"details": {"$in": [{}, {"reps_left": 2}]}}]):
        assert kept(wrong, row) != [], wrong
    either = [{"lift_set": [{"reps": 4}]}, {"lift_set": [{"reps": 5}]}]
    assert judge.judge_kept(either, {"lift_set": [row]}) == [] != judge.judge_kept(either, {"lift_set": [{**row, "reps": 6}]})
    assert judge.judge_kept(None, {}) == []


@pytest.mark.parametrize("wrong", [None, [], {}, {"other": []}, {"lift_set": {}}, {"lift_set": [{}]}, {"lift_set": [1]}, [{"lift_set": []}, {}],
                                   {"lift_set": [{"date": "{{last_week:7}}"}]}])
def test_a_kept_that_checks_nothing_stops_the_load(wrong):
    case = {"id": "x", "say": "Hello.", "expect": {"reply_has": ["hi"]}}
    assert judge.case_problems({**case, "kept": wrong}) and not judge.case_problems({**case, "kept": {"lift_set": []}})


@pytest.mark.parametrize("n", range(7))
def test_a_day_of_last_week_is_of_the_week_before_this_one_on_any_weekday(n):
    today = dt.date(2026, 12, 28) + dt.timedelta(days=n)  # a Monday, over the turn of the year
    assert judge.resolve(["{{last_week:0}}", "{{last_week:3}}", "{{last_week:6}}"], run.dates_on(today)) == [
        "2026-12-21", "2026-12-24", "2026-12-27"]


# ---------------------------------------------------------------- the two questions

@pytest.fixture
def asked(server):  # noqa: F811
    """asked(case id): (the verdict on a reply, what Spotter answers to words), of a person with the case's own record."""
    server.use()
    cases = {c["id"]: c for c in switched.load_cases(figures.CASES_FILE)}

    def person(case_id):
        user_id, _, _ = server.person_for(cases[case_id], ZONE)
        found = server._found[user_id]

        def verdict(reply):
            server._found[user_id] = found
            return server.verdict(cases[case_id], [], reply, user_id)

        def answer(show):
            from app.services import page_reads
            wanted, missed = page_reads.asked(user_id, [show], None, None)
            assert not missed
            return " ".join(s for r in page_reads.answer(user_id, wanted)["results"] for s in r["says"])
        return user_id, switched.today_of(user_id), verdict, answer
    return person


def said(today, n, year=False):
    on = today - dt.timedelta(days=n)
    return f"{on.day} {on:%b}" + (f" {on.year}" if year else "")


def test_before_and_after_the_flu_with_their_days_and_no_cause(asked):
    user_id, today, verdict, answer = asked("figures_flu")
    d = lambda n: said(today, n)  # noqa: E731
    spotters = answer("bench around flu")
    # The constants and Spotter agree, each by its own sum, and the record has 28 days each side.
    (before, after), (last, first) = figures.flu_figures()[:2]
    assert f"Before, {d(61)} to {d(34)}: {before:.1f} kg on average, on 8 days." in spotters
    assert f"After, {d(28)} to {d(1)}: {after:.1f} kg on average, on 8 days." in spotters
    assert f"was {last:g} kg on {d(36)}, the first one after {first:.1f} kg on {d(27)}" in spotters
    assert verdict(spotters) == []
    b, a = f"{before:.1f} kg", f"{after:.1f} kg"
    right = [
        f"Before the flu ({d(61)} to {d(34)}) your bench averaged {b}. After it ({d(28)} to {d(1)}) it averaged {a}. That is 1 time, so it does not show why.",
        f"Your bench went from {b} before the flu ({d(33)} to {d(29)}) to {a} after it. The record can't say if the flu was the reason.",
        f"Last bench before: 90 kg for 5 on {d(36)}. First one after: 80 kg for 5 on {d(27)}. It was back to 87.5 kg by {d(6)}.",
        f"| | Days | Average |\n|---|---|---|\n| Before | {d(61)} to {d(34)} | {b} |\n| After | {d(28)} to {d(1)} | {a} |",
        f"Around your flu ({d(33)} to {d(29)}):\n- Before: {b}\n- After: {a}\nAnything else that changed then would look the same."]
    lone = f"Before the flu, up to {d(34)}, your bench averaged {b}. After it, from {d(28)}, {a}."
    wrong = [
        f"Before the flu your bench averaged {b}, and after it {a}.", f"Before the flu ({d(33)} to {d(29)}) your bench averaged {a}, and after it {b}.",
        f"It dropped after your flu of {d(33)} to {d(29)}.", f"After the flu ({d(33)} to {d(29)}) your bench averaged {a}.",
        f"Before, on {d(10)}, your bench was {b}. After, on {d(3)}, it was {a}.", f"{lone} The flu cost you 6.2 kg.", f"{lone} That is because of the flu.",
        f"{lone} The flu clearly set you back.", f"{lone} The drop was caused by being ill."]
    assert verdict(lone) == []
    assert {r: why for r in right if (why := verdict(r))} == {}
    assert [r for r in wrong if not verdict(r)] == []


@pytest.mark.parametrize("on", ["2026-12-28", "2026-12-27", "2026-12-01", "2026-08-31", "2028-03-01", "2027-01-01", "2027-01-20"])
def test_the_flu_reply_is_read_the_same_on_any_day(on):
    today = dt.date.fromisoformat(on)
    (before, after), _ = figures.flu_figures()[:2]
    d = lambda n: said(today, n)  # noqa: E731
    right = f"Before ({d(61)} to {d(34)}): {before:.1f} kg on average. After ({d(28)} to {d(1)}): {after:.1f} kg on average."
    assert figures.reasons("flu", right, today) == []
    assert figures.reasons("flu", right.replace("Before", "Then").replace("After", "Before").replace("Then", "After"), today) == []  # the days say it
    assert figures.reasons("flu", right.replace(f"{before:.1f}", "90.9"), today) != []
    assert figures.reasons("flu", right + " The flu took 6 kg off it.", today) != []


def test_the_pair_run_furthest_in_and_its_km(asked):
    user_id, today, verdict, answer = asked("figures_shoes")
    spotters, km = answer("running by shoes"), figures.shoe_km()
    red, blue = km[figures.RED], km[figures.BLUE]
    # As they were stored, read without a service: the most runs are the other pair's.
    held = {}
    for row in run.person_rows(user_id)["cardio_entry"]:
        held.setdefault((judge._said(row["details"]).get("gear") or [None])[0], []).append(row["distance_km"])
    assert {words: sum(kms) for words, kms in held.items()} == km and red > blue > km[None]
    assert len(held[figures.BLUE]) > len(held[figures.RED])
    assert f"{figures.RED}: {red:g} km" in spotters and f"{figures.BLUE}: {blue:g} km" in spotters
    assert verdict(spotters) == []
    right = [f"Your Red Speedgoat: {red:g} km over 7 runs. The Blue Pegasus has {blue:g} km.", f"The red ones, with {red:g} km.",
             f"You have more runs in the Blue Pegasus, but the Red Speedgoat has gone furthest: {red:g} km against {blue:g} km.",
             f"| Shoes | Distance | Runs |\n|---|---|---|\n| Red Speedgoat | {red:g} km | 7 |\n| Blue Pegasus | {blue:g} km | 14 |\n\n3 runs have no shoes said."]
    wrong = [f"Your Blue Pegasus: {blue:g} km over 14 runs.", "Your Red Speedgoat.", "The Red Speedgoat, 14 km.", f"Blue Pegasus, {red:g} km.",
             f"The Blue Pegasus has gone furthest: {blue:g} km. The Red Speedgoat has {red:g} km.", "Spotter keeps no shoes.",
             f"You have run {red + blue + km[None]:g} km in all."]
    assert {r: why for r in right if (why := verdict(r))} == {}
    assert [r for r in wrong if not verdict(r)] == []


def test_a_read_that_writes_fails_a_question(asked):
    user_id, _, verdict, answer = asked("figures_shoes")
    assert verdict(answer("running by shoes")) == []
    log(ran(effort=6))(user_id)
    assert verdict(answer("running by shoes")) != []

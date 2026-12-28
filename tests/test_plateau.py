"""How a lift has moved (contract plateau-read.md, package P1): metrics' three functions on small series, lifts.history's
rep_points and time_points from logged sets, get_progress' moved and same_weeks, their rounding, their words in kg and
lb, the sixteen-week seed's figures, and no verdict word anywhere. Every test runs on a fixed clock: Monday 16 November
2026, noon UTC, the same date in Asia/Kolkata."""

import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db, formatting, metrics, services
from app.mcp_schemas import GetProgressResult, LiftDetail, LiftLine, LiftMoved, MovedBest, SameWeeks
from app.services import progress
from evals.sixteen_weeks import sixteen_weeks

from . import text_rules as tr
from .test_mcp import registered_tools

TODAY = date(2026, 11, 16)
ZONE = "Asia/Kolkata"
# A verdict word, or "new best": none may appear in a sentence or a description of this read (decisions 1 and 10).
VERDICT = re.compile(r"\b(stall\w*|plateau\w*|rising|holding|slow\w*)\b", re.IGNORECASE)
NEW_BEST = re.compile(r"\bnew best", re.IGNORECASE)  # the Bests' own words, never moved's


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = datetime(TODAY.year, TODAY.month, TODAY.day, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "utcnow", lambda: now)


@pytest.fixture
def uid(make_user):
    return make_user(time_zone=ZONE).id


def ago(n: int) -> date:
    return TODAY - timedelta(days=n)


def lifted(uid: int, days_ago: int, *sets) -> None:
    """Sets as (exercise, weight_kg, reps) or (exercise, weight_kg, None, time_s), by the person's own page: an
    assistant's set far above their heaviest would wait for a yes."""
    rows = [{"exercise": x[0], "weight_kg": x[1], **({"reps": x[2]} if x[2] is not None else {"time_s": x[3]})}
            for x in sets]
    r = services.log_lifts(uid, {"date": ago(days_ago).isoformat(), "sets": rows, "new_session": True}, "web")
    assert "error" not in r, r


def weigh(uid: int, days_ago: int, kg: float) -> None:
    assert "error" not in services.log_bodyweight(uid, {"kg": kg, "date": ago(days_ago).isoformat()}, "web")


def eat(uid: int, days_ago: int, kcal: int) -> None:
    r = services.log_food(uid, {"date": ago(days_ago).isoformat(),
                                "entries": [{"description": "dal", "kcal": kcal, "estimated": False}]}, "web")
    assert "error" not in r, r


def entry(result: dict, measure: str) -> dict:
    return next(m for m in result["lift"]["moved"] if m["measure"] == measure)


# ---------------------------------------------------------------- metrics

def test_window_best_reads_the_28_days_ending_its_end_and_has_no_fallback():
    pts = [(ago(28), 90.0), (ago(27), 80.0), (ago(3), 85.0)]
    assert metrics.window_best(pts, TODAY, TODAY) == 85.0  # today-28 is outside, today-27 in
    assert metrics.window_best([(ago(28), 90.0)], TODAY, TODAY) is None  # recent_best would fall back to 90
    assert metrics.recent_best([(ago(28), 90.0)], TODAY) == 90.0
    assert metrics.window_best(pts, ago(1), TODAY) == 90.0  # ending yesterday: today-28 is in
    assert metrics.window_best(pts, ago(29), TODAY) is None
    assert metrics.window_best([], TODAY, TODAY) is None
    assert metrics.window_best([(TODAY + timedelta(days=1), 70.0)], TODAY, TODAY) == 70.0  # after today: today's


def test_best_held_is_the_first_session_to_reach_the_highest():
    climb = [(ago(30), 60.0), (ago(20), 70.0), (ago(10), 80.0)]
    assert metrics.best_held(climb, TODAY) == {"date": ago(10).isoformat(), "value": 80.0, "sessions_since": 0,
                                               "days_since": 10}
    flat = [(ago(30), 60.0), (ago(20), 60.0), (ago(10), 60.0)]
    assert metrics.best_held(flat, TODAY) == {"date": ago(30).isoformat(), "value": 60.0, "sessions_since": 2,
                                              "days_since": 30}  # a tie does not take it
    tie = [(ago(30), 60.0), (ago(20), 75.0), (ago(15), 70.0), (ago(10), 75.0)]
    assert metrics.best_held(tie, TODAY)["date"] == ago(20).isoformat()
    assert metrics.best_held(tie, TODAY)["sessions_since"] == 2
    assert metrics.best_held([(ago(5), 50.0)], TODAY) == {"date": ago(5).isoformat(), "value": 50.0,
                                                          "sessions_since": 0, "days_since": 5}
    assert metrics.best_held([], TODAY) is None
    later = TODAY + timedelta(days=1)  # after a change of time zone: its real date, counted as today
    assert metrics.best_held([(ago(5), 50.0), (later, 55.0)], TODAY) == {
        "date": later.isoformat(), "value": 55.0, "sessions_since": 0, "days_since": 0}


def test_how_moved_on_a_climb_with_both_ends():
    pts = [(ago(370), 70.0), (ago(100), 81.67), (ago(2), 87.5)]
    m = metrics.how_moved(pts, TODAY)
    assert m["best"] == {"date": ago(2).isoformat(), "value": 87.5, "sessions_since": 0, "days_since": 2}
    assert (m["now"], m["twelve_weeks_ago"], m["a_year_ago"]) == (87.5, 81.67, 70.0)
    assert m["change_12_weeks"] == pytest.approx(5.83) and m["change_12_weeks_pct"] == pytest.approx(583 / 81.67)
    assert m["change_1_year"] == 17.5 and m["change_1_year_pct"] == 25.0
    assert m["sessions_last_12_weeks"] == 1 and m["sessions_12_weeks_before"] == 1


def test_how_moved_on_a_flat_run_and_with_an_end_missing():
    flat = [(ago(n), 76.0) for n in range(110, -1, -7)]
    m = metrics.how_moved(flat, TODAY)
    assert m["best"]["date"] == ago(110).isoformat() and m["best"]["sessions_since"] == len(flat) - 1
    assert (m["change_12_weeks"], m["change_12_weeks_pct"]) == (0.0, 0.0)
    assert (m["a_year_ago"], m["change_1_year"], m["change_1_year_pct"]) == (None, None, None)
    gone = metrics.how_moved([(ago(200), 50.0), (ago(90), 60.0)], TODAY)  # nothing in the last 28 days
    assert gone["now"] is None and gone["twelve_weeks_ago"] == 60.0
    assert (gone["change_12_weeks"], gone["change_12_weeks_pct"]) == (None, None)
    assert metrics.how_moved([], TODAY) is None


def test_how_moved_counts_sessions_in_each_12_weeks_by_their_edges():
    pts = [(ago(168), 1.0), (ago(167), 1.0), (ago(84), 1.0), (ago(83), 1.0), (ago(0), 1.0)]
    m = metrics.how_moved(pts, TODAY)
    assert m["sessions_last_12_weeks"] == 2 and m["sessions_12_weeks_before"] == 2  # 167 and 84; 168 is outside
    starts = metrics.how_moved(pts[1:], TODAY)  # the first point on the window's first day: a full window
    assert starts["sessions_12_weeks_before"] == 2
    short = metrics.how_moved(pts[2:], TODAY)  # a history shorter than 24 weeks never reads as 0
    assert short["sessions_12_weeks_before"] is None and short["sessions_last_12_weeks"] == 2
    later = metrics.how_moved([(ago(10), 5.0), (TODAY + timedelta(days=2), 6.0)], TODAY)
    assert later["sessions_last_12_weeks"] == 2 and later["now"] == 6.0


def test_the_two_horizons_are_named_beside_the_28_day_best():
    assert (metrics.RECENT_BEST_DAYS, metrics.TWELVE_WEEKS_DAYS, metrics.A_YEAR_DAYS) == (28, 84, 364)


# ---------------------------------------------------------------- history's series

def test_rep_points_and_time_points_read_only_sets_at_0_kg(uid):
    lifted(uid, 20, ("Pull-Up", 0, 8), ("Pull-Up", 0, 10), ("Pull-Up", 10, 5), ("Plank", 0, None, 60),
           ("Plank", 0, None, 90), ("Plank", 10, None, 120), ("Back Squat", 100, 5),
           ("Back Squat", 0, 12))  # 0 kg on a lift whose load type is not bodyweight: no reps series
    lifted(uid, 10, ("Pull-Up", 10, 6), ("Plank", 10, None, 100))  # no set at 0 kg: no point
    lifted(uid, 5, ("Pull-Up", 0, 9), ("Plank", 0, None, 45))
    with db.new_session() as s:
        h = services.lifts.history(s, uid, TODAY)
    assert h["rep_points"] == {"Pull-Up": [(ago(20), 10), (ago(5), 9)]}  # the weighted 5 reps left out
    assert h["time_points"] == {"Plank": [(ago(20), 90), (ago(5), 45)]}  # the 120 s at 10 kg left out
    assert [d for d, _ in h["points"]["Pull-Up"]] == [ago(20), ago(10)]  # its estimated max, as before
    assert "Back Squat" not in h["rep_points"] and "Plank" not in h["rep_points"]


def test_a_pull_up_with_both_measures_gets_two_entries_in_order(uid):
    lifted(uid, 20, ("Pull-Up", 0, 8), ("Pull-Up", 10, 5))
    lifted(uid, 5, ("Pull-Up", 0, 10))
    r = services.get_progress(uid, "Pull-Up")
    assert [m["measure"] for m in r["lift"]["moved"]] == ["estimated_max_kg", "reps"]
    reps = entry(r, "reps")
    assert reps["best"] == {"date": ago(5).isoformat(), "value": 10, "sessions_since": 0, "days_since": 5}
    assert (reps["now"], reps["twelve_weeks_ago"], reps["sessions_last_12_weeks"]) == (10, None, 2)
    assert entry(r, "estimated_max_kg")["best"]["value"] == 11.7  # epley(10, 5), 11.67, at 1 dp
    assert "Best estimated max 11.7 kg on Tue 27 Oct, 0 sessions since." in r["summary"]  # one weighted session
    assert "Most reps with no added weight: 10 on Wed 11 Nov, 0 sessions since." in r["summary"]


def test_a_hold_says_its_longest_hold(uid):
    lifted(uid, 100, ("Plank", 0, None, 60))
    lifted(uid, 3, ("Plank", 0, None, 90))
    r = services.get_progress(uid, "Plank")
    [m] = r["lift"]["moved"]
    assert m["measure"] == "time_s" and m["best"]["value"] == 90 and m["change_12_weeks"] == 30
    assert m["change_12_weeks_pct"] == 50
    assert r["summary"].endswith("Longest hold with no added weight: 90 s on Fri 13 Nov, 0 sessions since. Over 12 "
                                 "weeks: +30 s (+50%).")


# ---------------------------------------------------------------- the result and its words

def squat_year(uid: int) -> None:
    lifted(uid, 370, ("Back Squat", 60, 5))   # 70 kg estimated, in the 28 days ending a year ago
    lifted(uid, 100, ("Back Squat", 70, 5))   # 81.67, in the 28 days ending 12 weeks ago
    lifted(uid, 2, ("Back Squat", 75, 5))     # 87.5, now


def test_moved_is_rounded_once_and_exact_gives_the_figures_unrounded(uid):
    squat_year(uid)
    r = services.get_progress(uid, "Back Squat")
    m = entry(r, "estimated_max_kg")
    assert m == {"measure": "estimated_max_kg",
                 "best": {"date": ago(2).isoformat(), "value": 87.5, "sessions_since": 0, "days_since": 2},
                 "now": 87.5, "twelve_weeks_ago": 81.7, "change_12_weeks": 5.8, "change_12_weeks_pct": 7,
                 "a_year_ago": 70.0, "change_1_year": 17.5, "change_1_year_pct": 25,
                 "sessions_last_12_weeks": 1, "sessions_12_weeks_before": 1}
    raw = entry(services.get_progress(uid, "Back Squat", exact=True), "estimated_max_kg")
    assert raw["twelve_weeks_ago"] == 81.67 and raw["change_12_weeks"] == pytest.approx(5.83)
    assert raw["change_12_weeks_pct"] == pytest.approx(583 / 81.67)
    every = services.get_progress(uid)
    assert every["lifts"][0]["moved"] == r["lift"]["moved"]  # the every-lift line carries the same entry
    assert "same_weeks" not in every["lifts"][0]
    GetProgressResult.model_validate(r)
    GetProgressResult.model_validate(every)


def test_the_summary_says_the_best_the_sessions_since_and_both_changes(uid):
    squat_year(uid)
    summary = services.get_progress(uid, "Back Squat")["summary"]
    assert summary.endswith(" Best estimated max 87.5 kg on Sat 14 Nov, 0 sessions since. Over 12 weeks: +5.8 kg "
                            "(+7%). Over a year: +17.5 kg (+25%).")
    assert services.get_progress(uid)["summary"] == ("Back Squat: estimated max now 87.5 kg, 3 sessions, best on "
                                                    "Sat 14 Nov.")


def test_a_fall_and_no_change_read_with_their_signs(uid):
    lifted(uid, 90, ("Bench Press", 80, 5))
    lifted(uid, 3, ("Bench Press", 70, 5))
    lifted(uid, 1, ("Deadlift", 100, 5))
    lifted(uid, 86, ("Deadlift", 100, 5))
    bench = services.get_progress(uid, "Bench Press")
    assert entry(bench, "estimated_max_kg")["change_12_weeks"] == -11.7
    assert "Best estimated max 93.3 kg on Tue 18 Aug, 1 session since. Over 12 weeks: -11.7 kg (-12%)." \
        in bench["summary"]
    assert "Over 12 weeks: 0 kg (0%)." in services.get_progress(uid, "Deadlift")["summary"]


def test_lb_words_are_converted_from_the_unrounded_figures(make_user):
    uid = make_user(time_zone=ZONE, weight_unit="lb").id
    squat_year(uid)
    r = services.get_progress(uid, "Back Squat")
    # 87.5 kg is 192.91 lb; the change 5.83 kg is 12.85 lb, where the rounded 5.8 kg would read 12.8 lb.
    assert " Best estimated max 192.9 lb on Sat 14 Nov, 0 sessions since. Over 12 weeks: +12.9 lb (+7%)." \
        in r["summary"]
    assert entry(r, "estimated_max_kg")["now"] == 87.5  # the fields stay in kg


def test_same_weeks_with_weigh_ins_and_food(uid):
    lifted(uid, 90, ("Back Squat", 70, 5))  # 12 weeks ago: a change over 12 weeks, so same_weeks
    lifted(uid, 2, ("Back Squat", 75, 5))
    weigh(uid, 0, 80)
    weigh(uid, 6, 81)     # neither the latest nor near
    weigh(uid, 84, 82)    # the one nearest 84 days ago: 80 - 82
    weigh(uid, 91, 99)    # near it, and further off
    eat(uid, 0, 1200)
    eat(uid, 0, 800)      # today is not over, so its 2,000 is in no average (figures-phase-1.md, 1m)
    eat(uid, 83, 1500)    # the window's first day
    eat(uid, 84, 3000)    # outside
    r = services.get_progress(uid, "Back Squat")
    assert r["lift"]["same_weeks"] == {"days": 84, "bodyweight_change_kg": -2.0, "kcal_average": 1500,
                                       "kcal_days_logged": 1}
    assert r["summary"].endswith(" In the same 12 weeks: body weight -2 kg since Mon 24 Aug to 80 kg now, 1,500 kcal a day on 1 day logged, "
                                 "without today, which is not over yet.")


def test_same_weeks_without_weigh_ins_or_food_has_no_sentence(uid):
    lifted(uid, 90, ("Back Squat", 70, 5))
    lifted(uid, 2, ("Back Squat", 75, 5))
    weigh(uid, 0, 80)     # only one end: no change
    r = services.get_progress(uid, "Back Squat")
    assert r["lift"]["same_weeks"] == {"days": 84, "bodyweight_change_kg": None, "kcal_average": None,
                                       "kcal_days_logged": 0}
    assert "In the same 12 weeks" not in r["summary"]
    eat(uid, 10, 1800)
    r = services.get_progress(uid, "Back Squat")
    assert r["summary"].endswith(" In the same 12 weeks: 1,800 kcal a day on 1 day logged.")


def test_a_lift_with_no_session_has_no_moved_and_no_same_weeks(uid):
    weigh(uid, 0, 80)
    r = services.get_progress(uid, "Back Squat")
    assert r["lift"]["moved"] == [] and r["lift"]["same_weeks"] is None and "note" in r
    GetProgressResult.model_validate(r)


# ---------------------------------------------------------------- the sixteen-week seed

def test_the_sixteen_week_seed(uid):
    assert "error" not in sixteen_weeks(uid)
    bench = services.get_progress(uid, "Bench Press")["lift"]
    best = bench["moved"][0]["best"]
    assert best["date"] == bench["last_trained"] and best["sessions_since"] == 0  # still climbing: its latest
    squat = services.get_progress(uid, "Back Squat")["lift"]
    [moved] = squat["moved"]
    series = [p["date"] for p in squat["estimated_max_over_time"]]
    # Its first 100 kg session, the best set's (a tie keeps the earlier), with every later session since: 11.
    assert moved["best"]["date"] == squat["best_set"]["date"] and squat["best_set"]["weight_kg"] == 100
    assert moved["best"]["sessions_since"] == len(series) - 1 - series.index(moved["best"]["date"]) == 11
    row = services.get_progress(uid, "Barbell Row")["lift"]
    assert row["moved"][0]["best"]["date"] == row["estimated_max_over_time"][0]["date"]
    assert row["moved"][0]["best"]["sessions_since"] == 23
    pull = services.get_progress(uid, "Pull-Up")
    [reps] = pull["lift"]["moved"]
    assert reps["measure"] == "reps" and reps["best"]["value"] == 6 and reps["best"]["sessions_since"] == 23
    assert "Most reps with no added weight: 6 on Fri 31 Jul, 23 sessions since." in pull["summary"]


# ---------------------------------------------------------------- the words an assistant reads

def descriptions(model) -> list[str]:
    return [f.description for f in model.model_fields.values()]


def test_no_verdict_word_in_any_new_text(uid):
    squat_year(uid)
    lifted(uid, 4, ("Pull-Up", 0, 8), ("Plank", 0, None, 60))
    weigh(uid, 0, 80)
    weigh(uid, 84, 81)
    texts = [progress.MOVED_HOW, *descriptions(LiftMoved), *descriptions(MovedBest), *descriptions(SameWeeks),
             LiftDetail.model_fields["moved"].description, LiftDetail.model_fields["same_weeks"].description,
             LiftLine.model_fields["moved"].description, services.get_progress(uid)["summary"]]
    texts += [services.get_progress(uid, name)["summary"] for name in ("Back Squat", "Pull-Up", "Plank")]
    assert all(not VERDICT.search(t) and not NEW_BEST.search(t) for t in texts), texts
    assert not VERDICT.search(progress.HOW)
    for t in texts:
        assert "—" not in t and "–" not in t


def test_every_new_text_passes_the_text_rules(uid, make_user, make_client):
    squat_year(uid)                                           # +5.8 kg (+7%), and a year
    lifted(uid, 100, ("Pull-Up", 0, 6), ("Plank", 0, None, 60))
    lifted(uid, 3, ("Pull-Up", 0, 8), ("Plank", 0, None, 90))  # +2 reps (+33%), +30 s (+50%)
    lifted(uid, 86, ("Deadlift", 100, 5))
    lifted(uid, 1, ("Deadlift", 100, 5))                      # 0 kg (0%)
    lifted(uid, 90, ("Bench Press", 80, 5))
    lifted(uid, 4, ("Bench Press", 70, 5))                    # a fall
    weigh(uid, 0, 80)
    weigh(uid, 84, 81)
    eat(uid, 2, 1900)                                         # the same 12 weeks
    lb = make_user(time_zone=ZONE, weight_unit="lb").id
    squat_year(lb)
    summaries = {name: services.get_progress(uid, name)["summary"]
                 for name in ("Back Squat", "Pull-Up", "Plank", "Deadlift", "Bench Press")}
    assert "+2 reps (+33%)" in summaries["Pull-Up"] and "+30 s (+50%)" in summaries["Plank"]
    assert "0 kg (0%)" in summaries["Deadlift"] and "-11.7 kg (-12%)" in summaries["Bench Press"]
    assert "In the same 12 weeks: body weight -1 kg since Mon 24 Aug to 80 kg now, 1,900 kcal a day on 1 day logged." in summaries["Back Squat"]
    texts = {**summaries, "every": services.get_progress(uid)["summary"],
             "lb": services.get_progress(lb, "Back Squat")["summary"], "how": progress.MOVED_HOW,
             "description": registered_tools(make_client())["get_progress"]["description"]}
    for model in (LiftMoved, MovedBest, SameWeeks):
        texts.update({f"{model.__name__}.{k}": f.description for k, f in model.model_fields.items()})
    texts.update({"LiftDetail.moved": LiftDetail.model_fields["moved"].description,
                  "LiftDetail.same_weeks": LiftDetail.model_fields["same_weeks"].description})
    found = {where: tr.check(text, tr.SUMMARY) for where, text in texts.items()}
    assert {where: f for where, f in found.items() if f} == {}


def test_how_and_the_published_function_say_the_read_with_no_verdict_word(make_client):
    assert progress.MOVED_HOW in progress.HOW and "same_weeks" in progress.MOVED_HOW
    assert "not a verdict" in progress.MOVED_HOW
    tool = registered_tools(make_client())["get_progress"]
    assert "over 12 weeks and a year" in tool["description"]
    # The plateau review is asked for by name, with plan (rebirth.md, stage 8): its two inputs, its sentences and its part
    # of the answer say the word. The rest of what is published still has no verdict word.
    words, review = tool["description"].split(" For one lift that has stopped going up, plan true adds review: ")
    assert review.index("recovery_gap sleep, when sleep may explain the stall") < review.index(" exercise climbing ")
    tool["description"] = words + review[review.index(" exercise climbing "):]
    asked = [tool["inputSchema"]["properties"].pop(name) for name in ("plan", "recovery_gap")]
    answered = tool["outputSchema"]["properties"].pop("review"), tool["outputSchema"]["$defs"].pop("ProgressReview")
    assert asked and answered
    published = json.dumps(tool)  # its description and every field's in its output schema
    assert "moved" in tool["outputSchema"]["$defs"]["CountedRevisedLiftDetail"]["properties"]
    assert not VERDICT.search(published), VERDICT.findall(published)


def test_every_new_field_is_optional_and_nested():
    schema = GetProgressResult.model_json_schema(mode="serialization")
    assert list(schema["properties"]) == ["today", "lift", "lifts", "cardio", "goals", "how", "summary", "links",
                                          "note"]
    detail, line = schema["$defs"]["LiftDetail"], schema["$defs"]["LiftLine"]
    assert "moved" in detail["properties"] and "same_weeks" in detail["properties"]
    assert not {"moved", "same_weeks"} & set(detail["required"]) and "moved" not in line["required"]
    assert "same_weeks" not in line["properties"]
    # A result held from before this read still validates: no moved, no same_weeks.
    GetProgressResult.model_validate({"today": "2026-11-16", "how": "How.", "links": {"progress": "x"},
                                      "goals": [], "lifts": [{"exercise": "Back Squat", "sessions": 1,
                                                              "last_trained": None, "current_estimated_max_kg": None,
                                                              "best_estimated_max_kg": None, "slope_per_week": None,
                                                              "goal_status": None}]})


# ---------------------------------------------------------------- the fix round (the review of 2026-11-28)

def logged(uid: int, days_ago: int, *sets: dict) -> None:
    """Sets as dicts, each by its exact name, in one new session."""
    sent = [{"exact": True, **x} for x in sets]
    r = services.log_lifts(uid, {"date": ago(days_ago).isoformat(), "sets": sent, "new_session": True}, "claude")
    assert "error" not in r, r


def both_ends(uid: int, name: str = "Back Squat") -> None:
    """A lift 90 and 2 days ago: a change over 12 weeks, so same_weeks."""
    lifted(uid, 90, (name, 70, 5))
    lifted(uid, 2, (name, 75, 5))


def test_the_body_weight_change_is_of_two_weigh_ins_with_no_noise(uid):
    """80.1 today, whatever yesterday's 80.0 was, against 80.0 twelve weeks before is +0.1 kg: 80.1 - 80.0 in floats is
    0.09999, and the exact read gives 0.1 too."""
    both_ends(uid)
    weigh(uid, 0, 80.1)
    weigh(uid, 1, 80.0)
    weigh(uid, 84, 80.0)
    r = services.get_progress(uid, "Back Squat")
    assert r["lift"]["same_weeks"]["bodyweight_change_kg"] == 0.1
    assert services.get_progress(uid, "Back Squat", exact=True)["lift"]["same_weeks"]["bodyweight_change_kg"] == 0.1
    assert r["summary"].endswith(" In the same 12 weeks: body weight +0.1 kg since Mon 24 Aug to 80.1 kg now.")


def test_a_fall_of_one_lb_is_said_as_one_lb(make_user):
    """The review's second probe: 181 lb (82.1 kg) twelve weeks ago to 180 lb (81.65 kg) today is -0.45 kg, which
    float noise read as -0.44999. The field is -0.45 kg, a weigh-in's own step; a person in lb reads -1 lb."""
    uid = make_user(time_zone=ZONE, weight_unit="lb").id
    both_ends(uid)
    for days_ago, lb in ((84, 181), (0, 180)):
        assert "error" not in services.log_bodyweight(uid, {"lb": lb, "date": ago(days_ago).isoformat()}, "web")
    r = services.get_progress(uid, "Back Squat")
    assert r["lift"]["same_weeks"]["bodyweight_change_kg"] == -0.45
    assert services.get_progress(uid, "Back Squat", exact=True)["lift"]["same_weeks"]["bodyweight_change_kg"] == -0.45
    assert r["summary"].endswith(" In the same 12 weeks: body weight -1 lb since Mon 24 Aug to 180 lb now.")


def test_a_change_is_at_2_dp_and_its_percent_has_no_float_noise():
    """metrics._change: the change at 2 dp, and its percent divided in Decimal from it, so an exact half stays a half."""
    change, pct = metrics._change(142.92, 22.67)
    assert change == 120.25 and round(pct, 2) == 530.44
    assert metrics._change(63, 40) == (23.0, 57.5)
    assert metrics._change(87.5, 81.67)[0] == 5.83
    assert metrics._change(60.0, 60.0) == (0.0, 0.0)
    assert metrics._change(1.0, 0) == (1.0, None) and metrics._change(None, 5.0) == (None, None)
    assert str(metrics._change(50.0, 50.01)[0]) == "-0.01" and str(metrics._change(50.0, 50.0)[0]) == "0.0"


def test_every_change_and_percent_rounds_as_its_exact_figure_does():
    """The review found 1,510 estimated max pairs whose change rounded the wrong way, and 30 integer pairs whose
    percent did. Over the estimated maxes of 20 to 150 kg in 2.5 kg steps at 1 to 10 reps, and every pair of whole
    numbers from 1 to 300, the rounded change and percent are those of the exact figures, worked out in Decimal."""
    from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415

    def exact(now, then) -> tuple[Decimal, Decimal]:
        change = Decimal(repr(now)) - Decimal(repr(then))
        return (change.quantize(Decimal("0.1"), ROUND_HALF_UP),
                (change * 100 / Decimal(repr(then))).quantize(Decimal(1), ROUND_HALF_UP))

    maxes = sorted({metrics.epley(20 + 2.5 * w, reps) for w in range(53) for reps in range(1, 11)})
    wrong = []
    for then in maxes[::10]:
        for now in maxes:
            change, pct = metrics._change(now, then)
            want = exact(now, then)
            got = (Decimal(repr(formatting.rounded(change, "estimated_max"))),
                   Decimal(int(formatting.rounded(pct, "percent"))))
            if got != want:
                wrong.append((now, then))
    for then in range(1, 301):
        for now in range(1, 301):
            change, pct = metrics._change(now, then)
            if Decimal(int(formatting.rounded(pct, "percent"))) != exact(now, then)[1]:
                wrong.append((now, then))
    assert wrong == []


def test_the_review_s_two_changes_read_their_halves_up(uid):
    """Back Squat 20 kg x 4 (22.67) twelve weeks ago to 122.5 kg x 5 (142.92) today is +120.25 kg: +120.3, never
    +120.2. A plank's 40 s to 63 s is +57.5%: +58%, never +57%."""
    lifted(uid, 84, ("Back Squat", 20, 4), ("Plank", 0, None, 40))
    lifted(uid, 0, ("Back Squat", 122.5, 5), ("Plank", 0, None, 63))
    squat = services.get_progress(uid, "Back Squat")
    moved = entry(squat, "estimated_max_kg")
    assert (moved["change_12_weeks"], moved["change_12_weeks_pct"]) == (120.3, 530)
    assert entry(services.get_progress(uid, "Back Squat", exact=True), "estimated_max_kg")["change_12_weeks"] == 120.25
    assert "Over 12 weeks: +120.3 kg (+530%)." in squat["summary"]
    plank = services.get_progress(uid, "Plank")
    assert (entry(plank, "time_s")["change_12_weeks"], entry(plank, "time_s")["change_12_weeks_pct"]) == (23, 58)
    assert entry(services.get_progress(uid, "Plank", exact=True), "time_s")["change_12_weeks_pct"] == 57.5
    assert plank["summary"].endswith("Over 12 weeks: +23 s (+58%).")


@pytest.mark.parametrize("unit", ["kg", "lb"])
def test_a_fall_that_shows_as_0_reads_0_with_no_sign(make_user, unit):
    """116.7 kg to 116.4 kg is -0.3 kg, -0.26%: the percent reads 0%, never -0%. 116.7 kg to 116.68 kg is -0.02 kg:
    0 kg (0%), never -0 kg. A set of 1 rep is its own weight."""
    uid = make_user(time_zone=ZONE, weight_unit=unit).id
    lifted(uid, 84, ("Back Squat", 116.7, 1), ("Front Squat", 116.7, 1))
    lifted(uid, 1, ("Back Squat", 116.4, 1), ("Front Squat", 116.68, 1))
    fall, flat = (services.get_progress(uid, name) for name in ("Back Squat", "Front Squat"))
    assert entry(fall, "estimated_max_kg")["change_12_weeks_pct"] == 0
    assert entry(flat, "estimated_max_kg")["change_12_weeks"] == 0.0
    assert str(entry(flat, "estimated_max_kg")["change_12_weeks"]) == "0.0"  # no -0.0
    said = {"kg": ("-0.3 kg (0%)", "0 kg (0%)"), "lb": ("-0.7 lb (0%)", "0 lb (0%)")}[unit]
    assert f"Over 12 weeks: {said[0]}." in fall["summary"] and f"Over 12 weeks: {said[1]}." in flat["summary"]
    for summary in (fall["summary"], flat["summary"]):
        assert not re.search(r"-0(?![.\d])", summary), summary
    raw = entry(services.get_progress(uid, "Back Squat", exact=True), "estimated_max_kg")
    assert progress._change_words(raw["change_12_weeks"], raw["change_12_weeks_pct"], "estimated_max") \
        == "-0.3 kg (0%)"
    assert progress._signed(-0.26, "percent") == "0%" and progress._signed(-0.02, "estimated_max") == "0 kg"


def test_same_weeks_is_null_unless_a_moved_entry_has_a_12_week_change(uid):
    """The review's third point. same_weeks shares moved's 12 weeks, so with no moved entry (a carry, a band, help, a
    weighted hold, a lift done only above 10 reps), or none with a change over 12 weeks (a lift first logged 5 weeks
    ago), it is null and the summary says no "In the same 12 weeks". With weigh-ins and food at both ends."""
    unread = [{"exercise": "Farmer's Carry", "weight_kg": 40, "time_s": 20, "distance_m": 20},
              {"exercise": "Band Pull-Apart", "reps": 20},
              {"exercise": "Assisted Pull-Up", "weight_kg": -20, "reps": 8},
              {"exercise": "Plank", "weight_kg": 10, "time_s": 60},
              {"exercise": "Bench Press", "weight_kg": 40, "reps": 15}]
    logged(uid, 90, *unread)
    logged(uid, 2, *unread)
    lifted(uid, 35, ("Deadlift", 100, 5))
    lifted(uid, 2, ("Deadlift", 110, 5))
    both_ends(uid)
    for days_ago, kg in ((0, 80), (84, 82)):
        weigh(uid, days_ago, kg)
    for days_ago in (1, 80):
        eat(uid, days_ago, 1800)
    for name in ("Farmer's Carry", "Band Pull-Apart", "Assisted Pull-Up", "Plank", "Bench Press", "Deadlift"):
        for exact in (True, False):
            r = services.get_progress(uid, name, exact=exact)
            assert r["lift"]["sessions"] and r["lift"]["same_weeks"] is None, (name, r["lift"])
            assert "same 12 weeks" not in r["summary"], (name, r["summary"])
        GetProgressResult.model_validate(r)  # the rounded one, as the function gives it
    assert services.get_progress(uid, "Plank")["lift"]["moved"] == []
    [moved] = services.get_progress(uid, "Deadlift")["lift"]["moved"]
    assert moved["change_12_weeks"] is None and moved["sessions_12_weeks_before"] is None
    squat = services.get_progress(uid, "Back Squat")
    assert squat["lift"]["same_weeks"] == {"days": 84, "bodyweight_change_kg": -2.0, "kcal_average": 1800,
                                           "kcal_days_logged": 2}
    assert squat["summary"].endswith(" In the same 12 weeks: body weight -2 kg since Mon 24 Aug to 80 kg now, 1,800 kcal a day on 2 days logged.")
    assert "or null when no moved entry has a change_12_weeks" in LiftDetail.model_fields["same_weeks"].description


def test_the_summary_names_the_reps_and_the_hold_by_their_basis(uid):
    """The review's fourth point: beside a weighted record of the same name, the summary names moved's reps and hold
    as sets with no added weight. The page keeps its own words (MEASURES), under a heading that already says so."""
    lifted(uid, 3, ("Plank", 0, None, 90), ("Plank", 10, None, 120), ("Pull-Up", 0, 6))
    plank = services.get_progress(uid, "Plank")["summary"]
    assert plank.startswith("Plank: longest hold 120 s at 10 kg. Best set 120 s at 10 kg on Fri 13 Nov. 1 session. ")
    assert plank.endswith(" Longest hold with no added weight: 90 s on Fri 13 Nov, 0 sessions since.")
    assert services.get_progress(uid, "Pull-Up")["summary"].endswith(
        " Most reps with no added weight: 6 on Fri 13 Nov, 0 sessions since.")
    assert [words for *_, words in progress.MEASURES] == ["Best estimated max", "Most reps", "Longest hold"]
    assert progress.SUMMARY_BEST_WORDS == {"estimated_max_kg": "Best estimated max",
                                           "reps": "Most reps with no added weight:",
                                           "time_s": "Longest hold with no added weight:"}


def test_the_every_lift_line_names_the_best_day_only_of_its_own_figure(uid):
    """The review's fifth point: ", best on" takes the day of the figure the line gives. An estimated max line takes
    its estimated max's best, not the reps' (Pull-Up); a most reps line its reps' (Chin-Up); a record line (Plank), a
    line with no figure (Dip, its sets above 10 reps with added weight) and a most reps line with no reps measure
    (Back Squat at 0 kg: not a bodyweight lift) take none."""
    lifted(uid, 20, ("Pull-Up", 10, 5), ("Chin-Up", 0, 10), ("Plank", 0, None, 90), ("Dip", 10, 12), ("Dip", 0, 8),
           ("Back Squat", 0, 12))
    lifted(uid, 5, ("Pull-Up", 0, 10), ("Chin-Up", 0, 8), ("Plank", 0, None, 60))
    lines = services.get_progress(uid)["summary"].splitlines()
    assert lines == ["Back Squat: most reps 12, 1 session.",
                     "Chin-Up: most reps 10, 2 sessions, best on Tue 27 Oct.",
                     "Dip: 1 session.",
                     "Plank: longest hold 90 s, 2 sessions.",
                     "Pull-Up: estimated max now 11.7 kg, 2 sessions, best on Tue 27 Oct."]
    rows = {r["exercise"]: r for r in services.get_progress(uid)["lifts"]}
    assert [m["measure"] for m in rows["Pull-Up"]["moved"]] == ["estimated_max_kg", "reps"]
    assert rows["Pull-Up"]["moved"][1]["best"]["date"] == ago(5).isoformat()  # the reps' day, not the line's
    assert [m["measure"] for m in rows["Dip"]["moved"]] == ["reps"] and rows["Back Squat"]["moved"] == []
    assert [m["measure"] for m in rows["Plank"]["moved"]] == ["time_s"]

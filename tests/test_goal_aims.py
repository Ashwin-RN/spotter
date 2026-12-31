"""What a goal is for (figures-phase-3, 3h): to reach a target, to hold one limit, or to stay between two. Made-up records in the
switched stores, with every figure worked out by hand from the entries above it. No network, no clock but the test's."""
import csv
import io
import json
import re
from datetime import timedelta
from fractions import Fraction
from pathlib import Path
from time import perf_counter

import pytest
from sqlalchemy import func, select

from app import charts, db, details, formatting, grades, links, mcp_schemas, pieces, services, signed_in_web, web
from app.fitness_store import PlanChange, PlanGoal, Revision
from app.models import User
from app.services import entries, goals, lifts, page_reads
from tests import signed_in
from tests.test_figures_past import clock  # noqa: F401 - fixture
from tests.test_goal_kinds import SHAPES, ask, one, problems
from tests.test_import_parts_fix_page import own, own_state, parts, pressed, staged, undo_all, yes  # noqa: F401 - fixture
from tests.test_mcp import registered_tools
from tests.test_pieces_areas import Diary, ago, diary  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SET = ago(100)  # the day the goals of the proof are set
POUNDS = {"weight_unit": "lb", "distance_unit": "mi"}


def aim(uid, by="claude", **data):
    return services.set_goal(uid, data, by)


def kept(uid) -> list[dict]:
    return ok(services.get_goals(uid)).get("limits", [])


def limit(uid) -> dict:
    [held] = kept(uid)
    return held


def row(goal_id) -> PlanGoal:
    with db.new_session() as s:
        return s.get(PlanGoal, goal_id)


def squats(diary, day, kg):
    """One session of one single: its estimated max is its weight."""
    diary.lift(day, ("Back Squat", kg, 1))
    diary.weigh(day, 80)


# kind: what the call says it is of; how a figure is logged; one inside, one past its limit; the limits; the side it gets worse to;
# the words of the limit; the target of a goal to reach; and the day after SET on which it is past. A best of 28 days is past only
# when the last good day has left them, and any other figure on the day of the entry.
PROOF = {
    "lift": ({"exercise": "Bench Press"}, lambda d, on, x: d.lift(on, ("Bench Press", x, 1)), 100, 90, (95, 105), "low",
             "95 kg", {"target_value": 110}, 28),
    "bodyweight": ({}, lambda d, on, x: d.weigh(on, x), 80, 70, (75, 85), "low", "75 kg", {"target_value": 60}, 10),
    "measurement": ({"measurement_kind": "waist"}, lambda d, on, x: d.measure(on, "waist", x), 80, 90, (75, 85), "high",
                    "85 cm", {"target_value": 70}, 10),
    "cardio_best": ({"exercise": "Outdoor Run", "distance_km": 5}, lambda d, on, x: d.cardio(on, "Outdoor Run", x, 5), 25, 28,
                    (20, 26.5), "high", "26:30", {"target_value": 20}, 28),
    "reps": ({"exercise": "Pull-Up"}, lambda d, on, x: d.lift(on, ("Pull-Up", 0, x)), 10, 6, (8, 12), "low", "8 reps",
             {"target_value": 15}, 28),
    "distance": ({"exercise": "Outdoor Run"}, lambda d, on, x: d.cardio(on, "Outdoor Run", 60, x), 10, 6, (8, 12), "low", "8 km",
                 {"distance_km": 15}, 28),
    "climb": ({"scale": "V"}, lambda d, on, x: d.climb(on, x), "V6", "V3", ("V5", "V7"), "low", "V5", {"grade": "V9"}, 28),
    "times_weight": ({"exercise": "Back Squat"}, lambda d, on, x: squats(d, on, x), 160, 120, (1.8, 2.2), "low",
                     "1.8 times body weight", {"target_value": 3}, 28),
}
NOW = {"times_weight": {160: 2.0, 120: 1.5}}  # what a logged figure makes, where that is another


def record(uid, kind, days):
    _, log, *_ = PROOF[kind]
    made = Diary(uid)
    for n, x in days:
        log(made, SET + timedelta(days=n), x)
    made.save()


# ================================================================ the proof: each kind, each aim

@pytest.mark.parametrize("what", ["hold", "between"])
@pytest.mark.parametrize("kind", PROOF)
def test_over_a_record_that_crosses_its_limit_comes_back_and_falls_silent(person, clock, kind, what):
    """The third aim, reach, is set beside each and stays where it was, with nothing of a limit in it."""
    of, _, good, bad, (low, high), side, words, target, turned = PROOF[kind]
    clock(SET)
    record(person, kind, [(0, good)])
    aimed = ok(aim(person, kind=kind, aim="reach", **of, **target, target_date=(DAY + timedelta(days=200)).isoformat()))
    assert aimed["progress"] is not None and "limit" not in aimed
    sent = {side: {"low": low, "high": high}[side]} if what == "hold" else {"low": low, "high": high}
    out = ok(aim(person, kind=kind, aim=what, **of, **sent))
    assert out["limit"]["kept"] is True and out["progress"] is None
    seen, entered = {}, {5: [], turned - 1: [], turned: [(10, bad)], 39: [(20, bad)], 40: [(40, good)]}
    if turned > 20:  # a best of 28 days: both poor days are there before the last good one is out of them
        entered = {5: [], turned - 1: [(10, bad), (20, bad)], turned: [], 39: [], 40: [(40, good)]}
    for n in (5, turned - 1, turned, 39, 40, 67, 68, 100):
        clock(SET + timedelta(days=n))
        record(person, kind, entered.get(n, []))
        answer = ok(services.get_goals(person))
        mcp_schemas.RevisedGetGoalsResult.model_validate(answer)
        [goal], [seen[n]] = answer["goals"], answer["limits"]
        assert goal["goal_id"] == aimed["id"] and not {"aim", "kept", "low", "high"} & set(goal) and goal["status"] != "reached"
    figure = lambda x: NOW.get(kind, {}).get(x, x)  # noqa: E731
    past = (SET + timedelta(days=turned)).isoformat()
    assert {n: (g["latest"], g["kept"], g["since"]) for n, g in seen.items()} == {
        5: (figure(good), True, None), turned - 1: (figure(good), True, None), turned: (figure(bad), False, past),
        39: (figure(bad), False, past), 40: (figure(good), True, None), 67: (figure(good), True, None),
        68: (figure(good), None, None), 100: (figure(good), None, None)}
    word = goals.SIDES[side].past
    assert f"{goals._first(word)} since {formatting.day(past, SET + timedelta(days=turned))}." in seen[turned]["line"]
    assert words in seen[turned]["line"] and " since " not in seen[40]["line"]
    assert "logged in the last 28 days: it was" in seen[68]["line"] and seen[68]["line"].endswith(
        f"on {formatting.day(SET + timedelta(days=40), DAY)}.")
    for g in seen.values():
        assert not re.search(r"reached|behind", json.dumps(g))
        assert (g["aim"], g.get("low"), g.get("high")) == (what, sent.get("low"), sent.get("high"))


def test_the_sentences_are_those_of_the_contract(person, diary, clock):
    clock(ago(30))
    diary.lift(ago(30), ("Bench Press", 97.5, 1))
    diary.weigh(ago(30), 80.5)
    diary.save()
    ok(aim(person, kind="lift", exercise="Bench Press", aim="hold", low=95))
    ok(aim(person, kind="bodyweight", aim="between", low=78, high=82))
    assert [g["line"] for g in kept(person)] == [
        "Bench Press must not go under 95 kg: now 97.5 kg, 2.5 kg above.",
        "Body weight must stay between 78 kg and 82 kg: now 80.5 kg, 1.5 kg under 82 kg."]
    diary.lift(ago(14), ("Bench Press", 93, 1))
    diary.weigh(ago(14), 83)
    diary.save()
    clock(DAY)
    assert [g["line"] for g in kept(person)] == [
        "Bench Press must not go under 95 kg: now 93 kg, 2 kg under. Under since Tue 15 Dec.",
        "Body weight must stay between 78 kg and 82 kg: now 83 kg, 1 kg over 82 kg. Over since Thu 3 Dec."]
    assert ok(services.get_goals(person))["summary"].startswith(
        "2 open goals with limits: Bench Press must not go under 95 kg: now 93 kg, ")


# ================================================================ one place, and a goal to reach stays as it is

def test_a_kind_added_later_takes_the_three_aims_by_itself(person, diary, monkeypatch):
    """The most weight of one set, as a throwaway kind: its row says nothing of an aim."""
    monkeypatch.setitem(goals.KINDS, "heaviest", goals.replace(
        goals.KINDS["lift"], name="heaviest", now="measurement", since={"latest": "the latest set, on {on}"},
        points=lambda g, loaded, today: [(on, float(max(x[0] for x in sets)))
                                         for _, on, sets in loaded["lifts"].sets.get(g.exercise.name, ())]))
    diary.lift(ago(3), ("Bench Press", 60, 5), ("Bench Press", 80, 1))
    diary.save()
    of = {"kind": "heaviest", "exercise": "Bench Press"}
    assert ok(ask(person, **of, target_value=100))["progress"]["latest"] == 80
    assert "send low 76.8." in aim(person, **of, aim="hold")["fix"]                              # 4 in 100 of 80 under it
    assert ok(aim(person, **of, aim="hold", low=75))["limit"]["line"] == "Bench Press must not go under 75 kg: now 80 kg, 5 kg above."
    # 80 is over 78 and never was inside since it was set: on the way there, neither kept nor broken (2, a goal is reached).
    assert ok(aim(person, **of, aim="between", low=70, high=78))["limit"]["kept"] is None


def test_a_goal_to_reach_is_to_the_letter_what_it_was(person, diary):
    for n in range(80, -1, -4):
        squats(diary, ago(n), 100 + (80 - n) / 8)
    diary.save()
    ok(ask(person, kind="lift", exercise="Back Squat", target_value=150))
    ok(ask(person, kind="bodyweight", target_value=75))
    reads = {"get_goals": lambda: services.get_goals(person), "get_progress": lambda: services.get_progress(person),
             "one lift": lambda: services.get_progress(person, "Back Squat"),
             "get_data": lambda: services.what_is_logged(person)["goals"], "charts": lambda: services.goal_charts(person)}
    before = {name: read() for name, read in reads.items()}
    assert "limits" not in before["get_goals"] and "limits" not in before["charts"]
    plain = ok(aim(person, kind="bodyweight", aim=" Reach ", target_value=75, target_date=(DAY + timedelta(days=90)).isoformat()))
    assert "already set" in plain["warnings"][0] and "aim" not in plain["goal"]                 # no aim is reach: the same goal
    ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=100))
    ok(aim(person, kind="bodyweight", aim="between", low=70, high=85))
    after = {name: read() for name, read in reads.items()}
    assert len(after["get_goals"].pop("limits")) == len(after["charts"].pop("limits")) == 2
    for name in ("how", "summary"):
        assert after["get_goals"][name].startswith(before["get_goals"][name]) and after["get_goals"][name] != before["get_goals"][name]
        after["get_goals"][name] = before["get_goals"][name]
    assert after == before


def test_its_figure_is_the_one_a_goal_of_its_kind_reads(person, diary):
    """The figure of each kind, of a goal and of a limit on the same thing, for every shape of record."""
    for n in SHAPES["forgets a third"]:
        diary.lift(ago(n), ("Bench Press", 60 + n % 7, 3), ("Pull-Up", 0, 4 + n % 5))
        squats(diary, ago(n), 100 + n % 9)
        diary.measure(ago(n), "waist", 80 + n % 4)
        diary.cardio(ago(n), "Outdoor Run", 30 + n % 3, 6)
        diary.climb(ago(n), f"V{2 + n % 3}")
    diary.save()
    for kind, (of, _, _, _, (low, high), _, _, target, _) in PROOF.items():
        goal = ok(ask(person, kind=kind, **of, **target))["progress"]
        held = ok(aim(person, kind=kind, aim="between", low=low, high=high, **of))["limit"]
        assert held["latest"] == goal.get("latest_grade", goal["latest"]), kind


def test_a_limit_reads_only_the_lifts_of_the_goals(person, diary, monkeypatch):
    for n in range(40, -1, -4):
        diary.lift(ago(n), ("Back Squat", 100, 5), ("Bench Press", 80, 5), ("Deadlift", 120, 5))
    diary.save()
    ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=90))
    asked, real = [], lifts._read
    monkeypatch.setattr(lifts, "_read", lambda s, uid, last, names, without=(): asked.append(names) or real(s, uid, last, names, without))
    limit(person)
    services.goal_charts(person)
    assert asked == [{"Back Squat"}] * 2
    asked.clear()
    with db.new_session() as s:                                      # what a day's answer reads: no goal to reach, so nothing
        assert goals.open_numbers(s, s.get(User, person), DAY) == [] and asked == []


def test_a_goal_that_is_kept_is_answered_by_its_link_and_among_the_goals(person, diary):
    def says(show):
        [result] = page_reads.answer(person, pieces.read_link(f"show={show}", DAY))["results"]
        return result["says"]
    diary.lift(ago(2), ("Back Squat", 100, 5))
    diary.save()
    kept = ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=90))["limit"]
    for show in ("goals", f"goal:{kept['goal_id']}"):
        assert kept["line"] in " ".join(says(show)), show
    ok(aim(person, kind="lift", exercise="Back Squat", target_value=140, target_date="2027-06-01"))
    both = " ".join(says("goals"))
    assert "140 kg" in both and kept["line"] in both


# ================================================================ kept, past and unknown

def test_at_the_limit_is_kept_and_a_weigh_in_under_it_is_not(person, diary):
    diary.weigh(ago(1), 75)
    diary.save()
    ok(aim(person, kind="bodyweight", aim="hold", low=75))
    assert (limit(person)["kept"], limit(person)["line"]) == (True, "Body weight must not go under 75 kg: now 75 kg, at the limit.")
    diary.weigh(ago(0), 74.94)                                       # as it was logged: no average, and no step to hide it
    diary.save()
    assert limit(person)["kept"] is False and "now 74.94 kg, " in limit(person)["line"]
    diary.weigh(ago(0), 74.8)                                        # of a day's two, the later
    diary.save()
    assert limit(person)["kept"] is False and "now 74.8 kg, 0.2 kg under. Under since Thu 17 Dec, the day it was set." in limit(
        person)["line"]


def test_a_gap_too_small_to_be_shown_is_at_the_limit(person, diary):
    diary.lift(ago(1), ("Bench Press", 90, 5))                       # 90 x (1 + 5 / 30) = 105, shown at 1 dp
    diary.save()
    ok(aim(person, kind="lift", exercise="Bench Press", aim="hold", low=105.04))
    assert limit(person)["kept"] is True and limit(person)["line"].endswith("now 105 kg, at the limit.")   # 0.04 kg under: 0
    ok(aim(person, goal_id=limit(person)["goal_id"], low=105.1))
    assert limit(person)["kept"] is False and "now 105 kg, 0.1 kg under." in limit(person)["line"]


def test_a_silence_ends_what_it_was_past_since(person, diary, clock):
    """Under in September, nothing for 2 months, under again in December: nobody knows of the days between."""
    clock(ago(100))
    diary.weigh(ago(100), 80)
    diary.save()
    ok(aim(person, kind="bodyweight", aim="hold", low=75))
    clock(ago(80))
    diary.weigh(ago(90), 70)
    diary.save()
    assert limit(person)["since"] == ago(90).isoformat()
    clock(ago(60))
    assert (limit(person)["kept"], limit(person)["since"]) == (None, None)
    clock(DAY)
    diary.weigh(ago(5), 70)
    diary.weigh(ago(2), 70)
    diary.save()
    assert (limit(person)["kept"], limit(person)["since"]) == (False, ago(5).isoformat())


def test_one_never_logged_since_it_was_set_is_unknown_and_a_start_that_was_said_is_no_entry(person):
    out = ok(aim(person, kind="measurement", measurement_kind="hips", aim="hold", high=100, start_value=95))
    assert (out["limit"]["latest"], out["limit"]["kept"]) == (None, None)
    assert out["limit"]["line"] == "Hips must not go over 100 cm. Nothing logged yet."
    none = ok(aim(person, kind="lift", exercise="Deadlift", aim="hold", low=100))["limit"]      # no first entry is asked for
    assert (none["latest"], none["kept"]) == (None, None) and none["line"].endswith("Nothing logged yet.")


def test_a_number_is_any_of_its_letters_at_both_ends(person, diary):
    diary.climb(ago(3), "5.10d", scale="YDS")
    diary.save()
    assert ok(aim(person, kind="climb", scale="yds", aim="between", low="5.9", high="5.10"))["limit"]["kept"] is True
    assert ok(aim(person, kind="climb", scale="yds", aim="between", low="5.9", high="5.10c"))["limit"]["kept"] is None  # past it: on the way
    assert ok(aim(person, kind="climb", scale="yds", aim="between", low="5.10", high="5.10"))["limit"]["line"] == (
        "Hardest climb must stay at 5.10: now 5.10d, inside.")
    for scale, grade, highest in (("Font", "7", "7C+"), ("V", "V6", "V6"), ("UIAA", "VI-", "VI-"), ("YDS", "5.10a", "5.10a")):
        assert goals._top(scale, grade) == grades.place(scale, highest), grade


def test_a_date_is_optional_and_a_day_that_is_over_is_said(person, diary, clock):
    diary.weigh(ago(1), 80)
    diary.save()
    made = ok(aim(person, kind="bodyweight", aim="hold", high=82, target_date=(DAY + timedelta(days=5)).isoformat()))
    assert made["limit"]["target_date"] == "2026-12-22"
    assert limit(person)["line"].endswith("2 kg under. It is to hold until Tue 22 Dec.")
    clock(DAY + timedelta(days=6))
    assert limit(person)["kept"] is True and limit(person)["line"].endswith("Its last day was Tue 22 Dec.")
    assert problems(aim(person, kind="bodyweight", aim="hold", high=82, target_date="2026-12-01")) == [
        ("date_not_in_future", "target_date")]


def test_in_lb_and_miles_it_is_taken_kept_and_said(person, diary):
    ok(services.update_settings(person, POUNDS, "web"))
    diary.lift(ago(2), ("Back Squat", 102.06, 1))                    # 225 lb
    diary.cardio(ago(2), "Outdoor Run", 40, 8.05)                    # 5 mi
    diary.save()
    out = ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=215))
    assert out["goal"]["low"] == 97.52 and out["limit"]["line"] == "Back Squat must not go under 215 lb: now 225 lb, 10 lb above."
    out = ok(aim(person, kind="distance", exercise="Outdoor Run", aim="between", low=4, high="7"))
    assert (out["goal"]["low"], out["goal"]["high"]) == (6.44, 11.27)
    assert out["limit"]["line"] == "Outdoor Run must stay between 4 mi and 7 mi: now 5 mi, 1 mi above 4 mi."
    asked = aim(person, kind="lift", exercise="Back Squat", aim="hold")
    assert "is at 225 lb now" in asked["message"] and re.search(r"under 216 lb, .* send low 216\.", asked["fix"])  # 4 in 100 of 225: 9


@pytest.mark.parametrize("who", SHAPES)
def test_every_limit_is_true_of_every_record(person, diary, clock, who):
    clock(ago(45))
    if who == "uses lb":
        ok(services.update_settings(person, POUNDS, "web"))
    if who == "crosses time zones":
        ok(services.update_settings(person, {"time_zone": "Pacific/Honolulu"}, "web"))
    for n in SHAPES[who]:
        diary.lift(ago(n), ("Bench Press", 100, 1), ("Pull-Up", 0, 10))
        squats(diary, ago(n), 160)
        diary.measure(ago(n), "waist", 80)
        diary.cardio(ago(n), "Outdoor Run", 50, 10)
        diary.climb(ago(n), "V6")
    if who == "imported":
        for entry in diary.rows:
            entry.logged_by = "import"
    diary.save()
    for kind, (of, _, _, _, (low, high), _, _, _, _) in PROOF.items():
        if who == "uses lb" and kind in ("lift", "bodyweight"):
            low, high = low * 2.2, high * 2.3
        if who == "uses lb" and kind == "distance":
            low, high = 5, 8
        ok(aim(person, kind=kind, aim="between", low=low, high=high, start_value={"times_weight": 2, "cardio_best": 25}.get(kind, 50), **of))
    clock(DAY)
    found = kept(person)
    assert len(found) == len(PROOF)
    late = any(n < 28 for n in SHAPES[who])
    for g in found:
        assert g["kept"] is (True if late else None), (who, g["line"])
        assert (g["latest"] is None) == (not SHAPES[who]) and g["since"] is None
        assert "None" not in g["line"] and g["line"].count("  ") == 0
    charted = services.goal_charts(person)["limits"]
    assert [bool(signed_in_web.limit(g, DAY, None, web.limit_words(g))["path"]) for g in charted] == [bool(SHAPES[who]) and g["kind"] != "climb" for g in charted]


# ================================================================ a limit is suggested, and set only on a yes

@pytest.mark.parametrize("kind, asks, send", [
    ("lift", "must not go under 96 kg", "send low 96."), ("reps", "must not go under 9 reps", "send low 9."),
    ("cardio_best", "must not go over 26 min", "send high 26."), ("distance", "must not go under 9 km", "send low 9."),
    ("climb", "must not go under V6, where they are", "send low V6."),
    ("times_weight", "must not go under 1.92 times", "send low 1.92."),
    ("measurement", "must not go under 79 cm or must not go over 81 cm", "send low 79 or high 81."),
    ("bodyweight", "must not go under 79.6 kg or must not go over 80.4 kg", "send low 79.6 or high 80.4.")])
def test_with_no_number_one_is_suggested_and_nothing_is_set(person, kind, asks, send):
    """Where they stand now less one small change: 4 in 100 of a best effort, 1 rep, a tenth of a distance, 1 cm, half in 100 of a weight
    and none for a grade. A weight and a waist can get worse both ways, so which way is asked."""
    of, _, good, *_ = PROOF[kind]
    record(person, kind, [(99, good)])
    out = aim(person, kind=kind, aim="hold", **of)
    assert out["error"] == "ask_limit" and "Nothing was set." in out["message"] and asks in out["fix"], out
    assert "Only on their yes" in out["fix"] and out["fix"].endswith(send)
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(PlanGoal)) == 0
    side, value = re.search(r"send (\w+) (\S+?)\.?(?: or|$)", out["fix"]).groups()
    assert ok(aim(person, kind=kind, aim="hold", **of, **{side: value}))["limit"]["kept"] is True   # the very words, sent back


def test_with_no_figure_none_is_suggested(person):
    out = aim(person, kind="lift", exercise="Bench Press", aim="hold")
    assert problems(out) == [("missing_field", "low")] and "no figure to suggest one from" in out["message"]


# ================================================================ a goal that is reached offers to stay there, once

def set_and_reached(uid, diary, clock, **sent):
    clock(ago(20))
    squats(diary, ago(20), 100)
    diary.climb(ago(20), "V3")
    diary.save()
    made = ok(aim(uid, target_date=(DAY + timedelta(days=60)).isoformat(), **(sent or {
        "kind": "lift", "exercise": "Back Squat", "target_value": 110})))["id"]
    clock(DAY)
    squats(diary, ago(1), 112)
    diary.climb(ago(1), "V5")
    diary.save()
    return made


def test_it_is_offered_once_and_no_read_offers_or_writes(person, diary, clock):
    made = set_and_reached(person, diary, clock)
    assert one(person)["status"] == "reached"
    was = row(made)
    for read in (lambda: services.get_goals(person, True), lambda: services.get_progress(person), lambda: services.goal_charts(person)):
        assert "offer" not in read() and "between" not in json.dumps(read()["goals"])
    assert (row(made).details, row(made).revision, row(made).updated_at) == (was.details, was.revision, was.updated_at)
    assert (was.details, was.revision) == (None, 1)
    out = ok(aim(person, goal_id=made, status="hit"))
    assert out["offer"] == ("Offer once to stay there: Back Squat between 105.6 kg and 116.4 kg. Only on their yes, set a new goal of "
                            "the same thing with aim between, low 105.6 and high 116.4.")   # 110 less 4.4, and 112 and 4.4
    mcp_schemas.RevisedSetGoalResult.model_validate(out)
    assert "offered" not in json.dumps(out) and kept(person) == []


def test_nothing_offers_it_again(person, diary, clock):
    made = set_and_reached(person, diary, clock)
    assert "offer" in ok(aim(person, goal_id=made, text="done"))                              # its figure is there: said on any change
    for change in ({"status": "hit"}, {"status": "hit"}, {"status": "open"}, {"target_value": 111}):
        assert "offer" not in ok(aim(person, goal_id=made, **change)), change
    ok(services.restore_entry(person, "goal", made, "claude", undo_edit=True))
    assert "offer" not in ok(aim(person, goal_id=made, status="hit"))


def test_an_undo_of_the_change_that_offered_does_not_offer_again(person, diary, clock):
    made = set_and_reached(person, diary, clock)
    assert "offer" in ok(aim(person, goal_id=made, status="hit"))
    ok(services.restore_entry(person, "goal", made, "claude", undo_edit=True))
    assert one(person)["status"] == "reached" and "offer" not in ok(aim(person, goal_id=made, status="hit"))


def test_it_is_offered_only_where_it_can_be_said_yes_to_and_is_not_had(person, diary, clock):
    made = set_and_reached(person, diary, clock)
    assert "offer" not in ok(aim(person, "web", goal_id=made, status="hit"))                   # the page has no answer to read
    assert row(made).details is None
    assert "offer" not in ok(aim(person, goal_id=made, status="dropped"))
    ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=100))
    assert "offer" not in ok(aim(person, goal_id=made, status="hit"))
    other = ok(ask(person, kind="lift", exercise="Back Squat", target_value=150))["id"]
    assert "offer" not in ok(aim(person, goal_id=other, target_value=140))                     # not there yet


def test_a_grade_is_offered_as_a_grade_and_the_band_holds_where_they_are(person, diary, clock):
    made = set_and_reached(person, diary, clock, kind="climb", scale="V", grade="V4")
    offer = ok(aim(person, goal_id=made, status="hit"))["offer"]
    assert "Hardest climb between V4 and V5." in offer and offer.endswith("low V4 and high V5.")
    assert ok(aim(person, kind="climb", scale="V", aim="between", low="V4", high="V5"))["limit"]["kept"] is True


# ================================================================ what is refused

@pytest.mark.parametrize("sent, wrong", [
    ({"aim": "keep", "low": 95}, [("invalid_field", "aim"), ("invalid_field", "low")]),
    ({"aim": 5}, [("invalid_field", "aim")]),
    ({"low": 95}, [("invalid_field", "low")]),
    ({"aim": "reach", "low": 95, "high": 99}, [("invalid_field", "low"), ("invalid_field", "high")]),
    ({"aim": "hold", "high": 95}, [("invalid_field", "high")]),
    ({"aim": "hold", "low": 95, "high": 99}, [("invalid_field", "high")]),
    ({"aim": "hold", "low": 0}, [("invalid_field", "low")]),
    ({"aim": "hold", "low": "heavy"}, [("invalid_field", "low")]),
    ({"aim": "hold", "low": 95, "target_value": 99}, [("invalid_field", "target_value")]),
    ({"aim": "hold", "target_value": 99}, [("invalid_field", "target_value")]),
    ({"aim": "between"}, [("missing_field", "low"), ("missing_field", "high")]),
    ({"aim": "between", "low": 95}, [("missing_field", "high")]),
    ({"aim": "between", "low": 99, "high": 95}, [("invalid_field", "low")]),
    ({"aim": "hold", "low": 95, "status": "hit"}, [("invalid_field", "status")])])
def test_what_is_refused_and_every_problem_at_once(person, diary, sent, wrong):
    diary.lift(ago(2), ("Bench Press", 100, 1))
    diary.save()
    late = {} if sent.get("aim") in ("hold", "between") else {"target_value": 120, "target_date": "2027-03-01"}
    assert problems(aim(person, kind="lift", exercise="Bench Press", **{**late, **sent})) == wrong


@pytest.mark.parametrize("kind, sent, wrong", [
    ("climb", {"low": "red"}, [("invalid_field", "low")]), ("climb", {"grade": "V5"}, [("invalid_field", "grade")]),
    ("climb", {"scale": "gym"}, [("invalid_field", "scale")]), ("climb", {"scale": None, "low": "V5"}, [("missing_field", "scale")]),
    ("distance", {"distance_km": 5}, [("invalid_field", "distance_km")]), ("cardio_best", {"high": 4000}, [("invalid_field", "high")]),
    ("cardio_best", {"low": 20}, [("invalid_field", "low")]), ("reps", {"low": 7.5}, [("invalid_field", "low")]),
    ("bodyweight", {"low": 70, "high": 80}, [("invalid_field", "high")])])
def test_a_limit_is_checked_as_the_kinds_target_is(person, kind, sent, wrong):
    of, _, good, *_ = PROOF[kind]
    record(person, kind, [(99, good)])
    assert problems(aim(person, kind=kind, aim="hold", **{**of, **sent})) == wrong


# ================================================================ changed, undone, closed, taken away

def held_squat(uid, diary, **sent):
    diary.lift(ago(2), ("Back Squat", 100, 1))
    diary.save()
    return ok(aim(uid, kind="lift", exercise="Back Squat", **(sent or {"aim": "hold", "low": 95})))["id"]


def test_a_limit_changes_is_undone_and_each_change_has_its_day(person, diary, clock):
    made = held_squat(person, diary, aim="between", low=90, high=110)
    clock(DAY + timedelta(days=1))
    out = ok(aim(person, goal_id=made, revision=1, high=105))
    assert (out["limit"]["low"], out["limit"]["high"], out["goal"]["revision"]) == (90, 105, 2)
    assert problems(aim(person, goal_id=made, revision=1, high=104)) == [("stale_revision", None)]
    assert ok(aim(person, goal_id=made, high=105, aim="between"))["goal"]["revision"] == 2       # as it was: nothing is kept
    back = ok(services.restore_entry(person, "goal", made, "claude", undo_edit=True))
    assert (back["before"]["high"], back["entry"]["high"], back["entry"]["aim"]) == (105, 110, "between")
    assert "details" not in back["entry"] and limit(person)["high"] == 110
    with db.new_session() as s:
        assert [(c.field, c.old, c.new, c.on_date.isoformat()) for c in s.scalars(select(PlanChange).order_by(PlanChange.id))] == [
            ("high", "110", "105", "2026-12-18"), ("high", "105", "110", "2026-12-18")]


@pytest.mark.parametrize("sent, wrong", [
    ({"aim": "between"}, ("cannot_change_kind", "aim")), ({"aim": "reach"}, ("cannot_change_kind", "aim")),
    ({"high": 110}, ("invalid_field", "high")), ({"target_value": 120}, ("invalid_field", "target_value")),
    ({"status": "hit"}, ("invalid_field", "status")), ({}, ("nothing_to_change", None)),
    ({"exercise": "Deadlift", "low": 90}, ("cannot_change_kind", "exercise"))])
def test_what_an_edit_can_not_do(person, diary, sent, wrong):
    made = held_squat(person, diary)
    assert problems(aim(person, goal_id=made, **sent)) == [wrong] and limit(person)["low"] == 95


def test_a_goal_to_reach_takes_no_limit_and_no_other_aim(person, diary):
    diary.lift(ago(2), ("Back Squat", 100, 1))
    diary.save()
    made = ok(ask(person, kind="lift", exercise="Back Squat", target_value=120))["id"]
    assert problems(aim(person, goal_id=made, aim="hold")) == [("cannot_change_kind", "aim")]
    assert problems(aim(person, goal_id=made, low=90)) == [("invalid_field", "low")]


def test_a_climbs_scale_said_again_is_the_same_and_another_is_refused(person, diary):
    diary.climb(ago(2), "V6")
    diary.save()
    made = ok(aim(person, kind="climb", scale="V", aim="hold", low="V5"))["id"]
    assert ok(aim(person, goal_id=made, scale="v scale", low="V4"))["goal"]["low"] == "V4"
    assert problems(aim(person, goal_id=made, scale="Font")) == [("cannot_change_kind", "scale")]
    assert problems(aim(person, goal_id=made, grade="V4")) == [("invalid_field", "grade")]


def test_closed_it_keeps_its_words_and_opens_again(person, diary, clock):
    made = held_squat(person, diary)
    out = ok(aim(person, goal_id=made, status="dropped"))
    assert "limit" not in out and out["progress"] is None and kept(person) == []
    [closed] = ok(services.get_goals(person, True))["closed"]
    assert (closed["label"], closed["status"]) == ("Back Squat must not go under 95 kg", "dropped")
    mcp_schemas.RevisedGetGoalsResult.model_validate(ok(services.get_goals(person, True)))
    assert ok(aim(person, goal_id=made, status="open"))["limit"]["low"] == 95
    clock(DAY + timedelta(days=3))
    with db.new_session() as s:                                      # and on an earlier day it is no goal to reach either
        stood = goals.as_they_stood(s, s.get(User, person), DAY, today=DAY + timedelta(days=3), history=lifts.history(s, person, DAY))
    assert stood == ([], [])


def test_the_same_one_twice_is_one_and_another_on_the_same_thing_is_said(person, diary):
    made = held_squat(person, diary)
    again = ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=95))
    assert again["id"] == made and "already set" in again["warnings"][0]
    other = ok(aim(person, kind="lift", exercise="Back Squat", aim="hold", low=90))
    assert other["id"] != made and "Back Squat must not go under 95 kg (open)" in other["warnings"][0]
    assert ok(ask(person, kind="lift", exercise="Back Squat", target_value=120))["warnings"] == []  # a target beside a limit is no double


def test_the_export_has_the_aim_with_what_was_said_of_the_goal(person, diary):
    """In the one file that has a goal's details, whichever of the two that is (export.DETAILED), after its own columns."""
    before = {name: text.splitlines()[0] for name, text in services.export_data(person)["files"].items()}
    made = held_squat(person, diary, aim="between", low=90, high=110)
    ok(aim(person, goal_id=made, high=105))
    files = services.export_data(person)["files"]
    [name] = [name for name in ("goals.csv", "goal_metadata.csv") if files[name].splitlines()[0] != before[name]]
    [only] = csv.DictReader(io.StringIO(files[name]))
    assert files[name].startswith(before[name]) and (only["aim"], only["low"], only["high"]) == ("between", "90", "105")
    assert "between" in files["fitness_revisions.csv"] and ",high,110,105," in files["plan_changes.csv"]


def test_an_imports_undo_leaves_the_limit_and_the_exercise_it_is_of(person, parts):  # noqa: F811 - fixture
    batch = staged(person, [pressed("2026-12-10", name="Zorbo Row")], own=[own("Zorbo Row")])
    yes(person, batch)
    made = ok(aim(person, kind="lift", exercise="Zorbo Row", aim="hold", low=10))["id"]
    was = row(made)
    ok(undo_all(person, batch))
    assert own_state(person) == {"Zorbo Row": False} and (row(made).details, row(made).revision) == (was.details, 1)
    held = limit(person)
    assert held["exercise"] == "Zorbo Row" and held["latest"] is None and held["kept"] is None


def test_a_version_kept_before_it_had_one_and_a_goal_with_an_unknown_aim(person, diary):
    """An aim that no limit goes with is a name this table does not know: it is left as it is, and the goal is to reach."""
    diary.lift(ago(2), ("Back Squat", 100, 1))
    diary.save()
    made = ok(ask(person, kind="lift", exercise="Back Squat", target_value=120))["id"]
    with db.session_scope() as s:
        s.get(PlanGoal, made).details = details.dump({"aim": "later", "low": 5})
    assert one(person)["goal_id"] == made and kept(person) == [] and "aim" not in ok(services.get_entry(person, "goal", made))["entry"]
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(Revision)) == 0
    assert entries.get_entry(person, "goal", held_squat(person, diary))["entry"]["aim"] == "hold"


# ================================================================ the page

def words(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ")).strip()


def test_the_page_draws_a_line_for_each_limit_and_says_if_it_is_kept(site, clock):
    client, _, uid, _ = site
    clock(DAY)
    page = client.get(links.page("goals")).text
    assert "What are you after?" in page and 'id="goal-' not in page
    record(uid, "bodyweight", [(n, 80 - n / 25) for n in range(0, 100, 5)])
    record(uid, "climb", [(99, "V6")])
    made = [ok(aim(uid, **limits))["id"] for limits in (
        dict(kind="bodyweight", aim="hold", high=75, target_date="2027-03-01"),
        dict(kind="bodyweight", aim="between", low=74, high=78),
        dict(kind="climb", scale="V", aim="hold", low="V5"))]
    page = client.get(links.page("goals")).text
    over, between, climb = shown = [signed_in.goal(page, goal_id) for goal_id in made]
    # One dashed line with its words for each limit, and the days it is held against. A grade is not drawn.
    assert [goal["path"] and goal["path"]["words"] for goal in shown] == [["75 kg"], ["74 kg", "78 kg"], None]
    held = {g["goal_id"]: g for g in services.goal_charts(uid)["limits"]}
    assert [goal["path"]["name"] for goal in (over, between)] == [f"{goal['name']}. {said}" for goal, said in (
        (over, "Now 76.2 kg, 1.2 kg over. Over since Thu 17 Dec, the day it was set. It is to hold until Mon 1 Mar 2027."),
        (between, "Now 76.2 kg, 1.8 kg under 78 kg."))]
    assert [len(goal["path"]["reads"]) for goal in (over, between)] == [
        len(held[goal_id]["path"]["actual"]) for goal_id in made[:2]] == [5, 5]
    assert [(goal["verdict"], goal["well"]) for goal in shown] == [("Not kept", False), ("Kept", True), ("Kept", True)]
    assert [goal["small"].replace("\u00a0", " ") for goal in shown] == ["Now 76.2 kg.", "Now 76.2 kg.", "Now V6."]
    assert over["facts"] == [("Set on", "17 Dec"), ("Not kept since", "17 Dec"), ("Measured by", "the latest weigh-in"),
                             ("Most", "75 kg"), ("Until", "1 Mar")]
    assert between["facts"][-3:] == [("Least", "74 kg"), ("Most", "78 kg"), ("Until", "You close it")]
    assert climb["facts"][-2:] == [("Least", "V5"), ("Until", "You close it")]
    for goal in shown:
        assert goal["way"] is None and not re.search(r"reached|behind|target|plan line|None|projection", str(
            {part: said for part, said in goal.items() if part not in ("way", "path")}), re.I), goal
    sheet = Path(web.__file__).parent / "static" / "site" / "signed-in.css"
    known = set(re.findall(r"\.([a-z][\w-]*)", sheet.read_text(encoding="utf-8")))
    rows = [d for d in signed_in.main(page).find_all("details", "goal") if d.attrs["id"] in {f"goal-{n}" for n in made}]
    used = {name for row in rows for node in row.iter() for name in node.classes}
    assert len(rows) == 3 and used and used <= known, used - known           # no new class, so no new colour
    assert "No open goals." not in signed_in.text(signed_in.main(page))


def test_the_page_closes_one_and_can_open_it_again(site, clock):
    client, _, uid, _ = site
    clock(DAY)
    made = held_squat(uid, Diary(uid))
    [form] = signed_in.goal(client.get(links.page("goals")).text, made)["forms"]
    assert (form.pop("button"), form.pop("to"), form["status"]) == ("Close it", f"post /goals/{made}/status", "dropped")
    assert client.post(f"/goals/{made}/status", data=form, follow_redirects=False).status_code == 303
    goals_panel = signed_in.panel(client.get(links.page("goals")).text, "Your goals")
    assert not goals_panel.find_all("details", "goal") and "No open goals." in signed_in.text(goals_panel)
    [closed] = signed_in.row(goals_panel, "Closed goals").find_all("li")
    assert closed.attrs["id"] == f"goal-{made}" and "Back Squat must not go under 95 kg" in signed_in.text(closed)
    [again] = [signed_in.sends(form) for form in closed.find_all("form")]
    assert (again.pop("button"), again.pop("to"), again["status"]) == ("Reopen", f"post /goals/{made}/status", "open")
    assert client.post(f"/goals/{made}/status", data=again, follow_redirects=False).status_code == 303
    assert signed_in.goal(client.get(links.page("goals")).text, made)["name"] == "Back Squat must not go under 95 kg"


def test_the_figures_of_the_chart_are_those_of_the_record(person, diary):
    diary.weigh(ago(10), 80)
    diary.weigh(ago(2), 76)
    diary.save()
    ok(aim(person, kind="bodyweight", aim="between", low=75, high=79))
    [held] = services.goal_charts(person)["limits"]
    assert held["path"] == {"first": ago(27).isoformat(), "breaks": [], "actual": [
        {"date": ago(10).isoformat(), "value": 80.0}, {"date": ago(2).isoformat(), "value": 76.0}]}
    assert held["edges"] == {"low": 75.0, "high": 79.0} and held["ends"] == {"low": "75 kg", "high": "79 kg"}
    svg = str(charts.limit_svg(held, DAY))
    band = re.search(r'<rect class="plot-band" x="[\d.]+" y="([\d.]+)" width="[\d.]+" height="([\d.]+)"', svg)
    high, low = (Fraction(y) for y in re.findall(r'<line class="goal" [^>]*y1="([\d.]+)"', svg))
    assert Fraction(band.group(1)) == high and abs(high + Fraction(band.group(2)) - low) < Fraction(1, 50)
    assert re.findall(r'<text class="goal-label"[^>]*>([^<]+)<', svg) == ["79 kg", "75 kg"]
    assert re.search(r'<polyline class="series"[^>]* points="([^"]+)"', svg).group(1).count(" ") == 1  # 2 days, and none to today
    assert held["line"] in svg and charts.limit_svg({**held, "latest": None}, DAY) == ""


# ================================================================ an assistant's function

def test_the_function_takes_it_in_200_characters_and_its_answers_are_published(http):
    tools = registered_tools(http)
    sent = tools["set_goal"]["inputSchema"]["properties"]
    added = json.dumps({name: sent[name] for name in ("aim", "low", "high")}, separators=(",", ":"))
    assert len(added) - 2 + 1 <= 200                                 # without its braces, with the comma that joins it
    assert "reach" not in tools["get_goals"]["outputSchema"]["properties"]["limits"]["description"]
    held = tools["get_goals"]["outputSchema"]["$defs"]["RevisedLimitNumbers"]["properties"]
    assert set(held) == set(mcp_schemas.RevisedLimitNumbers.model_fields) and not {"status", "plan_line", "projected_date"} & set(held)
    assert not {"limits"} & set(tools["get_goals"]["outputSchema"]["required"])
    assert not {"limit", "offer"} & set(tools["set_goal"]["outputSchema"]["required"])


def test_ten_years_of_entries_are_read_in_under_a_second(person, diary, clock):
    clock(ago(3600))
    for n in range(3650, -1, -3):
        diary.lift(ago(n), ("Back Squat", 100 - n % 11, 3))
        diary.weigh(ago(n), 80 + n % 5)
    diary.save()
    ok(aim(person, kind="times_weight", exercise="Back Squat", aim="between", low=1, high=1.4))
    clock(DAY)
    start = perf_counter()
    held = limit(person)
    assert perf_counter() - start < 1 and held["kept"] is True

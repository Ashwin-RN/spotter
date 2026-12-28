"""A goal is saved as it is said (docs/contracts/first-chat.md, the second note of 2026-12-28): with nothing logged yet, and with
no date. Made-up records in the switched stores, with every figure worked out by hand from the entries above it. No network, no
clock but the test's."""
import csv
import io
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db, details, formatting, pieces, services
from app.fitness_store import PlanGoal
from app.services import goals, page_reads
from app.weight_store import Weight
from tests.test_figures_past import clock, says  # noqa: F401 - clock is a fixture
from tests.test_goal_kinds import now, one, problems
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BY = (DAY + timedelta(days=90)).isoformat()
BENCH, RUN = {"exercise": "Bench Press"}, {"exercise": "Outdoor Run"}
# kind: the goal as it is said; how a figure of it is logged; a first figure short of the target, one past it, the way it goes,
# the start as it is said, what is left from there, and the first entry it waits for.
SAID = {
    "lift": ({**BENCH, "target_value": 140}, lambda d, on, x: d.lift(on, ("Bench Press", x, 1)), 100, 150, "up",
             "100 kg", "40 kg", "session with Bench Press"),
    "reps": ({"exercise": "Pull-Up", "target_value": 10}, lambda d, on, x: d.lift(on, ("Pull-Up", 0, x)), 4, 12, "up",
             "4 reps", "6 reps", "set of Pull-Up"),
    "cardio_best": ({**RUN, "distance_km": 5, "target_value": 25}, lambda d, on, x: d.cardio(on, "Outdoor Run", x, 5), 30, 24,
                    "down", "30:00", "5:00", "Outdoor Run session of 5 km or more"),
    "distance": ({**RUN, "distance_km": 21}, lambda d, on, x: d.cardio(on, "Outdoor Run", x * 6, x), 5, 22, "up", "5 km",
                 "16 km", "session of Outdoor Run with a distance"),
    "bodyweight": ({"target_value": 75}, lambda d, on, x: d.weigh(on, x), 82, None, "down", "82 kg", "7 kg", "weigh-in"),
    "measurement": ({"measurement_kind": "waist", "target_value": 80}, lambda d, on, x: d.measure(on, "waist", x), 90, None,
                    "down", "90 cm", "10 cm", "waist measurement"),
    "times_weight": ({**BENCH, "target_value": 1.5},
                     lambda d, on, x: (d.weigh(on, 80), d.lift(on, ("Bench Press", x * 80, 1))), 1, 2, "up",
                     "1 times body weight", "0.5 times body weight", "session with Bench Press and a weigh-in"),
}
PLAN = ("should_be_today", "ahead_by", "days_ahead", "vs_plan")
PACE = ("needed_per_week", "actual_per_week", "projected_date", "projected_range", "projection")
DATES = pytest.mark.parametrize("dated", [{"target_date": BY}, {}], ids=["by a date", "no date"])
KINDS = pytest.mark.parametrize("kind", SAID)


def say(uid, by="claude", **data):
    return services.set_goal(uid, data, by)


def weigh(uid, **data):
    return ok(say(uid, kind="bodyweight", target_value=75, **data))


def stored(goal_id) -> PlanGoal:
    with db.new_session() as s:
        return s.get(PlanGoal, goal_id)


def shows(uid, show) -> list[str]:
    return [x for r in page_reads.answer(uid, pieces.read_link(f"show={show}", DAY))["results"] for x in r["says"]]


# ---------------------------------------------------------------- nothing logged yet

@KINDS
@DATES
def test_every_kind_is_saved_with_nothing_logged_and_says_no_figure_it_does_not_know(person, kind, dated):
    data, *_, way, _, _, first = SAID[kind]
    out = ok(say(person, kind=kind, **data, **dated))
    known = None if kind in ("bodyweight", "measurement") else way
    for held in (out["goal"], out["progress"], one(person)):
        assert (held["start_value"], held["direction"], held["target_date"]) == (None, known, dated.get("target_date"))
    held = one(person)
    assert not [name for name in (*PLAN, *PACE, "latest") if held[name] is not None]
    assert held["status"] == ("not enough data" if dated else "no date")
    assert held["plan_line"] == f"No start yet: it counts from the first {first}." and held["plan_line"] in out["saved"]
    assert not out["warnings"]


@KINDS
@DATES
def test_the_first_entry_that_counts_is_the_start(person, diary, kind, dated):
    data, log, short, _, way, start, left, _ = SAID[kind]
    goal_id = ok(say(person, kind=kind, **data, **dated))["id"]
    log(diary, DAY, short)
    diary.save()
    held = one(person)
    assert (held["start_value"], held["start_date"], held["direction"], held["latest"]) == (short, DAY.isoformat(), way, short)
    if dated:
        assert (held["should_be_today"], held["vs_plan"]) == (short, "on the line")
    else:
        assert held["plan_line"].startswith(f"{start} now: {left} to go.") and held["status"] == "no date"
        assert not [name for name in (*PLAN, *PACE) if held[name] is not None]
    assert stored(goal_id).start_value == 0  # worked out at the read, never written


@pytest.mark.parametrize("kind", [kind for kind, row in SAID.items() if row[3] is not None])
@DATES
def test_a_first_entry_past_the_target_is_a_goal_reached_with_no_plan_line(person, diary, kind, dated):
    data, log, _, past, way, *_ = SAID[kind]
    ok(say(person, kind=kind, **data, **dated))
    log(diary, DAY, past)
    diary.save()
    held = one(person)
    assert (held["status"], held["direction"], held["start_value"]) == ("reached", way, past)
    assert "is reached." in held["plan_line"] and not [name for name in PLAN if held[name] is not None]
    assert goals._share(held) is None


# first weigh-in, what the person said -> the way, reached or not
@pytest.mark.parametrize("first, said, way, there", [
    (82, None, "down", False), (68, None, "up", False), (82, "down", "down", False), (68, "Up ", "up", False),
    (74, "down", "down", True), (76, "up", "up", True), (75, None, None, True), (75, "down", "down", True)])
@DATES
def test_a_body_weight_goes_the_way_that_was_said_else_from_its_first_figure(person, diary, first, said, way, there, dated):
    out = weigh(person, direction=said, **dated)
    assert out["progress"]["direction"] == (said and said.strip().lower())
    diary.weigh(DAY, first)
    diary.save()
    held = one(person)
    assert (held["direction"], held["status"] == "reached", held["start_value"]) == (way, there, first)
    assert (held["should_be_today"] is not None) == (bool(dated) and not there)


def test_a_first_figure_at_the_target_says_no_way_and_the_next_one_does(person, diary, clock):
    weigh(person)
    diary.weigh(DAY, 75)
    diary.save()
    assert one(person)["direction"] is None
    clock(DAY + timedelta(days=10))
    diary.weigh(DAY + timedelta(days=10), 78)
    diary.save()
    held = one(person)
    # Once reached, it stays so: the weigh-in of 17 December was at the target.
    assert (held["direction"], held["start_value"], held["latest"], held["status"]) == ("down", 75, 78, "reached")
    assert held["plan_line"] == "78 kg now, from 75 kg: the target of 75 kg was reached on Thu 17 Dec."


def test_the_start_stays_the_first_figure_as_more_are_logged(person, diary, clock):
    weigh(person, target_date=BY)
    clock(DAY + timedelta(days=30))
    for days, kg in ((9, 85), (20, 83), (30, 81)):
        diary.weigh(DAY + timedelta(days=days), kg)
    diary.save()
    held = one(person)
    assert (held["start_value"], held["start_date"], held["latest"]) == (85, (DAY + timedelta(days=9)).isoformat(), 81)
    # The line: 10 kg over the 81 days from the first weigh-in to the date, 21 of them gone.
    assert held["should_be_today"] == pytest.approx(85 - 10 * 21 / 81, abs=0.05)


def test_the_start_follows_an_entry_corrected_deleted_or_logged_for_an_earlier_day(person, diary, clock):
    weigh(person)
    clock(DAY + timedelta(days=5))
    first, later = diary.weigh(DAY + timedelta(days=1), 90), diary.weigh(DAY + timedelta(days=5), 84)
    diary.save()
    assert one(person)["start_value"] == 90
    ok(services.edit_entry(person, "bodyweight", first.id, {"kg": 88, "revision": 1}, "claude"))
    assert one(person)["start_value"] == 88
    with db.session_scope() as s:
        s.get(Weight, first.id).deleted_at = db.utcnow()
    assert one(person)["start_value"] == 84
    diary.weigh(ago(3), 87)  # from before the goal: where they stood on the day it was set
    diary.save()
    held = one(person)
    assert (held["start_value"], held["start_date"]) == (87, DAY.isoformat())
    with db.session_scope() as s:
        for row in s.scalars(select(Weight).where(Weight.user_id == person)):
            row.deleted_at = db.utcnow()
    held = one(person)
    assert (held["start_value"], held["direction"], held["start_date"]) == (None, None, DAY.isoformat())


def test_a_start_the_person_gives_is_still_the_start(person):
    out = weigh(person, start_value=82)
    assert (out["goal"]["start_value"], out["goal"]["direction"]) == (82, "down")
    assert "It starts from 82 kg." in out["saved"]


def test_a_climb_and_reps_at_a_weight_start_at_nothing_done(person, diary):
    ok(say(person, kind="climb", scale="V", grade="V6"))
    ok(say(person, kind="reps", exercise="Bench Press", at_weight=100, target_value=5))
    assert [g["start_value"] for g in now(person)] == [0, 0]
    diary.climb(DAY, "V4")
    diary.save()
    climb = now(person)[0]
    assert climb["status"] == "no date" and climb["plan_line"].startswith("V4 now") and "V6" in climb["plan_line"]


def test_only_what_counts_starts_it(person, diary):
    """A 3 km run says nothing of a time over 5 km, nor a lift of how many times a body weight that nobody weighed."""
    ok(say(person, kind="cardio_best", **SAID["cardio_best"][0]))
    ok(say(person, kind="times_weight", **SAID["times_weight"][0]))
    diary.cardio(DAY, "Outdoor Run", 15, 3)
    diary.lift(DAY, ("Bench Press", 100, 1))
    diary.save()
    assert [g["start_value"] for g in now(person)] == [None, None]
    diary.weigh(DAY, 80)
    diary.save()
    assert [g["start_value"] for g in now(person)] == [None, 1.25]


# ---------------------------------------------------------------- no date

def test_a_date_is_added_and_taken_away_again(person, diary):
    diary.weigh(DAY, 82)
    diary.save()
    out = weigh(person)
    assert out["saved"] == ("Saved as an aim, with no date: Body weight 75 kg. It starts from 82 kg. "
                            "It shows how far they have come.")
    dated = ok(say(person, goal_id=out["id"], revision=out["goal"]["revision"], target_date=BY))
    assert dated["saved"] == f"Now a goal, with a date: Body weight 75 kg by {formatting.day(BY, DAY)}. It starts from 82 kg."
    assert dated["progress"]["vs_plan"] == "on the line" and dated["progress"]["needed_per_week"] < 0
    text = ok(say(person, goal_id=out["id"], revision=dated["goal"]["revision"], text="for the summer"))
    assert text["goal"]["target_date"] == BY  # a field left out changes nothing
    gone = ok(say(person, goal_id=out["id"], revision=text["goal"]["revision"], target_date="None"))
    assert (gone["goal"]["target_date"], gone["progress"]["status"], gone["progress"]["start_value"]) == (None, "no date", 82)
    assert gone["saved"].startswith("Now an aim, with no date: Body weight 75 kg.")
    back = ok(services.restore_entry(person, "goal", out["id"], "claude", undo_edit=True, revision=gone["goal"]["revision"]))
    assert back["entry"]["target_date"] == BY


def test_one_with_no_date_that_is_met_is_reached(person, diary):
    diary.lift(ago(40), ("Bench Press", 100, 1))
    diary.save()
    ok(say(person, kind="lift", **SAID["lift"][0]))
    diary.lift(DAY, ("Bench Press", 141, 1))
    diary.save()
    held = one(person)
    assert (held["status"], held["plan_line"]) == ("reached", "141 kg now, from 100 kg: the target of 140 kg is reached.")
    assert held["projected_note"].startswith("Reached on")


def test_one_far_from_where_they_are_is_saved(person, diary):
    diary.lift(DAY, ("Bench Press", 40, 1))
    diary.save()
    assert "40 kg" in ok(say(person, kind="lift", exercise="Bench Press", target_value=250))["saved"]


def test_the_words_are_kept_in_one_place(person, monkeypatch):
    monkeypatch.setattr(goals, "WORDS", {"dated": "plan", "undated": "wish", "kept": "fence"})
    out = [ok(say(person, kind="bodyweight", target_value=75, target_date=BY))["saved"], weigh(person)["saved"],
           ok(say(person, kind="bodyweight", aim="hold", high=80))["saved"]]
    assert [x.split(":")[0] for x in out] == ["Saved as a plan, with a date", "Saved as a wish, with no date", "Saved as a fence"]


# ---------------------------------------------------------------- limits, the same goal again, a change

def test_a_limit_is_saved_with_nothing_logged(person):
    held = ok(say(person, kind="lift", exercise="Back Squat", aim="hold", low=100))
    assert held["limit"]["line"] == "Back Squat must not go under 100 kg. Nothing logged yet."
    assert held["goal"]["start_value"] is None and held["saved"] == "Saved as a limit: Back Squat must not go under 100 kg."
    assert ok(say(person, kind="bodyweight", aim="between", low=74, high=78))["limit"]["kept"] is None


def test_the_same_goal_again_is_the_first_one_and_another_way_is_another(person):
    first, again, other = weigh(person), weigh(person), weigh(person, direction="up")
    assert again["id"] == first["id"] and "already set" in again["warnings"][0]
    assert other["id"] != first["id"]


def test_a_change_of_target_goes_by_the_start_there_is_by_then(person, diary):
    out = weigh(person)
    changed = ok(say(person, goal_id=out["id"], revision=out["goal"]["revision"], target_value=90))
    diary.weigh(DAY, 82)
    diary.save()
    assert one(person)["direction"] == "up"
    refused = say(person, goal_id=out["id"], revision=changed["goal"]["revision"], target_value=70)
    assert problems(refused) == [("wrong_direction", "target_value")] and one(person)["target_value"] == 90


def test_a_way_that_says_nothing_new_is_let_be_and_one_that_cannot_be_is_said(person, diary):
    assert not ok(say(person, kind="lift", **SAID["lift"][0], direction="up"))["warnings"]
    assert "goes down" in ok(say(person, kind="cardio_best", **SAID["cardio_best"][0], direction="up"))["warnings"][0]
    assert problems(say(person, kind="bodyweight", target_value=75, direction="sideways")) == [("invalid_field", "direction")]
    assert problems(say(person, kind="bodyweight", target_value=75, start_value=72, direction="down")) == [
        ("wrong_direction", "target_value")]                                 # of a start they give
    diary.weigh(DAY, 72)
    diary.save()
    done = ok(say(person, kind="bodyweight", target_value=75, direction="down"))["progress"]
    assert (done["direction"], done["latest"], done["status"]) == ("down", 72, "reached")   # down to 75, and at 72 already


@pytest.mark.parametrize("data, problem", [
    ({"kind": "bodyweight", "target_value": 900}, ("invalid_field", "target_value")),
    ({"kind": "bodyweight"}, ("missing_field", "target_value")),
    ({"kind": "bodyweight", "target_value": 75, "target_date": ago(1).isoformat()}, ("date_not_in_future", "target_date")),
    ({"kind": "bodyweight", "target_value": 75, "target_date": "2040-01-01"}, ("date_too_far", "target_date")),
    ({"kind": "bodyweight", "target_value": 75, "target_date": "summer"}, ("invalid_date", "target_date")),
    ({"kind": "bodyweight", "target_value": 75, "weight_unit": "stone"}, ("invalid_unit", "weight_unit")),
    ({"kind": "cardio_best", "exercise": "Outdoor Run", "target_value": 25}, ("missing_field", "distance_km")),
    ({"kind": "lift", "target_value": 140}, ("missing_field", "exercise"))])
def test_what_cannot_be_is_still_refused_and_says_what_to_do(person, data, problem):
    out = say(person, **data)
    assert problems(out) == [problem] and (out.get("fix") or out["errors"][0]["fix"])


# ---------------------------------------------------------------- everything that reads a goal

@pytest.fixture
def mixed(person, diary):
    """An old goal with a date and a start, one of each new kind, and a limit."""
    diary.weigh(ago(20), 84)
    diary.weigh(DAY, 82)
    diary.lift(ago(3), ("Bench Press", 100, 1))
    diary.save()
    ids = [ok(say(person, **data))["id"] for data in (
        {"kind": "bodyweight", "target_value": 75, "target_date": BY}, {"kind": "lift", **SAID["lift"][0]},
        {"kind": "distance", **SAID["distance"][0]}, {"kind": "measurement", **SAID["measurement"][0], "target_date": BY},
        {"kind": "climb", "scale": "V", "grade": "V6"}, {"kind": "bodyweight", "aim": "hold", "high": 90})]
    return person, ids


def test_figures_say_each_goal_as_it_is(mixed):
    uid, (dated, lift, run, waist, climb, limit) = mixed
    assert shows(uid, f"goal:{dated}")[0].startswith("Body weight 75 kg by ")
    bench = shows(uid, f"goal:{lift}")
    assert bench[0] == "Bench Press 140 kg." and "100 kg now: 40 kg to go." in bench
    assert "Outdoor Run 21 km." in shows(uid, f"goal:{run}") and "Waist 80 cm by" in " ".join(shows(uid, f"goal:{waist}"))
    said = " ".join(shows(uid, "goals"))
    for words in ("Bench Press 140 kg", "Outdoor Run 21 km", "Waist 80 cm", "Climb V6", "must not go over 90 kg"):
        assert words in said
    for show in ("trends", "weight", "Bench Press", "progress", "body"):
        said = " ".join(says(uid, show))
        assert not re.search(r"\bNone\b(?! for)", said), show
    summary = ok(services.get_goals(uid))["summary"]
    assert "Bench Press 140 kg, no date." in summary and "None" not in summary


def test_a_goal_with_no_date_draws_how_it_stood_and_no_plan(mixed):
    uid, (_, lift, *_) = mixed
    [read, *_] = page_reads.answer(uid, pieces.read_link(f"show=goal:{lift}", DAY))["results"]
    assert "plan" not in [line["name"] if isinstance(line, dict) else line[0] for line in read.get("series") or ()]
    drawn = goals.goal_charts(uid)
    assert {g["goal_id"] for g in drawn["undated"]} == set(mixed[1][1:3]) | {mixed[1][4]}
    assert all(g["target_date"] for g in drawn["goals"])
    [bench] = [g for g in drawn["undated"] if g["goal_id"] == lift]
    assert (bench["path"]["plan"], bench["fit"], bench["line_ended"]) == ([], None, False)


def test_a_look_back_says_a_goal_as_it_stood(person, diary, clock):
    clock(ago(30))
    weigh(person, target_date=BY)
    ok(say(person, kind="lift", **SAID["lift"][0]))
    clock(DAY)
    diary.weigh(ago(10), 85)
    diary.lift(ago(10), ("Bench Press", 100, 1))
    diary.save()
    with db.new_session() as s:
        user = s.get(goals.User, person)
        before, after = (goals.as_they_stood(s, user, day, today=DAY, history=goals.lifts.history(s, person, DAY, day))[0]
                         for day in (ago(20), ago(5)))
    assert [g["start_value"] for g in before] == [None, None] and [g["start_value"] for g in after] == [85, 100]
    assert after[1]["plan_line"] == "100 kg then: 40 kg to go."


def test_the_export_holds_no_start_that_is_not_known(mixed):
    uid, (dated, lift, run, waist, *_) = mixed
    files = services.export_data(uid)["files"]
    rows = {int(r["id"]): r for r in csv.DictReader(io.StringIO(files["goals.csv"].lstrip("\ufeff")))}
    assert (rows[run]["start_value"], rows[run]["direction"], rows[run]["target_date"]) == ("", "up", "")
    assert (rows[waist]["start_value"], rows[waist]["direction"], rows[waist]["target_date"]) == ("", "", BY)
    assert float(rows[dated]["start_value"]) == 82 and float(rows[lift]["start_value"]) == 100
    assert "start_value is blank" in files["README.txt"]


def test_the_whole_way_through_the_calls_and_the_pages(site):
    client, token, uid, _ = site
    for kind, (data, *_) in SAID.items():
        for dated in ({}, {"target_date": BY}):
            said = {k: v for k, v in data.items()}
            assert "saved" in ok(call(client, token, "set_goal", kind=kind, **said, **dated))
    ok(call(client, token, "log", items=[
        {"kind": "bodyweight", "details": {"value": 82, "unit": "kg"}},
        {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight_kg": 100, "reps": 1}]}]))
    held = {(g["kind"], bool(g["target_date"])): g for g in ok(call(client, token, "get_goals"))["goals"]}
    assert held["bodyweight", False]["start_value"] == 82 and held["distance", True]["start_value"] is None
    for function, given in (("get_figures", {"show": "goals"}), ("get_figures", {"question": "how is my bench going"}),
                            ("get_figures", {"show": "trends"}), ("what_is_logged", {}), ("get_log", {}), ("whoami", {})):
        out = call(client, token, function, **given)
        assert "error" not in out, (function, out)
    for page in ("/", "/goals", "/progress", "/progress?exercise=Bench+Press"):
        assert client.get(page, follow_redirects=True).status_code == 200, page


def test_the_mark_is_in_the_goal_and_not_in_an_answer(person):
    out = weigh(person, direction="down")
    assert details.load(stored(out["id"]).details) == {goals.FIRST: "first entry", goals.WAY: "down"}
    assert not {goals.FIRST, goals.WAY} & {*out["goal"], *out["progress"]}


@pytest.mark.parametrize("word", ["run", "Running", "jog"])
def test_a_plain_word_for_an_activity_is_the_one_a_log_takes_it_for(person, word):
    """write_log takes "run" for Outdoor Run, so a goal said the same way is of the same activity."""
    out = ok(say(person, kind="cardio_best", exercise=word, distance_km=5, target_value=25))
    assert out["saved"].startswith("Saved as an aim, with no date: Outdoor Run 5 km in 25:00.")

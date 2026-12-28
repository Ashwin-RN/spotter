"""A person's weight is what the scale said: the latest weigh-in, for a goal, its start and an answer. A line of it goes through the
weigh-ins, and over more than 92 days through each week's average. A goal is reached the day the scale first shows the target, and
stays so (the owner's word, 28 December 2026). Made-up records, every figure worked out by hand from the entries above it."""
from datetime import date, timedelta

import pytest

from app import db, weight_store
from app.services import body, goals, page_reads
from tests.test_goal_kinds import one
from tests.test_goals_as_said import BY, say, weigh
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_pieces_reads import ask
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

T = date(2026, 12, 28)  # a Monday


def back(n):
    return T - timedelta(days=n)


# ================================================================ the figure, the line and the pace

def test_now_is_the_later_weigh_in_of_the_latest_day_whatever_its_age_and_not_rounded():
    assert body.latest([], T) is None
    assert body.latest([(back(1), 80), (back(1), 80.25)], T) == (back(1), 80.25)
    assert body.latest([(back(300), 91.27)], T) == (back(300), 91.27)


def test_a_day_with_two_is_one_point_of_the_line_their_average_and_a_day_with_none_is_no_point():
    held = body.line([(back(3), 81), (back(1), 80), (back(1), 80.5)], T, back(6), T)
    assert held.by == "day"
    assert held.points == [(back(3), back(3), 81, 1), (back(1), back(1), 80.25, 2)]


@pytest.mark.parametrize("days, by", [(92, "day"), (93, "week")])
def test_a_line_goes_by_the_week_only_over_more_than_92_days(days, by):
    assert body.line([(back(2), 80), (T, 79)], T, back(days - 1), T).by == by


def test_a_week_is_monday_to_sunday_the_plain_average_of_its_weigh_ins_and_a_week_with_none_is_not_there():
    # T is a Monday: back(1) to back(7) are one week, Sunday to Monday, and T begins the next.
    points = [(back(21), 84), (back(7), 82), (back(7), 81), (back(1), 80), (T, 79)]
    held = body.line(points, T, back(100), T)
    assert held.points == [(back(21), back(15), 84, 1), (back(7), back(1), 81, 3), (T, T, 79, 1)]


def test_the_pace_is_the_straight_line_through_the_days_of_6_weeks_and_needs_4_of_them():
    steady = [(back(n), 80 + 0.5 * n / 7) for n in (28, 21, 14, 7, 0)]
    found = body.pace(steady, T)
    assert found["per_week"] == pytest.approx(-0.5) and (found["from"], found["to"]) == (back(28).isoformat(), T.isoformat())
    assert (found["days"], found["weighed"]) == (28, 5)
    assert body.pace(steady[-3:], T) is None and body.pace([], T) is None
    assert body.pace([(T, 80 + n) for n in range(4)], T) is None  # 4 weigh-ins of one day are one


# ================================================================ a goal

def test_a_goal_starts_from_the_latest_weigh_in_and_no_average(person, diary):
    for n, kg in ((5, 84), (3, 83), (1, 82)):
        diary.weigh(ago(n), kg)
    diary.save()
    out = weigh(person)
    assert (out["goal"]["start_value"], out["progress"]["latest"]) == (82, 82) and "starts from 82 kg" in out["saved"]


@pytest.mark.parametrize("dated", [{"target_date": BY}, {}], ids=["by a date", "no date"])
def test_the_day_the_scale_first_shows_it_is_kept_and_the_weight_of_now_stands_beside_it(person, diary, dated):
    diary.weigh(ago(30), 80)
    diary.save()
    with_start(weigh(person, **dated)["id"], 30, 80)
    for n, kg in ((9, 75.2), (5, 74.8), (1, 75.6)):
        diary.weigh(ago(n), kg)
    diary.save()
    held = one(person)
    assert (held["status"], held["latest"]) == ("reached", 75.6)
    assert held["projected_note"] == f"Reached on {goals.formatting.day(ago(5), DAY)}: 74.8 kg."
    assert held["plan_line"] == f"75.6 kg now, from 80 kg: the target of 75 kg was reached on {goals.formatting.day(ago(5), DAY)}."
    assert held["ahead_by"] is held["vs_plan"] is held["should_be_today"] is None and not held["needed_per_week"]


@pytest.mark.parametrize("dated, line", [
    ({"target_date": BY}, "On the plan line today, at 80.25 kg."), ({}, "80.25 kg now: 5.3 kg to go.")], ids=["by a date", "no date"])
def test_a_goal_says_the_weigh_in_as_it_was_logged(person, diary, dated, line):
    diary.weigh(ago(0), 80.25)
    diary.save()
    out = weigh(person, **dated)
    assert (out["goal"]["start_value"], out["progress"]["latest"], out["progress"]["plan_line"]) == (80.25, 80.25, line)
    assert "It starts from 80.25 kg." in out["saved"]


def with_start(goal_id, n, kg):
    """The goal as if it had been set n days ago at this weight."""
    from app.fitness_store import PlanGoal
    with db.session_scope() as s:
        g = s.get(PlanGoal, goal_id)
        g.start_date, g.start_value, g.direction = ago(n), kg, "down" if kg > g.target_value else "up"


def test_a_deleted_weigh_in_takes_it_back_and_one_for_a_day_in_between_gives_it(person, diary):
    diary.weigh(ago(30), 80)
    row = diary.weigh(ago(5), 75)
    diary.weigh(ago(1), 76)
    diary.save()
    with_start(weigh(person)["id"], 30, 80)
    assert one(person)["status"] == "reached"
    with db.session_scope() as s:
        gone = s.query(weight_store.Weight).filter_by(user_id=person, kg=75).one()
        gone.deleted_at = db.utcnow()
    assert one(person)["status"] == goals.NO_DATE and row is not None
    diary.weigh(ago(3), 74.9)
    diary.save()
    assert one(person)["status"] == "reached"


def test_a_weigh_in_at_the_target_from_before_the_goal_is_not_it(person, diary):
    diary.weigh(ago(40), 74)
    diary.weigh(ago(0), 75)
    diary.weigh(ago(0), 80)
    diary.save()
    assert weigh(person)["progress"]["status"] == goals.NO_DATE


@pytest.mark.parametrize("held, target, more", [
    ([(7 * n, 84.5 - 0.3 * (15 - n)) for n in range(15, 0, -1)] + [(0, 80)], 82, {}),
    ([(7 * n, 84.5 - 0.3 * (15 - n)) for n in range(15, 0, -1)] + [(0, 80)], 82, {"direction": "up"}),
    ([(200 + 3 * n, 90) for n in range(20, -1, -1)] + [(0, 80)], 85, {})],
    ids=["weekly at 80, gain to 82", "the same, up said", "back after 200 days at 80, gain to 85"])
def test_who_wants_to_gain_from_what_the_scale_says_has_a_goal_that_goes_up(person, diary, held, target, more):
    for n, kg in held:
        diary.weigh(ago(n), round(kg, 1))
    diary.save()
    out = ok(say(person, kind="bodyweight", target_value=target, target_date=BY, **more))
    assert (out["goal"]["direction"], out["goal"]["start_value"]) == ("up", 80) and out["progress"]["status"] != "reached"


# ================================================================ what is said

def test_the_words_give_the_latest_weigh_in_its_day_and_the_change(diary):
    for n, kg in ((20, 81), (10, 80.6), (2, 80.25)):
        diary.weigh(ago(n), kg)
    diary.save()
    [weight] = page_reads.answer(diary.uid, ask(diary.uid, "weight"))["results"]
    text = " ".join(weight["says"])
    assert text.startswith("Weight 80.25 kg on ") and "the latest weigh-in: down 0.75 kg since 81 kg" in text
    assert "7-day" not in text and "average" not in text


@pytest.mark.parametrize("kind, start, then, now, by", [("waist", 90, 79.5, 81, "79.5 cm"), ("arm", 34, 36, 35.5, "36 cm"),
                                                        ("resting_hr", 64, 55, 58, "55 bpm")])
def test_a_measurement_goal_stays_reached_too(person, diary, kind, start, then, now, by):
    diary.measure(ago(0), kind, start)
    diary.save()
    target = {"waist": 80, "arm": 36, "resting_hr": 56}[kind]
    ref = ok(say(person, kind="measurement", measurement_kind=kind, target_value=target))["id"]
    from app.fitness_store import PlanGoal
    with db.session_scope() as s:
        s.get(PlanGoal, ref).start_date = ago(20)
    diary.measure(ago(9), kind, then)
    diary.measure(ago(0), kind, now)
    diary.save()
    held = one(person)
    assert (held["status"], held["latest"]) == ("reached", now)
    assert held["projected_note"] == f"Reached on {goals.formatting.day(ago(9), DAY)}: {by}."


# ================================================================ how it is going as a whole, and what a weigh-in means

def test_the_whole_gives_the_latest_weigh_in_its_day_the_weigh_ins_and_their_pace(diary):
    from app import services
    for n in (28, 21, 14, 7):
        diary.weigh(ago(n), 80 + 0.5 * n / 7)
    diary.weigh(ago(1), 80), diary.weigh(ago(1), 80.25)
    diary.save()
    out = services.get_trends(diary.uid)
    weight = out["bodyweight"]
    assert (weight["now"], weight["now_on"]) == (80.25, ago(1).isoformat())
    assert weight["series"][-1] == {"date": ago(1).isoformat(), "kg": 80.13}  # the day's 2, averaged
    assert weight["rate_window"] == {"from": ago(28).isoformat(), "to": ago(1).isoformat(), "days": 27, "weighed": 5}
    assert "Body weight 80.25 kg, the latest weigh-in, " in out["summary"]
    assert "smoothed" not in str(out) and "7-day average" not in out["summary"]


def test_a_weigh_in_with_no_goal_says_its_pace_by_the_weigh_ins_once_there_are_4_days(diary):
    from app import services
    from tests.test_replies import said
    for n in (21, 14, 7):
        diary.weigh(ago(n), 80 + 0.5 * n / 7)
    diary.save()
    log = lambda kg: (lambda: services.log_bodyweight(diary.uid, {"kg": kg}, "claude"))  # noqa: E731
    out = log(80)()
    assert out["summary"] == f"Weigh-in 80 kg on {goals.formatting.day(DAY, DAY)}."
    # 81.5, 81, 80.5 and 79.9 kg a week apart: (10.5 x -1.6 + 3.5 x -0.5) / 245 x 7 = -0.53
    assert said(diary.uid, log(79.9)) == [
        f"Your weight is moving -0.53 kg a week, by the weigh-ins on 4 days since {goals.formatting.day(ago(21), DAY)}."]

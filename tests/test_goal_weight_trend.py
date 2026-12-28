"""A goal of body weight goes by the smoothed trend that get_trends and Today show, worked out once (metrics.ewma)
(docs/contracts/first-chat.md, the third note of 2026-12-28). Made-up records, with every figure worked out by hand from the
weigh-ins above it. No network, no clock but the test's."""
from datetime import timedelta

import pytest

from app import services
from tests.test_figures_past import clock  # noqa: F401 - fixture
from tests.test_goal_kinds import one
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, switched  # noqa: F401 - fixtures

BY = (DAY + timedelta(days=90)).isoformat()
# (days ago, kg) weighed, and the trend at the last of them: each weigh-in moves it a tenth of the way.
WEIGHED = {
    "1 weigh-in is its own trend": ([(0, 82)], 82),
    "2 weigh-ins": ([(5, 82), (0, 80)], 81.8),                         # 82 - 0.2
    "none in the last 7 days": ([(30, 84), (20, 80)], 83.6),           # 84 - 0.4, as it stood at the last one
    "2 on one day are one point": ([(3, 82), (0, 79), (0, 81)], 81.8),  # the day's mean, 80
}
RECORDS = pytest.mark.parametrize("weighed, trend", WEIGHED.values(), ids=list(WEIGHED))


def logged(diary, weighed):
    for days, kg in weighed:
        diary.weigh(ago(days), kg)
    diary.save()


def shown(uid) -> float:
    return ok(services.get_trends(uid))["bodyweight"]["smoothed"]


@RECORDS
def test_a_goal_starts_from_and_stands_at_the_trend_that_get_trends_gives(person, diary, weighed, trend):
    logged(diary, weighed)
    goal = ok(services.set_goal(person, {"kind": "bodyweight", "target_value": 75, "target_date": BY}, "claude"))["goal"]
    held = one(person)
    assert (goal["start_value"], held["start_value"], held["latest"], held["direction"]) == (trend, trend, trend, "down")
    assert shown(person) == held["latest"]


@RECORDS
def test_times_body_weight_divides_by_the_same_trend(person, diary, weighed, trend):
    logged(diary, weighed)
    diary.lift(ago(0), ("Bench Press", trend, 1))
    diary.save()
    ok(services.set_goal(person, {"kind": "times_weight", "exercise": "Bench Press", "target_value": 1.5}, "claude"))
    held = one(person)
    assert held["latest"] == 1
    assert f"over a body weight of {trend:g} kg" in held["plan_line"]


def test_a_weight_to_stay_within_goes_by_the_trend(person, diary):
    logged(diary, [(5, 80), (0, 78.5)])  # the trend: 79.85
    out = ok(services.set_goal(person, {"kind": "bodyweight", "aim": "hold", "low": 79}, "claude"))
    held = ok(services.get_goals(person))["limits"][0]
    assert (held["latest"], held["kept"]) == (79.9, True), out


def test_a_goal_that_waited_starts_from_the_first_weigh_in_and_then_follows_the_trend(person, diary, clock):  # noqa: F811
    ok(services.set_goal(person, {"kind": "bodyweight", "target_value": 75}, "claude"))
    diary.weigh(DAY, 82)
    diary.save()
    assert (one(person)["start_value"], one(person)["latest"]) == (82, 82)


def test_a_flat_scale_is_not_on_track_while_the_trend_still_falls(person, diary):
    """The status and the pace are worked out from the weigh-ins, not from the trend, which goes on falling for weeks."""
    for days in range(140, -1, -3):
        diary.weigh(ago(days), round(80 + max(0, 0.5 * (days - 56) / 7), 2))
    diary.save()
    ok(services.set_goal(person, {"kind": "bodyweight", "target_value": 75, "target_date": BY}, "claude"))
    held = one(person)
    assert held["latest"] > 80 and held["status"] != "on track"

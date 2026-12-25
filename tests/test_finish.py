"""The day a goal is reached (figures-phase-1.md, 1g): app/finish.py on its own, then through get_goals, get_progress,
the Goals page and its chart, which all say one working."""

import html
import math
import random
from datetime import date, timedelta

import pytest

from app import charts, db, finish, formatting, mcp_schemas, services, users, web
from app.models import Goal
from app.services import goals

from . import text_rules

D0 = date(2025, 3, 3)


def on(n: int) -> date:
    return D0 + timedelta(days=n)


def line(days, start=80.0, per_day=-0.05, wobble=0.3) -> list[tuple[date, float]]:
    """Readings on the days, on a straight line, a fixed wobble around it."""
    return [(on(d), start + per_day * d + wobble * (-1) ** i) for i, d in enumerate(days)]


def turned(points):
    return [(d, -v) for d, v in points]


# ---------------------------------------------------------------- the rule

def test_a_steady_year_gives_both_ends_around_the_true_day_and_the_middle_between_them():
    found = finish.ahead(line(range(0, 200, 2)), on(199), 65.0, True, since=D0)
    assert found.why is None and found.first <= found.middle <= found.last
    assert found.first <= on(300) <= found.last                       # 80 kg less 0.05 a day is 65 on day 300
    assert abs((found.middle - on(300)).days) <= 5
    assert found.history == 181 and found.per_day == finish.pace(line(range(0, 200, 2)), on(199), D0).per_day


@pytest.mark.parametrize("days, today, why", [
    ([], 40, "nothing"),
    ([0, 7, 14, 21, 28], 28, "few"),                                  # 5 days
    ([0, 5, 10, 15, 20, 26], 26, "few"),                              # 6 days, the first and the last 27 days apart
    ([0, 5, 10, 15, 20, 27], 27, None),                               # 6 days over 4 weeks
    (sorted([0, 9, 18, 27, 30] * 3), 30, "few"),                      # 15 entries on 5 days
    ([d for d in range(0, 60, 3)], 120, "silent"),
])
def test_a_day_takes_entries_on_6_days_over_4_weeks_and_a_record_still_going(days, today, why):
    found = finish.ahead(line(days), on(today), 77.6, True)
    assert found.why == why and (found.first is None) == (why is not None)
    assert found.middle is None or found.first


def test_a_restart_after_5_months_counts_from_the_return():
    before, back = list(range(0, 60, 2)), list(range(210, 224, 2))
    early = finish.ahead(line(before + back), on(223), 60.0, True)
    assert (early.why, early.entry_days, early.again) == ("few", 7, on(210))
    assert "Counted from" in finish.said(early, on(223)) and "started again" in finish.said(early, on(223))
    later = finish.ahead(line(before + list(range(210, 260, 2))), on(259), 65.0, True, since=D0)
    assert later.why is None and later.history == 49 and later.first and later.again == on(210)


def test_the_history_is_since_the_goal_at_least_6_weeks_and_at_most_26():
    points = line(range(0, 400, 2))
    for since, days in ((None, 42), (on(395), 42), (on(299), 100), (on(0), 182)):
        found = finish.ahead(points, on(399), 40.0, True, since=since)
        assert days - 2 <= found.history <= days, since


def test_a_falling_goal_is_a_rising_one_turned_over():
    points = [(d, v + 0.4 * math.sin(i)) for i, (d, v) in enumerate(line(range(0, 120, 3)))]
    for best in (0, 1):  # the lowest of 28 days, turned over, is the highest
        falls = finish.ahead(points, on(119), 70.0, True, best=-best)
        rises = finish.ahead(turned(points), on(119), -70.0, False, best=best)
        assert (falls.first, falls.middle, falls.last) == (rises.first, rises.middle, rises.last) != (None,) * 3
        assert falls.per_day == pytest.approx(-rises.per_day) and falls.now == pytest.approx(-rises.now)


def test_no_day_is_further_off_than_twice_the_history():
    for target in range(75, 40, -1):
        found = finish.ahead(line(range(0, 90, 2)), on(89), float(target), True)
        ends = [d for d in (found.first, found.middle, found.last) if d]
        assert all((d - on(89)).days <= 2 * found.history for d in ends), target
    assert found.why == "far" and found.middle is None and found.last is None


def test_a_flat_line_and_one_the_other_way_give_no_day():
    for per_day in (0.0, 0.05):
        found = finish.ahead(line(range(0, 90), per_day=per_day, wobble=0.0), on(89), 75.0, True)
        assert found.why == "away" and (found.first, found.middle, found.last) == (None,) * 3


def test_a_best_of_28_days_aims_at_the_best_and_has_no_last_day_before_12_weeks():
    lifts = [(on(d), 100 + 0.1 * d + (6 if i % 4 == 0 else -2)) for i, d in enumerate(range(0, 80, 3))]
    plain, best = (finish.ahead(lifts, on(79), 118.0, False, best=b, since=D0) for b in (False, True))
    assert best.first < plain.first and best.middle < plain.middle    # one good session reaches it
    assert best.last is None and best.first and best.middle
    for days, given in ((82, False), (85, True)):
        steady = [(on(d), 100 + 0.1 * d + (1 if i % 4 == 0 else 0)) for i, d in enumerate(range(0, days, 3))]
        assert (finish.ahead(steady, on(days - 1), 112.0, False, best=True, since=D0).last is not None) == given


def test_a_slower_last_stretch_moves_the_last_day_and_a_faster_one_the_first():
    slowed = line(range(0, 112), wobble=0.1)
    slowed = [(d, v if n < 84 else 75.8 - 0.02 * (n - 84)) for n, (d, v) in enumerate(slowed)]
    found = finish.ahead(slowed, on(111), 72.0, True, since=D0)
    lately = on(111) + timedelta(days=(75.8 - 0.02 * 27 - 72) / 0.02)  # its own pace, held
    assert found.last is None or found.last >= lately - timedelta(days=5)


def status(points, today, target, by, set_on, best=False, short=0.0, small=0.4, arrives=False,
           kind="bodyweight", lately=None):
    return finish.status(finish.ahead(points, today, target, True, best=best, since=set_on), today, by, set_on, short, small,
                         kind=kind, arrives=arrives, lately=lately)


def test_status_against_the_persons_own_date():
    points = line(range(0, 100, 2))
    assert status(points, on(99), 70.0, on(300), D0) == "on track"
    assert status(points, on(99), 70.0, on(110), D0) == "behind"                       # the first day is after it
    assert status(points, on(99), 70.0, on(90), D0) == "behind"                        # the date is past
    away = line(range(0, 100, 2), per_day=0.05)
    assert status(away, on(99), 70.0, on(300), D0) == "behind"
    assert status(away, on(99), 70.0, on(300), on(80)) == "not enough data"            # set 19 days ago
    assert status(away, on(99), 70.0, on(300), on(71)) == "behind"                     # set 4 weeks ago
    # Too far off for any day: from the plan line, by more than a small change.
    assert status(points, on(99), 40.0, on(1500), D0, short=0.4) == "on track"
    assert status(points, on(99), 40.0, on(1500), D0, short=0.5) == "behind"


# Which rules make a kind of goal behind (finish.LATE): a first day after the date or a pace that does not lead there, a
# middle day late by over half the time left, and one late at all with the last 6 weeks flat or gone the other way.
@pytest.mark.parametrize("kind, never_there, far, still", [
    ("lift", True, True, True), ("cardio_best", True, True, True),
    ("bodyweight", True, True, False), ("measurement", True, False, False)])
@pytest.mark.parametrize("rule", ["never there", "far", "still"])
def test_each_kind_of_goal_goes_by_its_own_rules(kind, never_there, far, still, rule):
    points = [(d, v + 0.8 * math.sin(i / 3)) for i, (d, v) in enumerate(line(range(0, 100, 2)))]  # an unsteady pace
    today, best = on(99), -(kind in ("lift", "cardio_best"))  # the line falls, and the lowest of 28 days is the best
    found = finish.ahead(points, today, 70.0, True, best=best, since=D0)
    ahead = (found.middle - today).days
    a_little, a_lot = (today + timedelta(days=round(ahead / share)) for share in (1.4, 1.6))  # late by 0.4, by 0.6
    assert found.first < a_lot < a_little < found.middle
    word = lambda by, lately=None, set_on=D0: status(points, today, 70.0, by, set_on, best=best, kind=kind,  # noqa: E731
                                                     lately=lately)
    said = lambda yes: "behind" if yes else "on track"  # noqa: E731
    if rule == "never there":
        assert word(found.first - timedelta(days=1)) == said(never_there)
        away = line(range(0, 100, 2), per_day=0.05)
        assert status(away, today, 70.0, on(300), D0, best=best, kind=kind) == said(never_there)
        # A steady line, so the first day alone decides: the middle day is late by a few days, not by half the time left.
        steady = line(range(0, 100, 2), wobble=0.02)
        near = finish.ahead(steady, today, 70.0, True, best=best, since=D0)
        by = near.first - timedelta(days=1)
        assert (near.middle - by).days < (by - today).days / 4
        assert status(steady, today, 70.0, by, D0, best=best, kind=kind) == said(never_there)
    elif rule == "far":
        assert word(a_little) == "on track"
        assert word(a_lot) == said(far)
    else:
        for lately in (finish.FLAT, finish.AWAY):
            assert word(a_little, lately) == said(still)
            assert word(found.middle, lately) == "on track"           # not late: the last 6 weeks alone are no reason
            if still:                                                 # a goal in its first 4 weeks is never behind
                young = finish.status(found, today, a_little, on(80), 0.0, 0.4, kind=kind, arrives=False, lately=lately)
                assert young == "not enough data"
        assert word(a_little, finish.TOWARDS) == word(a_little) == "on track"


def test_every_kind_of_goal_has_its_rules():
    assert tuple(finish.LATE) == goals.WITH_EXERCISE + ("bodyweight", "measurement")
    assert set(finish.LATE) == set(goals.KINDS_NOW)


@pytest.mark.parametrize("kind, behind", [
    ("lift", True), ("cardio_best", True), ("bodyweight", True), ("measurement", False)])
def test_a_middle_day_too_far_off_to_give_counts_as_late(kind, behind):
    """The first day can still be given and is before the date; the middle is over twice the history away."""
    points = [(d, v + 0.9 * math.sin(i / 3)) for i, (d, v) in enumerate(line(range(0, 100, 2), per_day=-0.012))]
    best = kind in goals.WITH_EXERCISE
    found = finish.ahead(points, on(99), 75.0, True, best=best, since=D0)
    assert found.why == "far" and found.first and found.middle is None
    near = found.first + timedelta(days=5)
    assert status(points, on(99), 75.0, near, D0, best=best, kind=kind) == ("behind" if behind else "on track")
    # A date further off than any day is given for: the last 6 weeks decide where the kind goes by them, else the plan line.
    later = on(99) + timedelta(days=finish.TIMES_AHEAD * found.history + 30)
    word = status(points, on(99), 75.0, later, D0, best=best, kind=kind, lately=finish.FLAT)
    assert word == ("behind" if best else "on track")


def test_a_first_day_alone_that_narrows_nothing_is_not_said():
    """Back after a break of 5 months, 30 days of weigh-ins: 2.5 kg left at 0.3 kg a week, and a first day a week off."""
    today = on(250)
    before = [(d, 90 - 0.05 * n) for n, d in enumerate(on(n) for n in range(70))]
    points = before + [(on(220 + n), 81.7 - 0.3 / 7 * n + 0.5 * math.sin(n / 4)) for n in range(31)]
    found = finish.ahead(points, today, 78.0, True, since=D0)
    first, middle = (found.first - today).days, (found.middle - today).days
    assert found.last is None and 0 < first < middle / 3 and middle > 28, (first, middle)
    said = finish.said(found, today)
    assert said == ("At the pace so far no day can be given yet: it could come soon or a long way off. A steady pace over "
                    "more weeks would narrow it down.")
    assert status(points, today, 78.0, found.first - timedelta(days=1), D0) == "behind"       # the status still reads it


@pytest.mark.parametrize("first, middle, last, told", [
    (20, 60, None, True), (19, 60, None, False),         # a third of the way, and a day under it
    (0, 60, None, False), (0, 0, None, True),            # any day now: only where the line is there too
    (19, 60, 200, True),                                 # both ends say how open it is
    (67, None, None, True), (66, None, None, False)])    # no middle day: 201 days is past the furthest a day is given
def test_a_first_day_alone_is_said_from_a_third_of_the_way_to_the_middle(first, middle, last, told):
    today = on(100)
    day = lambda n: None if n is None else today + timedelta(days=n)  # noqa: E731
    found = finish.Ahead(None if middle is not None else "far", -0.05, 75.0, 50, 50, 100, 100, day(first), day(middle),
                         day(last))
    assert finish.tells_nothing(found, today) is not told
    assert ("no day can be given yet" not in finish.said(found, today)) is told


def test_a_goal_under_4_weeks_old_with_days_enough_says_why_it_has_no_status():
    found = finish.ahead(line(range(0, 100, 2)), on(99), 70.0, True, since=D0)
    why = " This goal is under 4 weeks old: too early to call it on track or behind."
    assert finish.said(found, on(99), "not enough data") == finish.said(found, on(99), "behind") + why


@pytest.mark.parametrize("days", [[90, 92, 94, 96, 98], [88, 90, 92, 94, 96, 98]])
def test_too_few_entries_are_on_track_or_too_little_and_never_behind(days):
    points = line(days)
    assert status(points, on(99), 70.0, on(300), D0, arrives=True) == "on track"
    assert status(points, on(99), 70.0, on(300), D0, arrives=False) == "not enough data"
    assert status(points, on(99), 70.0, on(98), D0, arrives=True) == "not enough data"  # a date already past
    assert status(points[:3], on(99), 70.0, on(300), D0, arrives=True) == "not enough data"  # no line


def test_every_sentence_keeps_the_text_rules():
    today = on(99)
    points = line(range(0, 100, 2))
    months = line(list(range(0, 40, 2)) + [90, 92, 94, 96, 98])
    cases = [finish.ahead(p, t, target, True, best=best) for p, t, target, best in (
        ([], today, 70.0, False), (points[:1], on(1), 70.0, False), (points[:3], on(6), 70.0, False),
        (points, on(200), 70.0, False), (months, today, 70.0, False), (points, today, 72.0, False),
        (points, today, 72.0, True), (points, today, 40.0, False), (points, today, 75.1, False),
        (line(range(0, 100), per_day=.05), today, 70.0, False))]
    assert {c.why for c in cases} == {"nothing", "silent", "few", "far", "away", None}
    for found in cases:
        for state in ("behind", "not enough data"):
            words = finish.said(found, today, state)
            assert words.endswith(".") and not text_rules.check(words, "page"), words
    assert finish.said(cases[1], on(1)) == ("Too early to give a day. It takes entries on 6 days over 4 weeks: so far there "
                                            "is 1 day.")


# ---------------------------------------------------------------- the proof, on made-up people with a fixed seed

def people(kind: str, length: int, asked: int, count: int):
    """Made-up people who mean to reach a goal on day `length`, asked on day `asked`: (their readings so far, the target,
    the day they do reach it). They keep one pace, slow down, stop for a while or change pace every few weeks."""
    r = random.Random(f"finish {kind} {length} {asked}")
    lift = kind == "lift"
    n = 0
    while n < count:
        n += 1
        sort, true, at = n % 4, [], 0.0
        pace, stop = 1.0, r.randrange(length)
        for d in range(4 * length):
            true.append(at)
            if sort == 3 and d % 28 == 0:
                pace = r.uniform(0.5, 1.5)
            step = {0: 1.0, 1: 1.5 * (1 - 0.6 * min(1, d / length)), 2: 0.0 if stop <= d < stop + 14 else 1.15, 3: pace}[sort]
            at += max(0.0, step) / length
        whole = 5.0 if not lift else 20.0
        got = [(d, 80 + whole * true[d] + r.gauss(0, 0.5 if not lift else 3.4)) for d in range(4 * length)
               if r.random() < (5 / 7 if not lift else 2 / 7)]
        there = next((d for d, v in got if v >= 80 + whole), None) if lift else \
            next((d for d, share in enumerate(true) if share >= 1), None)
        if there is not None and there > asked:
            yield sort, [(on(d), v) for d, v in got if d <= asked], 80 + whole, there


@pytest.mark.parametrize("kind, length, early, within", [
    ("weight", 61, 0.90, 0.80), ("weight", 365, 0.90, 0.80), ("lift", 61, 0.85, None), ("lift", 365, 0.85, 0.80)])
def test_the_range_holds_the_true_day_as_often_as_it_says(kind, length, early, within):
    asked, first, not_before, both, inside, steady, behind = length // 2, 0, 0, 0, 0, 0, 0
    for sort, points, target, there in people(kind, length, asked, 160):
        found = finish.ahead(points, on(asked), target, False, best=kind == "lift", since=D0)
        if found.first:
            first += 1
            not_before += found.first <= on(there)
        if found.last:
            both += 1
            inside += found.first <= on(there) <= found.last
        if sort == 0:
            steady += 1
            small = 3.6 if kind == "lift" else 0.4
            behind += finish.status(found, on(asked), on(length), D0, 0.0, small, arrives=True,
                                    kind="lift" if kind == "lift" else "bodyweight",
                                    lately=finish.lately(points, on(asked), found, False, small)) == "behind"
    assert first >= 30 and not_before / first >= early
    assert behind / steady <= (0.10 if kind == "weight" else 0.15)
    if within:
        assert both >= 10 and inside / both >= within


# ---------------------------------------------------------------- one working, wherever it is said

@pytest.fixture
def user(make_user):
    return make_user()


def day(user, offset):
    return (users.today_for(user) + timedelta(days=offset)).isoformat()


def goal(user, **data):
    r = services.set_goal(user.id, data, "claude")
    assert "error" not in r, r
    return r["goal"]


def weigh(user, days_ago, kg):
    assert "error" not in services.log_bodyweight(user.id, {"kg": round(kg, 2), "date": day(user, -days_ago)}, "claude")


def squat(user, days_ago, kg, reps=1):
    r = services.log_lifts(user.id, {"date": day(user, -days_ago), "sets": [
        {"exercise": "Back Squat", "weight_kg": kg, "reps": reps}]}, "claude")
    assert "error" not in r, r


def since(user, goal_id, days_ago, start):
    """The goal as it was set that many days ago, from that start."""
    with db.session_scope() as s:
        row = s.get(Goal, goal_id)
        row.start_date, row.start_value = date.fromisoformat(day(user, -days_ago)), start


def a_long_weight_goal(user):
    for n in range(100, -1, -2):
        weigh(user, n, 80 + 0.04 * n - 4 + 0.2 * (-1) ** (n // 2))
    g = goal(user, kind="bodyweight", target_value=74, target_date=day(user, 90))
    since(user, g["id"], 100, 80.0)
    return g["id"]


def a_long_lift_goal(user):
    for i, n in enumerate(range(100, -1, -4)):
        squat(user, n, 100 + 0.2 * (100 - n) + (0 if i % 2 else 2))
    g = goal(user, kind="lift", exercise="Back Squat", target_value=140, target_date=day(user, 120))
    since(user, g["id"], 100, 100.0)
    return g["id"]


def test_the_range_the_sentence_the_pace_and_the_status_come_from_one_working(user):
    a_long_weight_goal(user), a_long_lift_goal(user)
    today = users.today_for(user)
    listed, charted = services.get_goals(user.id)["goals"], services.goal_charts(user.id)["goals"]
    for g, c in zip(listed, charted, strict=True):
        span = g["projected_range"]
        assert set(span) == {"from", "to", "days_of_history"} and span["from"] <= g["projected_date"] <= span["to"]
        said = [formatting.day(date.fromisoformat(span[k]), today) for k in ("from", "to")]
        assert g["projected_note"] == f"At the pace of the last 14 weeks it is most likely reached between {said[0]} and {said[1]}."
        assert g["projection"]["projected_date"] == g["projected_date"] and g["projection"]["status"] == g["status"]
        assert g["actual_per_week"] == g["projection"]["slope_per_week"] == round(c["fit"]["per_day"] * 7, 2)
        drawn = charts.goal_svg(c, today)
        assert g["projected_note"] in html.unescape(drawn) and 'class="projection"' in drawn


def test_a_lifts_trend_stays_6_weeks_and_the_goals_pace_says_its_own_weeks(user):
    """A goal set 14 weeks ago, on a lift that rose for 8 weeks and has stood still for 6: the trend shows the stall."""
    for i, n in enumerate(range(98, -1, -4)):
        squat(user, n, round(100 + 1.5 * (98 - max(n, 42)) / 7 + (0.5 if i % 2 else 0), 1))
    g = goal(user, kind="lift", exercise="Back Squat", target_value=130, target_date=day(user, 98))
    before = services.get_progress(user.id, "Back Squat")
    since(user, g["id"], 98, 100.0)
    after = services.get_progress(user.id, "Back Squat")
    assert before["lift"]["trend"] == after["lift"]["trend"] and after["lift"]["trend"]["points_used"] == 11
    assert abs(after["lift"]["trend"]["slope_per_week"]) < 0.1 and "a week over 6 weeks." in after["summary"]
    [g] = after["lift"]["goals"]
    assert g["actual_per_week"] > 0.8 and g["projected_note"].startswith("At the pace of the last 14 weeks ")
    assert g["projected_note"].endswith(" It has been flat for the last 6 weeks.")


def test_what_the_last_6_weeks_did_is_said_only_where_it_is_another_story():
    def said(before, after, small=1.0, lower=False):
        """A pace a week for 20 weeks, then another for the last 6."""
        points = [(on(d), (before * min(d, 140) + after * max(0, d - 140)) / 7) for d in range(0, 183, 2)]
        points = turned(points) if lower else points
        return finish.lately(points, on(182), finish.ahead(points, on(182), -99.0 if lower else 99.0, lower, since=D0), lower,
                             small)
    for lower in (False, True):
        assert said(1.0, 0.0, lower=lower) == "It has been flat for the last 6 weeks."
        assert said(-1.0, 0.0, lower=lower) == "It has been flat for the last 6 weeks."
        assert said(1.0, -1.0, lower=lower) == "It has moved away from the target over the last 6 weeks."
        assert said(-1.0, 1.0, lower=lower) == "It has moved towards the target over the last 6 weeks."
        assert said(1.0, 1.0, lower=lower) is None and said(1.0, 3.0, lower=lower) is None   # the same way
        assert said(1.0, 0.0, small=20.0, lower=lower) is None                                # within half a small change
    assert finish.lately([], on(9), finish.ahead([], on(9), 1.0, False), False, 1.0) is None


@pytest.mark.parametrize("flat, least, most", [(0, 0, 0.05), (6, 0.7, 1)])
def test_a_stall_is_said_of_most_lifts_that_stall_and_of_few_that_rise(flat, least, most):
    """1,000 lifts up 0.6 kg a week since a goal set 26 weeks ago, a session every 3 days up to 2 days ago, 1.2 kg of
    wobble, the last weeks flat or not. 200 are too few to hold 5 in 100 to: they give 3 to 8."""
    r, told = random.Random("stall"), 0
    for _ in range(1000):
        points = [(on(d), 100 - 0.6 * max(0, (182 - d) / 7 - flat) + r.gauss(0, 1.2)) for d in range(0, 181, 3)]
        found = finish.ahead(points, on(182), 116.0, False, best=True, since=D0)
        told += finish.lately(points, on(182), found, False, 4.0) is not None
    assert least <= told / 1000 <= most


def test_reached_names_the_session_and_its_day(user):
    for n, kg in ((20, 90), (10, 101), (5, 95)):
        squat(user, n, kg)
    g = goal(user, kind="lift", exercise="Back Squat", target_value=120, target_date=day(user, 60))
    squat(user, 3, 121)
    squat(user, 1, 100)
    [g] = services.get_goals(user.id)["goals"]
    when = formatting.day(users.today_for(user) - timedelta(days=3), users.today_for(user))
    assert g["status"] == "reached" and g["projected_date"] is None and g["projected_range"] is None
    assert g["projected_note"] == f"Reached on {when}, in one session: an estimated max of 121 kg."


def test_a_goal_after_months_the_other_way_is_not_behind_in_its_first_4_weeks(user):
    for n in range(120, -1, -3):
        weigh(user, n, 80 - 0.03 * n)
    goal(user, kind="bodyweight", target_value=75, target_date=day(user, 90))
    [g] = services.get_goals(user.id)["goals"]
    assert g["status"] == "not enough data" and g["note"] == g["projected_note"]
    assert g["projected_note"] == "Too early to give a day. This goal is under 4 weeks old."
    since(user, g["goal_id"], 40, 79.0)
    [g] = services.get_goals(user.id)["goals"]
    assert g["status"] == "behind" and g["projected_note"].endswith("it is not moving towards the target.")


def test_a_measurement_once_a_week_and_a_time_over_a_distance_get_a_day(user):
    for n in range(84, -1, -7):
        r = services.log_measurement(user.id, {"kind": "waist", "value": 80 + n / 14, "date": day(user, -n)}, "claude")
        assert "error" not in r, r
    for n in range(84, -1, -6):
        r = services.log_cardio(user.id, {"exercise": "Outdoor Run", "minutes": round(28 + n / 28, 2), "distance_km": 5,
                                          "date": day(user, -n)}, "claude")
        assert "error" not in r, r
    a = goal(user, kind="measurement", measurement_kind="waist", target_value=77, target_date=day(user, 90))
    b = goal(user, kind="cardio_best", exercise="Outdoor Run", distance_km=5, target_value=27, target_date=day(user, 90))
    since(user, a["id"], 84, 86.0), since(user, b["id"], 84, 31.0)
    for g in services.get_goals(user.id)["goals"]:
        assert g["status"] == "on track" and g["projected_range"]["from"] > day(user, 0), g["label"]


def test_a_date_already_past_is_behind_and_the_sentence_still_answers(user):
    gid = a_long_weight_goal(user)
    with db.session_scope() as s:
        s.get(Goal, gid).target_date = date.fromisoformat(day(user, -3))
    [g] = services.get_goals(user.id)["goals"]
    assert g["status"] == "behind" and g["projected_range"]["from"] >= day(user, 0)


def test_the_goals_page_says_the_sentence_and_what_the_tag_means(user):
    """The cell, the status words and the chart, for a goal with a day, one too early and one reached."""
    a_long_weight_goal(user)
    [g] = services.goal_charts(user.id)["goals"]
    assert web.goal_words(g)["means"] == "At this pace the target is reached by the date."
    late = g | {"projection": g["projection"] | {"projected": 74.6}}
    assert web.goal_words(late)["means"] == "The target can still be reached by the date."
    reached = g | {"status": "reached", "projected_note": "Reached on Mon 3 Mar, in one session: an estimated max of 1 kg."}
    assert web.goal_words(reached)["means"] == reached["projected_note"]


def test_the_chart_draws_no_line_ahead_where_no_day_is_given(user):
    for n, kg in ((20, 60), (15, 62), (10, 64), (5, 66)):
        squat(user, n, kg)
    goal(user, kind="lift", exercise="Back Squat", target_value=100, target_date=day(user, 56))
    [g] = services.goal_charts(user.id)["goals"]
    drawn = charts.goal_svg(g, users.today_for(user))
    assert g["projected_range"] is None and 'class="projection"' not in drawn and g["projected_note"] in html.unescape(drawn)


def test_the_chart_of_a_body_weight_reached_draws_no_line_ahead(user):
    a_long_weight_goal(user)
    for n in range(7):
        weigh(user, n, 73 + n / 100)
    [g] = services.goal_charts(user.id)["goals"]
    assert g["status"] == "reached" and g["fit"] is not None and g["projected_range"] is None
    assert 'class="projection"' not in charts.goal_svg(g, users.today_for(user))


def test_the_new_fields_are_published_null_by_default_and_from_keeps_its_name():
    fields = mcp_schemas.GoalNumbers.model_fields
    assert all(fields[k].default is None and not fields[k].is_required() for k in ("projected_range", "projected_note"))
    span = {"from": "2026-12-18", "to": None, "days_of_history": 27}
    assert mcp_schemas.ProjectedRange(**span).model_dump(by_alias=True) == span


def test_goals_in_pounds_give_the_same_days(user, make_user):
    gid = a_long_weight_goal(user)
    [kg] = services.get_goals(user.id)["goals"]
    assert "error" not in services.update_settings(user.id, {"weight_unit": "lb"}, "web")
    [lb] = services.get_goals(user.id)["goals"]
    assert lb["goal_id"] == gid and (lb["projected_range"], lb["projected_note"], lb["status"]) == (
        kg["projected_range"], kg["projected_note"], kg["status"])

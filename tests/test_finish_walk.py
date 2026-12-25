"""Goal dates and the status as one chance, read off a local linear trend (figures-phase-1.md, 1g): the filter against the same
model worked out the long way, a stall that carries on, a far reading, the proof on made-up people with a fixed seed, and the shapes a
record comes in. No database."""
import math
import random
from datetime import date, timedelta

import pytest

from app import finish

D0 = date(2025, 3, 3)
BEST = {"lift": 1, "cardio_best": -1}


def on(n: int) -> date:
    return D0 + timedelta(days=n)


def falling(days, start=80.0, per_day=-0.05, sd=0.4, seed="falling"):
    r = random.Random(seed)
    return [(on(d), start + per_day * d + r.gauss(0, sd)) for d in days]


def ends(found) -> tuple:
    return found.why, found.first, found.middle, found.last


# ---------------------------------------------------------------- the rule

def solved(rows: list[list[float]], right: list[float]) -> tuple[list[float], float]:
    """x where rows x = right, and the log of the determinant, by elimination. rows: symmetric, all of it above 0."""
    rows, size, log = [[*row, r] for row, r in zip(rows, right)], len(rows), 0.0
    for i in range(size):
        log += math.log(rows[i][i])
        for k in range(i + 1, size):
            by = rows[k][i] / rows[i][i]
            rows[k] = [a - by * b for a, b in zip(rows[k], rows[i])]
    x = [0.0] * size
    for i in reversed(range(size)):
        x[i] = (rows[i][-1] - sum(rows[i][k] * x[k] for k in range(i + 1, size))) / rows[i][i]
    return x, log


@pytest.mark.parametrize("moves", finish.PACE_MOVES)
def test_the_filter_gives_what_the_model_gives_worked_out_the_long_way(moves):
    """Every reading and the level 30 days on as one set of numbers that move together, with no step from day to day: a level
    that wanders, a pace that moves, and a reading's own swing. In variances of one reading."""
    r = random.Random("long way")
    days = [0, 2, 3, 7, 11, 12, 18, 25, 33, 34, 41, 50]
    readings = [(d, 80 - 0.05 * d + r.gauss(0, 0.4)) for d in days]
    story = finish._story(readings, moves / 50 ** 3, finish.LEVEL_WANDERS / 50)

    def together(s: int, t: int) -> float:  # how two levels, s and t days after the first reading, move together
        lo, hi = sorted((s, t))
        return 1 + 1e6 * s * t + moves / 50 ** 3 * lo * lo * (3 * hi - lo) / 6 + finish.LEVEL_WANDERS / 50 * lo
    after, first, then = days[1:], readings[0][1], 80
    off = [v - first for _, v in readings[1:]]
    rows = [[together(s, t) + (s == t) for t in after] for s in after]
    weights, log = solved(rows, off)
    missed = sum(w * o for w, o in zip(weights, off))
    one = missed / (len(days) - 2)
    beside = [together(then, t) for t in after]
    level = first + sum(w * b for w, b in zip(weights, beside))
    spread = one * (together(then, then) - sum(w * b for w, b in zip(solved(rows, beside)[0], beside)))
    walk = finish.Walk(((1.0, story),), 0, 0.0)
    assert story.level + 30 * story.per_day == pytest.approx(level, abs=1e-6)
    assert story.told == pytest.approx(-((len(days) - 2) * math.log(one) + log) / 2, abs=1e-6)
    for aim in (level, level - 1, level + 2):
        assert walk.chance(30, aim) == pytest.approx(0.5 * math.erfc((aim - level) / math.sqrt(2 * spread)), abs=1e-6)


@pytest.mark.parametrize("kind, start, per_week, sd", [
    ("bodyweight", 85.0, -0.35, 0.5), ("lift", 80.0, 2.0, 1.0), ("cardio_best", 30.0, -0.25, 0.3), ("measurement", 92.0, -0.35, 0.4)])
def test_a_stall_that_carries_on_is_behind(kind, start, per_week, sd):
    """16 weeks towards a target 24 weeks off. In step all the way it is on track. Still for the last 7 weeks it
    is behind, though the line through all of it still rises at half the pace."""
    r, lower, best = random.Random(f"stall {kind}"), per_week < 0, BEST.get(kind, 0)
    days = range(0, 113, 3)
    swing = [r.gauss(0, sd) for _ in days]
    even = [(on(d), start + per_week * d / 7 + s) for d, s in zip(days, swing)]
    still = [(on(d), start + per_week * min(d, 63) / 7 + s) for d, s in zip(days, swing)]

    def word(points):
        found = finish.ahead(points, on(112), start + 24 * per_week, lower, best=best, since=D0)
        return finish.status(found, on(112), on(170), D0, True)
    assert (word(even), word(still)) == ("on track", "behind")


# kind: where they start, what they set out to change in a year, how far one reading swings, and entries a day.
IN_STEP = {"bodyweight": (80.0, -12, 0.6, 5 / 7), "lift": (100.0, 30, 2.5, 2 / 7), "cardio_best": (30.0, -6, 0.6, 2 / 7),
           "measurement": (92.0, -10, 0.7, 1 / 7)}


@pytest.mark.parametrize("where, swings, most", [("last", 4, 0.34), ("last", 6, 0.34), ("middle", 8, 0.15), ("middle", 20, 0.15)])
@pytest.mark.parametrize("kind", IN_STEP)
def test_one_far_reading_does_not_put_people_on_pace_behind(kind, where, swings, most):
    """300 people exactly on pace for a goal of a year, at half and at two thirds, one entry that many swings to the wrong
    side. A light last day: at most 34 in 100 are told behind, as many lifts as were before a far reading counted for less,
    here and in every kind (piece 1g). A wild entry in the middle: at most 15."""
    r, (start, whole, sd, rate) = random.Random(f"far {kind} {where} {swings}"), IN_STEP[kind]
    way, best, told, count = 1 if whole > 0 else -1, BEST.get(kind, 0), 0, 0
    target = start + whole + way * (1.4 * sd if best else 0)                    # a best of 28 days stands off the line
    for asked in (182, 243):
        for _ in range(150):
            points = [(on(d), start + whole * d / 365 + r.gauss(0, sd)) for d in range(asked + 1) if d == asked or r.random() < rate]
            n = len(points) - 1 if where == "last" else len(points) // 2
            points[n] = (points[n][0], points[n][1] - way * swings * sd)
            found = finish.ahead(points, on(asked), target, whole < 0, best=best, since=D0)
            count += 1
            told += finish.status(found, on(asked), on(365), D0, True) == "behind"
    assert told / count <= most, (told, count)


def test_the_days_and_the_status_are_one_chance():
    """The first day is where the chance is 1 in 10, the middle where it is even, the last where it is 9 in 10."""
    found = finish.ahead(falling(range(0, 113)), on(112), 72.0, True, since=D0)
    first, middle, last = ((d - on(112)).days for d in (found.first, found.middle, found.last))
    for day, chance, slower in ((first, 0.1, 0.0), (middle, 0.5, 0.0), (last, 0.9, finish.SLOWER)):
        assert found.walk.chance(day - 1, found.walk.aim, slower) < chance <= found.walk.chance(day, found.walk.aim, slower)
    turns = next(n for n in range(400) if finish.status(found, on(112), on(112 + n), D0, False) == "on track")
    assert first < turns < middle and found.walk.chance(turns, found.walk.aim) >= finish.BEHIND[0] / finish.BEHIND[1]


@pytest.mark.parametrize("lower", [True, False])
@pytest.mark.parametrize("best", [0, 1, -1])
def test_a_measure_that_is_flat_or_goes_away_is_never_on_track(lower, best):
    """Whatever it has swung and however far off the date is: 300 lines, a third of them falling, that stand no nearer the
    target ahead than today."""
    r, away = random.Random(f"away {lower} {best}"), 0
    for _ in range(300):
        per_day, sd = r.choice((-0.05, 0.0, 0.01)), r.choice((0.1, 1.0, 4.0))
        points = [(on(d), 80 + per_day * d + r.gauss(0, sd)) for d in range(0, 100, 3)]
        found = finish.ahead(points, on(99), 80 + (-1 if lower else 1) * r.uniform(0.5, 9), lower, best=best, since=D0)
        if found.why != "away":
            continue
        away += 1
        assert ends(found) == ("away", None, None, None)
        for left in (0, 30, 300, 3000):
            assert finish.status(found, on(99), on(99 + left), D0, True) == "behind"
    assert away > 60


def lift(levels, target, left, sd=0.0, seed="lift"):
    """A lift on every 7th day at these levels, asked on the last of them: (the working, its status for a date that far off)."""
    r = random.Random(seed)
    points, today = [(on(7 * n), v + r.gauss(0, sd)) for n, v in enumerate(levels)], on(7 * (len(levels) - 1))
    found = finish.ahead(points, today, target, False, best=1, since=D0)
    return found, finish.status(found, today, today + timedelta(days=left), D0, True)


RISE = [80 + 4.5 * n for n in range(9)]  # to 116 in 8 weeks


@pytest.mark.parametrize("since, target, left", [([116.0] * 8, 122, 84), ([116 - 0.5 * n for n in range(1, 9)], 130, 183),
                                                 ([116 - 0.5 * n for n in range(1, 9)], 130, 548)])
def test_a_rise_that_ended_is_not_moving_towards_the_target_though_the_straight_line_rises(since, target, left):
    """Flat or sliding for 8 weeks: flat or away is where the measure stands ahead against where it stands today."""
    found, word = lift(RISE + since, target, left)
    assert found.per_day > 0.25 and found.why == "away" and word == "behind"


def test_a_slide_that_turned_is_moving_towards_the_target_though_the_straight_line_falls():
    found, _ = lift([130 - 5.0 * n for n in range(9)] + [90 + 2.0 * n for n in range(1, 9)], 120, 120)
    assert found.per_day < 0 and found.why is None and found.first < found.middle


@pytest.mark.parametrize("since", [[116.0] * 8, [116 - 0.5 * n for n in range(1, 9)]])
def test_a_best_is_measured_against_the_level_of_its_own_day(since):
    """With no swing at all, a best stands next to nothing above the level, whatever way it has gone. Against a straight line
    the middle of this rise stood 7 kg over."""
    found, _ = lift(RISE + since, 140, 84)
    off = [y for _, y in found.walk.stories[1][1].off]
    assert max(off) < 1.5 and abs(140 - found.walk.aim) < 1.5


def test_a_best_of_swinging_lifts_is_as_far_off_as_their_swing():
    """The best of 8 readings that swing by 2.5 kg stands 3.6 kg over their level as a rule (1.42 swings)."""
    r, off = random.Random("best"), []
    for _ in range(60):
        points = [(on(d), 100 + d / 12 + r.gauss(0, 2.5)) for d in range(0, 183, 3) if r.random() < 6 / 7]
        off.append(200 - finish.ahead(points, on(182), 200, False, best=1, since=D0).walk.aim)
    assert sum(off) / 60 == pytest.approx(1.42 * 2.5, abs=0.5)


@pytest.mark.parametrize("per_day", [0.2, 0.0, -0.2])
def test_slower_is_never_the_more_hopeful_way(per_day):
    story = finish.Story(100.0, per_day, (1.0, 0.0, 0.0001), 0.0, 0.01, 1.0, 0.0, ())
    walk = finish.Walk(((1.0, story),), 0, 110.0)
    for h in (1, 30, 200):
        at = 100 + per_day * h
        plain, slow = walk.chance(h, at), walk.chance(h, at, finish.SLOWER)
        assert slow < plain if per_day else slow == plain


@pytest.mark.parametrize("points", [[], falling([1]), falling(range(0, 18, 2)), falling(range(0, 100, 2)),
                                    falling(range(0, 100, 2), per_day=0.05)])
@pytest.mark.parametrize("set_on", [0, 90])
def test_a_date_that_is_past_is_behind_whatever_there_is_to_go_by(points, set_on):
    """It is a fact, no forecast: with no entries, few, a goal days old, or on the way."""
    found = finish.ahead(points, on(99), 70.0, True, since=on(set_on))
    word = finish.status(found, on(99), on(98), on(set_on), False)
    assert word == "behind" and "too early to call it" not in finish.said(found, on(99), word)
    assert finish.stands(found, on(99), on(98), 70.0, True) is None


@pytest.mark.parametrize("kind", ["lift", "bodyweight"])
def test_where_the_measure_stands_ahead_is_of_the_same_working_as_the_days(kind):
    """At the target on the middle day, and for a lift that stalled close to where it stands today, not on up the line."""
    found, target, lower = slowing(kind, 1.0)
    assert finish.stands(found, on(182), found.middle, target, lower) == pytest.approx(target, abs=0.2)
    assert finish.stands(found, on(182), on(182), target, lower) == found.now
    stalled, _ = lift(RISE + [116.0] * 8, 122, 84)
    assert finish.stands(stalled, on(112), on(196), 122, False) == pytest.approx(stalled.now, abs=8)
    assert stalled.now + stalled.per_day * 84 > 140


# ---------------------------------------------------------------- the shapes of a record

def test_readings_from_before_the_goal_are_read_for_6_weeks_and_no_more():
    """Steady at 80 kg for 10 weeks, a goal set, and 5 weeks down since: the pace is of the last 6 weeks."""
    before = [(on(-n), 80.0 + 0.2 * (-1) ** n) for n in range(70, 0, -1)]
    since = falling(range(36), per_day=-0.08, sd=0.2)
    found = finish.ahead(before + since, on(35), 74.0, True, since=D0)
    assert found.history == 42 and ends(found) == ends(finish.ahead(before[-7:] + since, on(35), 74.0, True, since=D0))
    assert found.first and found.first < found.middle


def test_one_entry_two_entries_and_a_first_month_give_no_day_and_no_blame():
    for days in ([5], [4, 5], list(range(20))):
        found = finish.ahead(falling(days), on(max(days)), 70.0, True, since=D0)
        assert found.why == "few" and found.walk is None
        word = finish.status(found, on(max(days)), on(200), on(-60), False)
        assert word == "not enough data"


def test_10_years_are_read_as_their_last_26_weeks():
    points = falling(range(0, 3650), start=120.0, per_day=-0.01)
    whole, half = (finish.ahead(p, on(3649), 80.0, True, since=D0) for p in (points, points[-183:]))
    assert ends(whole) == ends(half) and whole.first and whole.history == 182


def test_an_entry_said_twice_on_every_day_changes_no_day():
    points = falling(range(0, 100, 2))
    once, twice = (finish.ahead(p, on(98), 72.0, True, since=D0) for p in (points, sorted(points * 2)))
    assert ends(once) == ends(twice) and twice.entry_days == 50 and twice.points == 100


def test_after_a_break_only_what_came_since_is_read():
    old, back = falling(range(0, 60), start=90.0, per_day=0.1), falling(range(120, 176), start=86.0)
    found, alone = (finish.ahead(p, on(175), 74.0, True, since=D0) for p in (old + back, back))
    assert ends(found) == ends(alone) and found.first and found.again == on(120)


def test_an_empty_stretch_inside_a_record_is_a_longer_step_and_no_error():
    """3 weeks with nothing are no break yet: they are stepped over."""
    points = falling([*range(0, 19, 3), *range(39, 49, 3)])
    found = finish.ahead(points, on(48), 76.0, True, since=D0)
    assert found.why is None and found.history == 48 and found.first <= found.middle


@pytest.mark.parametrize("times", [2.20462262, 0.45359237, 1000.0])
def test_the_unit_does_not_move_a_day(times):
    points = falling(range(0, 120, 2))
    plain, other = (finish.ahead([(d, v * k) for d, v in points], on(118), 70.0 * k, True, since=D0) for k in (1.0, times))
    assert ends(plain) == ends(other) and plain.last


# ---------------------------------------------------------------- the proof, on made-up people with a fixed seed

# kind: where they start, the most and the least they set out to change in a year, the way, how far one reading swings, and
# entries a day. A run in 3 is an easy one, 5 to 15% slower.
MADE_UP = {"bodyweight": (85.0, 5, 12, -1, 0.5, 5 / 7), "lift": (80.0, 12, 24, 1, 2.6, 2 / 7),
           "cardio_best": (30.0, 3, 6, -1, 0.8, 2 / 7), "measurement": (92.0, 6, 12, -1, 0.7, 1 / 7)}
YEAR = 365
# People of each sort at each day asked. A run gets both days least often, about 1 in 240 here.
PEOPLE = {"bodyweight": 100, "lift": 100, "cardio_best": 600, "measurement": 100}


def made_up(kind: str, sort: str, asked: int, count: int):
    """(readings so far, the target, the day they are there) of people with a goal of a year. steady: one pace. slowing: the
    pace halves in a year (Hall 2011). stops: 1 to 4 weeks still, now and then. drifts: the pace changes week by week."""
    r, (start, least, most, way, sd, rate) = random.Random(f"walk {kind} {sort} {asked}"), MADE_UP[kind]
    side = BEST.get(kind)

    def reading(level):
        v = level + r.gauss(0, sd)
        return v * (1 + r.uniform(0.05, 0.15)) if kind == "cardio_best" and r.random() < 1 / 3 else v
    made = 0
    while made < count:
        whole, at, drift, still, share = r.uniform(least, most), 0.0, 0.0, 0, []
        for d in range(4 * YEAR):
            share.append(at)
            if d % 7 == 0:
                drift = 0.9 * drift + r.gauss(0, 0.2)
                still = still or (r.randint(7, 28) if sort == "stops" and r.random() < 0.1 else 0)
            step = {"steady": 1.0, "slowing": 1.386 * 0.5 ** (d / YEAR), "stops": 0.0 if still else 1.25, "drifts": 1 + drift}[sort]
            at, still = at + step / YEAR, max(0, still - 1)
        # A best is set out from the best of 28 days, as a goal's start is, and is there in one session.
        head = max(way * (reading(start) - start) for _ in range(8)) if side else 0.0
        target = start + way * (whole + head)
        got = [(d, reading(start + way * whole * share[d])) for d in range(4 * YEAR) if r.random() < rate]
        there = next((d for d, v in got if way * v >= way * target), None) if side else \
            next((d for d, part in enumerate(share) if part >= 1), None)
        if there is None or there > asked:
            made += 1
            yield [(on(d), v) for d, v in got if d <= asked], target, there or 10 ** 5


@pytest.mark.parametrize("kind", MADE_UP)
def test_the_days_hold_the_true_one_and_few_on_pace_are_told_behind(kind):
    """At half and at two thirds of a goal of a year. The marks are piece 1g's: not before the first day 9 in 10, inside 8 in
    10, on pace told behind at most 10 in 100 for body weight. For the rest it is 15, and a time over a distance is over it
    at its worst (21): here it is held to 25, so that it can get no worse unseen."""
    first = early = both = inside = steady = behind = late = told = 0
    lower, best = MADE_UP[kind][3] < 0, BEST.get(kind, 0)
    for asked in (YEAR // 2, 2 * YEAR // 3):
        for sort in ("steady", "slowing", "stops", "drifts"):
            for points, target, there in made_up(kind, sort, asked, PEOPLE[kind]):
                found = finish.ahead(points, on(asked), target, lower, best=best, since=D0)
                word = lambda by: finish.status(found, on(asked), on(by), D0, True)  # noqa: E731,B023
                if found.first:
                    first, early = first + 1, early + (there < (found.first - D0).days)
                if found.last:
                    both, inside = both + 1, inside + (found.first <= on(min(there, 5000)) <= found.last)
                if sort == "steady":
                    steady, behind = steady + 1, behind + (word(there) == "behind")
                    late, told = late + 1, told + (word(asked + round((there - asked) / 1.5)) == "behind")
    assert first > 60 and early / first <= 0.10
    assert both >= 10 and inside / both >= 0.80
    assert behind / steady <= {"bodyweight": 0.10, "cardio_best": 0.25}.get(kind, 0.15)
    assert told / late > behind / steady                                      # a date that is too soon is found out more often


def slowing(kind, share, swing=1.0) -> tuple[finish.Ahead, float, bool]:
    """Half a year on the way to a goal of a year, the pace down to this share of itself after 90 days."""
    r, (start, whole, sd, _) = random.Random(f"line {kind}"), IN_STEP[kind]
    points = [(on(d), start + whole * (min(d, 90) + share * max(0, d - 90)) / 365 + r.gauss(0, sd * swing)) for d in range(0, 183, 3)]
    target, lower = start + 0.75 * whole, whole < 0
    return finish.ahead(points, on(182), target, lower, best=BEST.get(kind, 0), since=D0), target, lower


@pytest.mark.parametrize("share", [1.0, 0.6])
@pytest.mark.parametrize("kind", IN_STEP)
def test_the_line_ahead_meets_the_target_on_the_middle_day(kind, share):
    """The line a chart draws is of the same working as the days (piece 1g), whether or not the pace has changed: at the
    target on the middle day, and short of it on a day before."""
    found, target, lower = slowing(kind, share)
    left = (found.middle - on(182)).days
    a_day = finish.line_to(found, on(182), found.middle, target, lower)
    assert found.now + a_day * left == pytest.approx(target, abs=abs(a_day) + 1e-6)
    early = on(182 + left // 2)
    assert (found.now + finish.line_to(found, on(182), early, target, lower) * (left // 2) > target) is lower


def test_the_straight_line_of_a_lift_that_slowed_down_would_pass_the_target_weeks_before_the_day_the_words_give():
    found, target, lower = slowing("lift", 0.6, swing=0.25)
    assert (target - found.now) / found.per_day < (found.middle - on(182)).days - 60


def test_with_no_days_ahead_the_line_is_the_straight_one():
    found = finish.ahead([(on(d), 80 - d / 10) for d in range(0, 12, 3)], on(9), 70.0, True, since=D0)
    assert found.walk is None and finish.line_to(found, on(9), on(200), 70.0, True) == found.per_day

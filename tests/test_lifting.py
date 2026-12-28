"""app/lifting.py: the sums on what a person said of a set, a workout or a climb (docs/contracts/figures-phase-2.md, 2h and
2i). Every expected figure is worked out by hand. No database, no clock."""
import random
import re
from datetime import date, time, timedelta
from fractions import Fraction
from typing import NamedTuple

import pytest

from app import chance, exercises, formatting, lifting, metrics
from app.services import fields

START = date(2026, 3, 2)  # a Monday
HALF = Fraction(1, 2)


class Set(NamedTuple):
    exercise: str
    weight_kg: float | None
    reps: int | None
    time_s: int | None
    distance_m: float | None
    details: dict


class Climb(NamedTuple):
    scale: str
    grade: str
    attempts: int
    completed: bool
    details: dict


def of(kg, reps, lift="Bench Press", **details) -> Set:
    return Set(lift, kg, reps, None, None, details)


def volume(x: Set) -> float | None:
    """A set's volume, by the one rule there is of it: its lift's (fields.volume), by its share."""
    return fields._volume(x._asdict())


def day(n: int) -> date:
    return START + timedelta(days=n)


_SET = re.compile(r"(w?)(-?[\d.]+)x(\d+)([LR]?)(?:@([\d.]+))?")


def sets(text: str) -> list[Set]:
    """'w40x5 60x10@1 20x8L': a warm-up, a set with 1 rep left, a set of the left side."""
    out = []
    for word in text.split():
        warm, kg, reps, side, left = _SET.fullmatch(word).groups()
        said = {"warm_up": True} if warm else {}
        said |= {"side": {"L": "left", "R": "right"}[side]} if side else {}
        out.append(of(float(kg), int(reps), **said, **({"reps_left": float(left)} if left else {})))
    return out


# ---------------------------------------------------------------- what a set counts for

def test_a_warm_up_counts_nothing_one_side_a_half_and_silence_a_whole():
    assert [lifting.share(x) for x in sets("w60x5 60x5 60x5L 60x5R w60x5L")] == [0, 1, HALF, HALF, 0]
    assert lifting.share(of(60, 5, warm_up=False)) == 1  # said to be none
    assert lifting.share(of(60, 5, reps_left=0, rest_s=0)) == 1
    assert (lifting.counted(sets("w60x5 60x5 60x5L 60x5R")), lifting.warm_ups(sets("w60x5 w70x3 60x5"))) == (2, 2)
    assert lifting.counted([]) == 0


@pytest.mark.parametrize("pair, one_side", [(False, False), (True, False), (False, True), (True, True)])
def test_three_sets_a_side_are_the_same_said_as_3_rows_or_as_6(pair, one_side):
    whole, parts = sets("20x10 20x10 20x10"), sets("20x10L 20x10R 20x10L 20x10R 20x10L 20x10R")
    assert lifting.counted(whole) == lifting.counted(parts) == 3
    lift = next(x.name for x in exercises.MOVEMENTS if x.kind == "lift" and (x.load_type == "per_hand", x.sides == "each") == (pair, one_side))
    volumes = [sum(volume(x._replace(exercise=lift)) for x in some) for some in (whole, parts)]
    assert volumes[0] == volumes[1] == 600 * (1 + pair) * (1 + one_side)


def test_a_warm_up_has_no_volume_and_a_set_without_reps_none():
    assert volume(sets("w60x5")[0]) is None and volume(sets("60x5")[0]) == 300
    assert volume(of(20, None)) is None


# ---------------------------------------------------------------- left against right

def one_a_day(left, right, step=3, first=0):
    """A workout every few days, each with a single of each side, whose estimated max is its weight."""
    return [(day(first + step * n), [of(a, 1, side="left"), of(b, 1, side="right")])
            for n, (a, b) in enumerate(zip(left, right))]


def test_the_figure_of_a_side_is_the_middle_of_its_last_3_workouts():
    found = lifting.left_right(one_a_day([50, 32, 30, 31], [50, 28, 27, 29]), day(9))
    assert (found.left, found.right) == (lifting.Side(4, 31, None), lifting.Side(4, 28, None))
    assert (found.gap, found.same) == (Fraction(3, 31), True)  # 9.7% under the stronger
    assert found.claim is None and found.said == (4, 4)  # 8 rows of one side are 4 sets


def test_a_tenth_under_is_no_longer_about_the_same():
    assert lifting.left_right(one_a_day([30] * 3, [27] * 3), day(6))[2:4] == (Fraction(1, 10), False)


def test_the_best_set_of_a_side_is_read_and_a_set_with_no_side_is_neither():
    workouts = [(day(n), sets("20x1L 24x1L 22x1R 60x1 60x1")) for n in (0, 2, 4)]
    found = lifting.left_right(workouts, day(4))
    assert (found.left.now, found.right.now, found.said) == (24, 22, (Fraction(9, 2), Fraction(21, 2)))


def test_2_workouts_of_a_side_give_its_count_and_no_figure():
    workouts = one_a_day([30, 30, 30], [28, 28, 28])
    workouts[0] = (workouts[0][0], workouts[0][1][:1])
    found = lifting.left_right(workouts, day(6))
    assert found[:5] == (lifting.Side(3, 30, None), lifting.Side(2, None, None), None, None, None)


@pytest.mark.parametrize("workouts", [[], [(day(n), sets("60x5 60x5")) for n in range(0, 40, 2)]])
def test_with_no_side_said_there_is_no_figure_of_one(workouts):
    found = lifting.left_right(workouts, day(40))
    assert found[:5] == (lifting.Side(0, None, None), lifting.Side(0, None, None), None, None, None)
    assert found.said == (0, 2 * len(workouts))


def test_a_side_is_held_to_its_own_first_3_once_3_more_follow():
    assert lifting.left_right(one_a_day([20, 24, 22, 30, 31], [20] * 5), day(12)).left == (5, 30, None)
    assert lifting.left_right(one_a_day([20, 24, 22, 30, 31, 32], [20] * 6), day(15)).left == (6, 31, 22)


def test_the_sides_are_read_over_12_weeks_and_start_again_after_a_break():
    old, new = one_a_day([20] * 6, [40] * 6), one_a_day([30, 31, 32], [29, 29, 29], first=165)
    found = lifting.left_right(old + new, day(171))
    assert (found.left, found.right) == (lifting.Side(3, 31, None), lifting.Side(3, 29, None))
    near = lifting.left_right(one_a_day([20] * 6, [40] * 6) + one_a_day([30, 31], [29, 29], first=60), day(63))
    assert (near.left, near.said) == (lifting.Side(2, None, None), (2, 2))  # 6 weeks off, all of it in the 12
    weekly = one_a_day(range(20, 40), [20] * 20, step=7)  # 20 weeks with no break: 12 are read, and the first 3 of all
    assert lifting.left_right(weekly, day(7 * 19)).left == (12, 38, 21)


def test_a_side_is_claimed_from_10_workouts_a_side_and_only_as_the_two_figures_show():
    assert lifting.left_right(one_a_day([40] * 9, [30] * 9), day(24)).claim is None
    assert lifting.left_right(one_a_day([40] * 10, [30] * 10), day(27)).claim == 1
    assert lifting.left_right(one_a_day([30] * 10, [40] * 10), day(27)).claim == -1
    level = lifting.left_right(one_a_day([40] * 12 + [30] * 3, [30] * 15), day(42))  # they have since come level
    assert (level.same, level.claim) == (True, 0)


def test_a_lift_with_no_estimated_max_is_measured_by_what_is_asked():
    holds = [(day(n), [Set("Side Plank", 0, None, s, None, {"side": side}) for side, s in (("left", 60), ("right", 45))])
             for n in range(3)]
    assert lifting.left_right(holds, day(2)).gap is None
    assert lifting.left_right(holds, day(2), lambda x: x.time_s).gap == Fraction(1, 4)


# ---------------------------------------------------------------- reps by rest, and by the time of day

def rested(pairs, kg=60):
    """(the workout's day, a set) from (day, rest in seconds or None, reps)."""
    return [(day(n), of(kg, reps, **({} if rest is None else {"rest_s": rest}))) for n, rest, reps in pairs]


FIVE = [(0, 60, 8), (0, 60, 8), (0, 180, 10), (0, 180, 10), (3, 60, 7), (3, 60, 7), (3, 180, 9), (3, 180, 9), (6, 60, 6),
        (6, 180, 9)]


def test_reps_are_averaged_from_5_sets_on_a_side():
    found = lifting.reps_by_rest(rested([*FIVE, (0, None, 12), (3, None, 12)]))
    assert found.two == (lifting.Half(5, Fraction(47, 5)), lifting.Half(5, Fraction(36, 5)), None)
    assert (found.at, found.said, found.weight_kg) == (180, (10, 12), 60)
    short = lifting.reps_by_rest(rested(FIVE[:-1]))
    assert short.two == (lifting.Half(4, None), lifting.Half(5, Fraction(36, 5)), None)


def test_a_limit_the_person_names_tells_the_rests_apart():
    found = lifting.reps_by_rest(rested(FIVE), limit=lambda rest: rest > 180)
    assert (found.two.on, found.two.off.count, found.at) == ((0, None), 10, None)


def test_the_middle_rest_is_on_the_upper_side_and_one_rest_alone_is_one_side():
    assert lifting.reps_by_rest(rested([(0, r, 5) for r in (60, 90, 120, 120, 180)])).at == 120
    found = lifting.reps_by_rest(rested([(0, r, 5) for r in (60, 60, 60, 90)]))
    assert (found.at, found.two.on.count, found.two.off.count) == (90, 1, 3)
    alone = lifting.reps_by_rest(rested([(n, 90, 5) for n in range(6)]))
    assert (alone.at, alone.two) == (None, (lifting.Half(6, 5), lifting.Half(0, None), None))


def test_one_weight_is_compared_the_one_with_the_most_sets_and_warm_ups_are_out():
    held = rested(FIVE) + rested([(0, 60, 3)] * 9, kg=80)
    held += [(day(0), of(60, 20, rest_s=300, warm_up=True))]
    assert (lifting.reps_by_rest(held).weight_kg, lifting.reps_by_rest(held).two.on.count) == (60, 5)
    assert lifting.reps_by_rest(held, weight_kg=80).said == (9, 9)


def test_with_no_rest_said_there_are_only_counts():
    assert lifting.reps_by_rest(rested([(n, None, 8) for n in range(9)])).two == ((0, None), (0, None), None)
    assert lifting.reps_by_rest([]).said == (0, 0)


def turns(workouts, each):
    """Workouts whose sets take turns: 8 reps after 1 minute, 11 after 3."""
    return rested([(2 * n, rest, reps) for n in range(workouts) for _ in range(each) for rest, reps in ((60, 8), (180, 11))])


def test_a_workout_is_one_spell_however_its_sets_take_turns():
    assert lifting.reps_by_rest(turns(3, 5)).two.claim is None  # 15 sets a side, in 3 workouts
    assert lifting.reps_by_rest(turns(4, 5)).two.claim == 1
    assert lifting.reps_by_rest(turns(9, 1)).two.claim is None  # 9 a side
    assert lifting.reps_by_rest(turns(10, 1)).two.claim == 1


def test_sets_of_one_side_are_halves_here_too():
    held = [(on, x._replace(details={**x.details, "side": side})) for on, x in turns(5, 1) for side in ("left", "right")]
    assert lifting.reps_by_rest(held).two == (lifting.Half(5, 11), lifting.Half(5, 8), None)


def test_a_figure_by_the_time_it_began():
    late, early = [(day(n), time(18, 30), 104) for n in (0, 2, 4, 6, 8)], [(day(n), time(18), 100) for n in (1, 3, 5, 7, 9)]
    found = lifting.by_start([*late, *early, (day(10), None, 90), (day(11), time(7), None)], 4, lambda hour: hour > 18)
    assert found.two == (lifting.Half(5, 104), lifting.Half(5, 100), None) and found.said == (10, 11)
    assert lifting.by_start([*late[1:], *early], 4, lambda hour: hour > 18).two.on == (4, None)
    assert lifting.by_start([(day(0), None, 90)], 4).two == ((0, None), (0, None), None)


def test_a_time_of_day_is_claimed_from_10_a_side_over_the_least_that_matters():
    def held(n, gap):
        return [(day(i), time(19 if i % 2 else 7), 100 + gap * (i % 2)) for i in range(n)]
    late = [lifting.by_start(held(n, gap), 4, lambda hour: hour > 18).two.claim for n, gap in ((18, 9), (20, 9), (20, 4), (20, -9))]
    assert late == [None, 1, 0, -1]


def test_the_hours_workouts_begin_in_from_5_of_them():
    began = [time(18, 5), time(7), time(18, 59), None, time(19), time(18)]
    assert lifting.starts(began) == ({7: 1, 18: 3, 19: 1}, (5, 6))
    assert lifting.starts(began[:-1]) == (None, (4, 5))
    assert lifting.starts([None, None]) == (None, (0, 2)) and lifting.starts([]) == (None, (0, 0))


# ---------------------------------------------------------------- luck: records where nothing differs

def _wobbles(r, n, alike, size):
    out, at = [], r.gauss(0, size)
    for _ in range(n):
        out.append(at)
        at = alike * at + (1 - alike ** 2) ** .5 * r.gauss(0, size)
    return out


def _sides(r, alike, gap=0.0):
    held = []
    for n, body in enumerate(_wobbles(r, 24, alike, .1)):
        held.append((day(3 * n), [of(round(30 * (1 + body + r.gauss(0, .1) + gap * (side == "left")), 1), 8, side=side)
                                  for side in ("left", "right")]))
    return lifting.left_right(held, day(69)).claim


def _rests(r, alike, gap=0.0):
    held = []
    for n, body in enumerate(_wobbles(r, 12, alike, 2)):
        for _ in range(4):
            long = r.random() < .5
            held.append((day(3 * n), of(60, max(1, round(10 + body + r.gauss(0, 2) + gap * long)), rest_s=180 if long else 60)))
    return lifting.reps_by_rest(held, lambda rest: rest > 120).two.claim


def _starts(r, alike, gap=0.0):
    held = []
    for n, body in enumerate(_wobbles(r, 50, alike, 8)):
        late = r.random() < .5
        held.append((day(2 * n), time(19) if late else time(7), 100 + body + r.gauss(0, 4) + gap * late))
    return lifting.by_start(held, 4, lambda hour: hour > 18).two.claim


@pytest.mark.parametrize("made, gap", [(_sides, .3), (_rests, 4), (_starts, 15)])
def test_where_nothing_differs_at_most_8_in_100_are_claimed_and_a_true_gap_is_found(made, gap):
    """A small run of the trial kept with the build, whose 288 sorts of record are more."""
    for alike in (0, .5, .8):
        claims = [c for seed in range(100) if (c := made(random.Random(seed), alike)) is not None]
        assert len(claims) >= 90 and sum(map(bool, claims)) / len(claims) <= .08
    found = [made(random.Random(seed), .5, gap) for seed in range(100)]
    assert found.count(1) >= 75 and -1 not in found


# ---------------------------------------------------------------- inside a workout, hard sets, strength

def test_the_first_number_that_changes_is_the_one_that_goes_up():
    assert lifting.inside(sets("60x10 70x8@2 80x6@1")) == ("weight_kg", (60, 70, 80), (2, 3), (0, 3))
    assert lifting.inside(sets("60x10 60x8 60x7"))[:2] == ("reps", (10, 8, 7))
    assert lifting.inside(sets("60x5 60x5 60x5"))[:2] == ("reps", (5, 5, 5))
    holds = [Set("Plank", 0, None, s, None, {"rest_s": 60}) for s in (60, 45, 45)]
    assert lifting.inside(holds) == ("time_s", (60, 45, 45), (0, 3), (3, 3))
    assert lifting.inside(sets("60x5 70x5")) is None and lifting.inside([]) is None


WORKED = {"Bench Press": {"chest": 1, "triceps": .5}, "Row": {"lats": 1}}


def muscles(lift):
    return WORKED.get(lift, {})


def test_hard_sets_a_week_by_muscle():
    held = [(day(n), of(60, 8, **said)) for n, said in (
        (0, {"reps_left": 3}), (0, {"reps_left": 0}), (2, {"reps_left": 3.5}), (6, {}), (6, {"warm_up": True, "reps_left": 1}),
        (7, {"reps_left": 1, "side": "left"}), (7, {"reps_left": 5, "side": "right"}))]
    held += [(day(1), of(50, 8, "Row", reps_left=2)), (day(1), of(50, 8, "A lift of their own"))]
    found = lifting.hard_sets(held, muscles)
    assert found.weeks == {
        day(0): {"chest": (2, 1, 1), "triceps": (1, HALF, HALF), "lats": (1, 0, 0), None: (0, 0, 1)},
        day(7): {"chest": (HALF, HALF, 0), "triceps": (Fraction(1, 4), Fraction(1, 4), 0)}}
    assert (found.said, found.warm_ups) == ((5, 7), 1)


def test_hard_sets_with_nothing_said_are_counts_that_nobody_spoke_for():
    found = lifting.hard_sets([(day(0), of(60, 8))] * 3, muscles)
    assert found.weeks == {day(0): {"chest": (0, 0, 3), "triceps": (0, 0, Fraction(3, 2))}} and found.said == (0, 3)
    assert lifting.hard_sets([], muscles) == ({}, (0, 0), 0)


def test_the_muscles_of_the_list_itself_are_read():
    found = lifting.hard_sets([(day(0), of(60, 8, reps_left=1))], lambda lift: exercises.MUSCLES.get(lift, {}))
    assert found.weeks[day(0)]["chest"] == (1, 0, 0) and found.weeks[day(0)]["triceps"] == (HALF, 0, 0)


@pytest.mark.parametrize("text, plain, counted_in", [
    ("100x5", 116.67, None),        # nobody said
    ("100x5@0", 116.67, 116.67),    # none left: the same figure
    ("100x5@2", 116.67, 123.33),    # 100 x (1 + 7/30)
    ("100x5@3", 116.67, 126.67),
    ("100x5@3.5", 116.67, None),    # more than 3 left
    ("100x7@3", 123.33, 133.33),    # 10 in all
    ("100x8@3", 126.67, None),      # 11 in all
    ("100x5@0.5", 116.67, 118.33),
    ("100x1@0", 100, 100),          # a single with none left is its own max, as everywhere
    ("100x1@1", 100, 106.67),
])
def test_the_estimated_max_with_the_reps_left_counted_in(text, plain, counted_in):
    [x] = sets(text)
    assert (lifting.estimated_max(x), lifting.with_left(x)) == (plain, counted_in)


def test_stronger_or_closer_to_failure_from_3_workouts_at_each_end():
    """Every week the bar says more, and no rep is held back at the end: 100 x 5 with 3 left to 110 x 5 with none."""
    said = ["100x5@3", "100x5@3", "102x5@3", "104x5@2", "108x5@0", "110x5@0", "112x5@0"]
    held = [(day(7 * n), sets(text)) for n, text in enumerate(said)] + [(day(50), sets("90x5"))]
    found = lifting.strength_beside(held)
    assert found.start == (day(0), day(14), 116.67, 126.67)
    assert found.now == (day(28), day(42), 128.33, 128.33)  # the bar went up 10%, the max with what was left 1.3%
    assert found.said == (7, 8) and found.points[-1] == (day(50), 105, None)
    few = lifting.strength_beside(held[:5] + held[-1:])
    assert (few.start, few.now, few.said) == (None, None, (5, 6))


def test_strength_with_nothing_said_is_the_estimated_max_alone():
    found = lifting.strength_beside([(day(n), sets("100x5 100x4")) for n in range(8)] + [(day(9), [of(0, 12)])])
    assert found == ([(day(n), 116.67, None) for n in range(8)], None, None, (0, 8))
    assert lifting.strength_beside([]) == ([], None, None, (0, 0))


# ---------------------------------------------------------------- workouts

def test_the_pace_is_the_middle_of_the_last_12_and_says_what_fits():
    held = [(day(n), 40 + 2 * n, sets("w40x5" + " 60x5" * 10)) for n in range(5)]  # 4, 4.2, 4.4, 4.6, 4.8 minutes a set
    found = lifting.lengths([*held, (day(5), None, sets("60x5"))])
    assert (found.a_set, found.paced, found.said) == (Fraction(22, 5), 5, (5, 6))
    assert found.minutes == [(day(n), 40 + 2 * n) for n in range(5)]
    assert found.fits(44) == 10 and found.fits(22) == 5
    old = [(day(n - 50), 200, sets("60x5")) for n in range(20)]
    assert lifting.lengths(old + [(day(n), 40, sets("60x5 60x5L 60x5R")) for n in range(12)]).a_set == 20


def test_4_lengths_are_lengths_and_no_pace():
    held = [(day(n), 40, sets("60x5")) for n in range(4)]
    found = lifting.lengths([*held, (day(4), 30, []), (day(5), 30, sets("w20x5"))])  # none of their sets counts
    assert (found.a_set, found.fits(45), found.paced, len(found.minutes)) == (None, None, 4, 6)
    assert lifting.lengths([(day(0), None, sets("60x5"))]) == ([], None, 0, (0, 1))


def test_effort_times_minutes_a_week():
    def week(n, *entries):
        return [(day(7 * n + i), effort, minutes) for i, (effort, minutes) in enumerate(entries)]
    held = (week(0, (7, 60), (5, 30)) + week(1, (6, 50), (6, 50), (8, 10), (None, 45)) + week(2, (7, 60), (None, 60))
            + week(4, (0, 40)) + week(5, (7.5, 20)))
    found, enough = lifting.training_weeks(held)
    assert found == [(day(0), 570, (2, 2)), (day(7), 680, (3, 4)), (day(14), None, (1, 2)), (day(28), 0, (1, 1)),
                     (day(35), 150, (1, 1))]
    assert enough is True
    assert lifting.training_weeks(held[:-1])[1] is False


def test_a_week_nobody_spoke_of_has_no_load():
    found, enough = lifting.training_weeks([(day(7 * n), None, 40) for n in range(6)])
    assert [week.load for week in found] == [None] * 6 and enough is False
    assert lifting.training_weeks([]) == ([], False)


# ---------------------------------------------------------------- climbs

def place(scale, grade):
    return int(m[1]) if scale.casefold() == "v" and (m := re.fullmatch(r"[vV](\d+)", grade.strip())) else None


def climb(grade, attempts=1, completed=True, scale="V", **details):
    return Climb(scale, grade, attempts, completed, details)


def test_climbs_by_grade_the_hardest_first():
    held = ([climb("V3")] * 6 + [climb("v3", 3)] * 2 + [climb("V3", 2, False)] * 2 + [climb("V10", 4, False), climb("V5", 4)]
            + [climb("Red"), climb("blue"), climb("6a", scale="Font")])
    found = lifting.by_grade(held, place)
    assert [(g.scale, g.grade) for g in found] == [("V", "V10"), ("V", "V5"), ("V", "V3"), ("V", "blue"), ("V", "Red"),
                                                   ("Font", "6a")]  # place, above, reads the V scale alone
    assert found[2][2:] == (10, 8, 6, 16, 2, Fraction(4, 5), Fraction(3, 5), 10)
    assert found[0][2:] == (1, 0, 0, 4, None, None, None, 1)  # last, for how many the tries were given (first-chat.md C2)


def test_9_climbs_in_a_grade_have_counts_and_no_share():
    [found] = lifting.by_grade([climb("V3")] * 9, place)
    assert found[2:] == (9, 9, 9, 9, 1, None, None, 9)
    assert lifting.by_grade([], place) == []


def test_climbs_with_a_name_and_none_done():
    held = [(day(0), climb("V5", 3, False, climb=["The Wave"])), (day(4), climb("V5", 5, False, climb=["the wave"])),
            (day(1), climb("V4", 2, False, climb=["Slab One"])), (day(9), climb("V4", 1, True, climb=["slab-one"])),
            (day(6), climb("V7", 1, False, climb=["Roof"])), (day(7), climb("V7", 1, False))]
    assert lifting.never_done(held) == ([("Roof", day(6), day(6), 1, 1, 1), ("the wave", day(0), day(4), 2, 8, 2)], (5, 6))
    assert lifting.never_done(held[-1:]) == ([], (0, 1)) and lifting.never_done([]) == ([], (0, 0))


# ---------------------------------------------------------------- words, days and weeks

def test_what_each_word_comes_to_with_those_of_none_last():
    held = [(day(0), 5, ["Blue Pegasus"]), (day(3), 7.5, ["blue-pegasus", "new laces"]), (day(1), 20, None), (day(2), 2, []),
            (day(5), None, ["Road shoes"]), (day(4), None, ["blue pegasus", "Blue Pegasus"])]
    assert lifting.by_label(held) == [
        ("Blue Pegasus", Fraction(25, 2), 3, 2, day(0), day(4)), ("new laces", Fraction(15, 2), 1, 1, day(3), day(3)),
        ("Road shoes", None, 1, 0, day(5), day(5)), (None, 22, 2, 2, day(1), day(2))]


def test_with_no_word_said_there_is_the_row_of_none_alone():
    assert lifting.by_label([(day(0), 5, None), (day(1), 6, None)]) == [(None, 11, 2, 2, day(0), day(1))]
    assert lifting.by_label([]) == []


def test_the_first_and_the_last_entry_that_holds():
    held = [(day(4), 100), (day(0), 90), (day(9), 80), (day(2), 100)]
    assert lifting.first_last(held, lambda e: e[1] >= 100) == ((day(2), 100), (day(4), 100), 2)
    assert lifting.first_last(held, lambda e: e[1] == 90) == ((day(0), 90), (day(0), 90), 1)
    assert lifting.first_last(held, lambda e: e[1] > 100) is None and lifting.first_last([], bool) is None


def test_the_days_since_what_was_done_on_3_days_or_more():
    held = [(day(n), "Squat") for n in (0, 2, 4)] + [(day(n), "Row") for n in (0, 7, 9, 9)] + [(day(n), "Curl") for n in (1, 5, 5)]
    assert lifting.days_since(held, day(10)) == [("Squat", day(4), 6, 3), ("Row", day(9), 1, 3)]
    assert lifting.days_since([], day(10)) == []


def test_the_weeks_a_habit_was_kept_up_of_the_first_12_and_the_last_12():
    days = [day(7 * n) for n in range(12)] + [day(7 * n + 3) for n in (12, 15, 19)]  # 20 weeks, and it is week 20 now
    known = {day(7 * n) for n in range(18)}
    first, last = lifting.weeks_kept(days, known, day(7 * 20 + 1))
    assert first == (day(0), 12, 12, 0) and last == (day(56), 12, 4 + 3, 1)  # week 18 nobody spoke for
    assert last[1:3] == tuple(metrics.workout_weeks(days, day(7 * 20 + 1))[k] for k in ("of", "trained"))
    this = lifting.weeks_kept([*days, day(140)], known, day(141))[1]
    assert this == (day(63), 12, 3 + 3 + 1, 1)  # now it holds one, this week counts


def test_under_12_weeks_there_are_the_weeks_there_are():
    assert lifting.weeks_kept([day(0), day(70)], set(), day(76)) == (None, (day(0), 11, 2, 9))
    assert lifting.weeks_kept([day(0), day(77)], set(), day(77)) == ((day(0), 12, 2, 10),) * 2
    assert lifting.weeks_kept([day(2)], set(), day(3)) == (None, (day(0), 1, 1, 0))
    assert lifting.weeks_kept([], {day(0)}, day(3)) == (None, None)


# ---------------------------------------------------------------- the next weight

ONE, TWO = day(0), day(3)
UP, SAME = lifting.UP, lifting.SAME_AGAIN


def short(on, number, reps):
    return lifting.Lack(lifting.SHORT, on, number, reps)


def tight(on, number, reps, left=None):
    return lifting.Lack(lifting.NOT_SPARE, on, number, reps, left)


# (the workout before, the last one, the aim, steps used, kg or lb): (weight, step, large) for up, or what was missing.
PAIRS = [
    ("60x10 60x10 60x10@1", "60x10 60x10 60x10@1", 10, [], "kg", (62.5, 2.5, False)),
    ("60x10 60x10 60x11", "60x10 60x10 60x11", 10, [], "kg", (62.5, 2.5, False)),
    ("60x10 60x10 60x10@3", "60x10 60x10 60x12@0", 10, [], "kg", (62.5, 2.5, False)),
    ("60x10 60x10 60x10", "60x10 60x10 60x10@1", 10, [], "kg", [tight(ONE, 3, 10)]),
    ("60x10 60x10 60x10@1", "60x10 60x10 60x10@0", 10, [], "kg", [tight(TWO, 3, 10, 0)]),
    ("60x10 60x10 60x10@0.5", "60x10 60x10 60x10@1", 10, [], "kg", [tight(ONE, 3, 10, .5)]),
    ("60x10 60x10 60x10@1", "60x10 60x10 60x8", 10, [], "kg", [short(TWO, 3, 8)]),
    ("60x10 60x9 60x11", "60x10 60x10 60x11", 10, [], "kg", [short(ONE, 2, 9)]),
    ("57.5x10 57.5x11", "60x10 60x11", 10, [], "kg", [lifting.Lack(lifting.ONCE, ONE)]),
    ("65x10 60x11", "60x10 60x9", 10, [], "kg", [lifting.Lack(lifting.ONCE, ONE), short(TWO, 2, 9)]),
    ("w40x5 60x8 60x8@2", "w60x3 60x8 60x8@2", 8, [], "kg", (62.5, 2.5, False)),
    ("60x5 60x6", "60x5 60x6", 5, [1.25, 2], "kg", (61.25, 1.25, False)),     # 1.25 is 2.1%
    ("100x5 100x6", "100x5 100x6", 5, [1.25], "kg", (102.5, 2.5, False)),     # 1.25 is 1.25%
    ("100x5 100x6", "100x5 100x6", 5, [1.25, 5], "kg", (105, 5, False)),
    ("200x3 200x4", "200x3 200x4", 3, [], "kg", (205, 5, False)),             # 2.5 is 1.25%, twice that is 2.5%
    ("10x12 10x13", "10x12 10x13", 12, [], "kg", (12.5, 2.5, True)),          # a quarter more
    ("60x10 60x11", "60x10 60x11", 10, [20], "kg", (62.5, 2.5, False)),       # 40 to 60 once is no step: 20 is 33%
    ("60x10 60x11", "60x10 60x11", 10, [6, 6.25], "kg", (66, 6, False)),      # 10% is the rule's own end
    ("10x12 10x13", "10x12 10x13", 12, [2, 5], "kg", (12, 2, True)),          # dumbbells of 2 kg: over 10%, under 2.5
    ("10x12 10x13", "10x12 10x13", 12, [5], "kg", (12.5, 2.5, True)),         # over both
    ("25x12 25x13", "25x12 25x13", 12, [], "kg", (27.5, 2.5, False)),         # 10% is not over 10%
    ("102.06x5 102.06x6", "102.06x5 102.06x6", 5, [], "lb", (104.33, 2.27, False)),  # 225 lb to 230
    ("113.4x5 113.4x6", "113.4x5 113.4x6", 5, [], "lb", (115.67, 2.27, False)),      # 250 lb to 255, 2% to the last lb
    ("22.68x8 22.68x9", "22.68x8 22.68x9", 8, [], "lb", (24.95, 2.27, False)),       # 50 lb to 55, 10%
    ("80x5 80x5@1 60x12", "80x5 80x5@1 60x8", 5, [], "kg", (82.5, 2.5, False)),      # lighter sets after are not read
    ("60x10 70x8 80x6@3", "60x10 70x8 80x6@3", 10, [], "kg", [short(ONE, 3, 6), short(TWO, 3, 6)]),
    ("20x10L@1 20x10R@2", "20x11L 20x10R@1", 10, [], "kg", (22.5, 2.5, True)),
    ("20x10L 20x10R@1", "20x10L@1 20x8R", 10, [], "kg", [tight(ONE, 1, 10), short(TWO, 2, 8)]),  # each side's last
]


@pytest.mark.parametrize("before, last, aim, steps, unit, expected", PAIRS)
def test_the_rule_of_2009_on_pairs_of_workouts(before, last, aim, steps, unit, expected):
    found = lifting.next_weight([(TWO, sets(last)), (ONE, sets(before))], aim, steps, TWO, unit=unit)
    assert found.stop is None
    if isinstance(expected, tuple):
        assert (found.rule, found.weight_kg, found.step_kg, found.large) == (UP, *expected) and found.lacks == ()
    else:
        top = max(x.weight_kg for x in sets(last))
        assert (found.rule, found.weight_kg, found.lacks) == (SAME, top, tuple(expected)) and found.step_kg is None


def test_the_answer_names_the_sets_it_goes_by():
    found = lifting.next_weight([(ONE, sets("w40x5 60x8 60x8@1")), (TWO, sets("60x8 60x8@1 50x10"))], 8, [], TWO)
    assert [(on, n, x.reps) for on, n, x in found.read] == [(ONE, 2, 8), (ONE, 3, 8), (TWO, 1, 8), (TWO, 2, 8)]


GOOD = "60x10 60x11"


def every(*days_, text=GOOD):
    return [(day(n), sets(text)) for n in days_]


@pytest.mark.parametrize("workouts, aim, today, waits, stop", [
    (every(0, 3), 10, 3, False, None),
    (every(0, 3), 10, 3, True, lifting.WAITS),
    (every(0, 3), 10, 3 + 14, False, None),              # 2 weeks off
    (every(0, 3), 10, 3 + 21, False, None),
    (every(0, 3), 10, 3 + 22, False, lifting.BREAK),
    (every(0, 3, 6, 160), 10, 160, False, lifting.BREAK),  # back after 5 months
    (every(0, 3, 6, 160, 163), 10, 163, False, None),    # and again
    (every(0), 10, 30, False, lifting.BREAK),
    (every(3), 10, 3, False, lifting.FEW),
    (every(0) + every(3, text="w40x5 w50x5"), 10, 3, False, lifting.FEW),  # warm-ups alone are no workout of it
    ([], 10, 3, False, lifting.FEW),
    (every(0, 3, text="0x10 0x11"), 10, 3, False, lifting.NO_WEIGHT),
    (every(0, 3, text="-20x10 -20x11"), 10, 3, False, lifting.NO_WEIGHT),
    ([(day(n), [Set("Farmer's Carry", 32, None, 40, 40, {})]) for n in (0, 3)], 10, 3, False, lifting.NO_WEIGHT),
    (every(0, 3), None, 3, False, lifting.NO_AIM),
    (every(3), None, 3, False, lifting.FEW),             # nothing is asked that would not help
])
def test_what_stops_a_next_weight(workouts, aim, today, waits, stop):
    found = lifting.next_weight(workouts, aim, [], day(today), waits=waits)
    assert found.stop == stop
    assert (found.weight_kg, found.rule) == ((62.5, UP) if stop is None else (None, None))


def of_reps(text, aim, *others, today=20):
    """The rule on workouts one after another, day by day."""
    held = [(day(n), sets(one)) for n, one in enumerate(text.split("; ")) if one != "-"]
    return by_the_rule(held, aim, day(today), *others)


def by_the_rule(held, aim, today, *others):
    theirs = lifting.done_for(held, aim, others)
    return lifting.next_weight(held, aim, lifting.steps_used(theirs), today, theirs=theirs)


HEAVY, LIGHT = "100x5 100x6", "60x12 60x13"


@pytest.mark.parametrize("text, aim, others, expected", [
    # heavy and light by turns, both ready: each goes up from its own weight
    (f"{HEAVY}; {LIGHT}; {HEAVY}; {LIGHT}", 5, (12,), (UP, 102.5)), (f"{HEAVY}; {LIGHT}; {HEAVY}; {LIGHT}", 12, (5,), (UP, 62.5)),
    # heavy ready and light not
    (f"{HEAVY}; {LIGHT}; {HEAVY}; 60x12 60x10", 5, (12,), (UP, 102.5)),
    (f"{HEAVY}; {LIGHT}; {HEAVY}; 60x12 60x10", 12, (5,), (SAME, 60)),
    # another weight, between those 2 alone
    (f"57.5x12 57.5x13; {HEAVY}; {LIGHT}; {HEAVY}", 12, (5,), (SAME, 60)),
    # 8 reps said, which neither routine has: what was done for about 8, or nothing
    (f"{HEAVY}; 80x8 80x9; {LIGHT}; 80x7 80x8; {HEAVY}", 8, (5, 12), (SAME, 80)),
    (f"{HEAVY}; 80x8 80x9; {LIGHT}; 80x8 80x9; {HEAVY}", 8, (5, 12), (UP, 82.5)),
    (f"{HEAVY}; {LIGHT}; {HEAVY}; {LIGHT}", 8, (5, 12), (None, lifting.FEW)),
    # 8 is as near to 6 as to 10: for both
    ("80x8 80x11; 80x8 80x11", 6, (10,), (UP, 82.5)), ("80x8 80x11; 80x8 80x11", 10, (6,), (SAME, 80)),
    # by the first set at the heaviest weight, whatever came before and after it
    ("60x12 100x5 100x9 60x12; 60x12 100x5 100x9 60x12", 5, (9, 12), (UP, 102.5)),
    # 1 workout alone for these reps
    (f"{HEAVY}; {HEAVY}; {LIGHT}", 12, (5,), (None, lifting.FEW)), (f"{HEAVY}; {HEAVY}; {LIGHT}", 5, (12,), (UP, 102.5)),
    # the last one with no weight lifted for reps, as with one number; one before it is for none of several
    (f"{LIGHT}; {LIGHT}; 0x12", 12, (5,), (None, lifting.NO_WEIGHT)), (f"{LIGHT}; 0x12; {HEAVY}", 12, (5,), (None, lifting.FEW)),
    (f"{LIGHT}; 0x12; {LIGHT}", 12, (5,), (UP, 62.5))])
def test_a_lift_done_for_several_numbers_of_reps_goes_by_the_workouts_of_the_aim(text, aim, others, expected):
    found = of_reps(text, aim, *others)
    assert (found.rule, found.stop or found.weight_kg) == expected


def test_a_break_is_judged_on_every_workout_of_the_lift():
    assert of_reps(f"{LIGHT}; {LIGHT}; {HEAVY}; {HEAVY}", 12, 5, today=300).stop == lifting.BREAK
    held = [(day(n), sets(LIGHT)) for n in (0, 3, 6, 9)] + [(day(n), sets(HEAVY)) for n in (200, 203)]
    assert by_the_rule(held, 12, day(204), 5).stop == lifting.FEW  # it goes on, for 5 alone
    assert by_the_rule(held, 5, day(204), 12).weight_kg == 102.5
    assert by_the_rule(held[:5], 12, day(201), 5).stop == lifting.BREAK


def test_a_step_is_one_between_workouts_done_for_the_same_reps():
    turns = "60x12 60x13; 65x5 65x6; 60x12 60x13; 65x5 65x6"
    assert of_reps(turns, 12, 5)[:4] == (UP, 62.5, 2.5, False) and of_reps(turns, 5, 12)[:4] == (UP, 67.5, 2.5, False)
    own = "55x12 55x13; 62.5x5 62.5x6; 60x12 60x13; 65x5 65x6; 60x12 60x13; 65x5 65x6"  # 5 kg up on light days, 2.5 on heavy
    assert of_reps(own, 12, 5)[:4] == (UP, 65, 5, False) and of_reps(own, 5, 12)[:4] == (UP, 67.5, 2.5, False)


def test_with_one_number_of_reps_every_workout_is_for_it():
    for before, last, aim, steps, unit, _ in PAIRS:
        held = [(ONE, sets(before)), (TWO, sets(last))]
        theirs = lifting.done_for(held, aim, [aim])
        assert theirs == held and lifting.steps_used(theirs) == lifting.steps_used(held)
        assert lifting.next_weight(held, aim, steps, TWO, theirs=theirs, unit=unit) == lifting.next_weight(held, aim, steps, TWO, unit=unit)


def test_the_steps_used_are_those_up_from_one_workout_to_the_next():
    held = [(day(n), sets(text)) for n, text in enumerate(("w70x5 60x5", "62.5x5", "62.5x5", "60x5", "61.25x5 50x5", "0x20", "66.25x5"))]
    assert lifting.steps_used(held) == [1.25, 2.5, 5]
    assert lifting.steps_used(held[:1]) == lifting.steps_used([]) == []


def test_the_numbers_of_phase_1_are_the_ones_used():
    assert (chance.SHOWN, chance.JUDGED, chance.SPELLS) == (5, 10, 4)
    assert lifting.PLATES == {"kg": 2.5, "lb": 5 * Fraction(str(formatting.LB))}

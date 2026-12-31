"""One thing compared by another (Stage 10, the page contract, T15), on made-up records in the switched stores. Every
figure is worked out by hand from the entries above it, to the last digit. No network."""
from datetime import date, timedelta
from fractions import Fraction

import pytest

from app import db, formatting
from app.models import User
from app.services import common, compare, data
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures


def sides(uid, measure, by, first=ago(83), last=DAY):
    with db.new_session() as s:
        user = s.get(User, uid)
        common.own(s, uid)
        return compare.sides(s, user, measure, by, first, last, today=DAY)


def told(out):
    """{key: (days, days_with, average)}"""
    return {g["key"]: (g["days"], g["days_with"], g["average"]) for g in out["groups"]}


def nights(diary, *hours, start=1):
    for n, value in enumerate(hours):
        diary.measure(ago(start + n), "sleep_hours", value)


# ================================================================ a number: two sides at the person's own middle

def test_bench_by_sleep_by_hand(diary):
    """Five nights, 6, 6.5, 7, 7.5 and 8 hours: the middle is 7, and it goes to the upper side. Bench on four of them and
    on a day with no sleep logged, which is on no side."""
    nights(diary, 6, 6.5, 7, 7.5, 8)
    for n, kg in ((1, 80), (2, 81), (3, 84), (5, 85), (9, 200)):
        diary.lift(ago(n), ("Bench Press", kg, 1), ("Bench Press", 50, 1))
    diary.save()
    out = sides(diary.uid, "lift:bench-press", "sleep")
    assert out["middle"] == 7 and out["unmatched"] == 1
    assert told(out) == {"upper": (3, 2, Fraction(169, 2)), "lower": (2, 2, Fraction(161, 2))}


def test_the_middle_is_taken_over_every_day_that_has_one(diary):
    """Only the long nights have a bench day: the middle is still the middle of all of them."""
    nights(diary, 5, 5, 5, 8, 8)
    for n, kg in ((4, 80), (5, 90)):
        diary.lift(ago(n), ("Bench Press", kg, 1))
    diary.save()
    out = sides(diary.uid, "lift:bench-press", "sleep")
    assert out["middle"] == 8 and not out["true_middle"]  # the middle night is 5, and no night is under it: the next higher
    assert told(out) == {"upper": (2, 2, 85), "lower": (3, 0, None)}


@pytest.mark.parametrize("hours, middle, upper, lower", [
    ((6, 7, 8), 7, 2, 1), ((6, 7, 8, 9), 8, 2, 2), ((6, 8), 8, 1, 1), ((6, 7, 7, 7, 8), 7, 4, 1),
    ((6, 6, 6, 8), 8, 1, 3), ((6, 6, 7, 8), 7, 2, 2), ((7,), 7, 1, 0), ((7, 7, 7), 7, 3, 0),
    ((7.16, 7.17, 7.17), 7.16, 3, 0),  # each reads 7 hours 10 minutes
    ((7.15, 7.16, 7.17), 7.16, 2, 1),  # 7 hours 9 minutes, then twice 7 hours 10 minutes
])
def test_the_middle_day(diary, hours, middle, upper, lower):
    nights(diary, *hours)
    for n in range(len(hours)):
        diary.eat(ago(1 + n), 1000)
    diary.save()
    out = sides(diary.uid, "food", "sleep")
    assert float(out["middle"]) == middle
    assert {key: days for key, (days, _, _) in told(out).items()} == {
        key: n for key, n in (("upper", upper), ("lower", lower)) if n}


def test_calories_after_by_are_the_days_number_and_food_is_each_food(diary):
    for n, kcal in ((1, 1500), (2, 2000), (3, 2500)):
        diary.eat(ago(n), kcal - 100, "Dal")
        diary.eat(ago(n), 100, "Roti")
        diary.lift(ago(n), ("Bench Press", 80 + n, 1))
    diary.save()
    assert sides(diary.uid, "lift:bench-press", "food") == sides(diary.uid, "lift:bench-press", "calories")
    out = sides(diary.uid, "lift:bench-press", "food")
    assert out["middle"] == 2000 and told(out) == {"upper": (2, 2, Fraction(165, 2)), "lower": (1, 1, 81)}
    assert [g["key"] for g in sides(diary.uid, "food", "food")["groups"]] == ["Dal", "Roti"]


def test_a_day_s_weight_is_its_last_weigh_in_and_an_amount_is_added_up(diary):
    diary.weigh(ago(1), 80.2)
    diary.weigh(ago(1), 80.6)
    diary.weigh(ago(2), 81)
    diary.eat(ago(1), 300)
    diary.eat(ago(1), 400)
    diary.eat(ago(2), 500, protein=10)
    diary.save()
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        got = {name: compare.daily(s, user, name, ago(83), DAY, today=DAY) for name in ("weight", "food", "protein")}
    assert {day: float(v) for day, v in got["weight"].items()} == {ago(2): 81, ago(1): 80.6}
    assert got["food"] == {ago(2): 500, ago(1): 700} and got["protein"] == {ago(2): 10}  # none logged is not 0 g


# ================================================================ days with it, days without

def test_days_with_and_without(diary):
    for n, ml in ((1, 2000), (2, 3000), (3, 1000), (4, 2500)):
        diary.measure(ago(n), "water_ml", ml)
    diary.lift(ago(1), ("Bench Press", 60, 5))
    diary.lift(ago(2), ("Plank", 0, None, 60))
    diary.lift(ago(8), ("Bench Press", 60, 5))
    diary.climb(ago(3), "V4")
    diary.cardio(ago(4), "Outdoor Run", 30)
    diary.save()
    seven = ago(6)
    none, unsaid = (0, 0, None), (3, 0, None)  # known to be without, and the days nobody spoke for
    assert told(sides(diary.uid, "water", "workouts", seven)) == {
        "with": (2, 2, 2500), "without": none, "other": (2, 2, 1750), "unknown": unsaid}
    assert told(sides(diary.uid, "water", "climbs", seven)) == {
        "with": (1, 1, 1000), "without": none, "other": (3, 3, 2500), "unknown": unsaid}
    assert told(sides(diary.uid, "water", "cardio", seven)) == told(sides(diary.uid, "water", "activity:run", seven)) == {
        "with": (1, 1, 2500), "without": none, "other": (3, 3, 2000), "unknown": unsaid}
    assert told(sides(diary.uid, "water", "lift:plank", seven)) == {
        "with": (1, 1, 3000), "without": none, "other": (3, 3, Fraction(5500, 3)), "unknown": unsaid}
    assert told(sides(diary.uid, "water", "activity:swim", seven))["with"] == (0, 0, None)


def test_something_counted_says_on_how_many_of_its_days_it_happened(diary):
    """Workouts by sleep: two long nights with two sessions and none, one short night with one."""
    nights(diary, 8, 8, 6)
    diary.lift(ago(1), ("Bench Press", 60, 5))
    diary.lift(ago(1), ("Back Squat", 60, 5))
    diary.lift(ago(3), ("Bench Press", 60, 5))
    diary.save()
    assert told(sides(diary.uid, "workouts", "sleep")) == {"upper": (2, 1, 2), "lower": (1, 1, 1)}


def test_the_days_of_a_new_best(diary):
    """Bests by the record's own rule: the first session sets none, a heavier one does, an equal one does not."""
    for n, kg, kcal in ((9, 60, 1000), (6, 70, 2000), (3, 70, 1500), (1, 75, 3000)):
        diary.lift(ago(n), ("Bench Press", kg, 5))
        diary.eat(ago(n), kcal)
    diary.save()
    assert told(sides(diary.uid, "food", "bests", ago(9))) == {
        "with": (2, 2, 2500), "without": (2, 2, 1250), "other": (0, 0, None), "unknown": (6, 0, None)}


# ================================================================ weekdays

def test_every_weekday_across_a_year_end(diary):
    """2 weeks from Mon 22 Dec 2025 to Sun 4 Jan 2026: each weekday twice, a day's kcal its place in the 14."""
    monday = date(2025, 12, 22)
    assert monday.weekday() == 0
    for n in range(14):
        diary.eat(monday + timedelta(days=n), 100 * (n + 1))
    diary.save()
    span = (monday, monday + timedelta(days=13))
    got = told(sides(diary.uid, "food", "weekday", *span))
    assert list(got) == ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    assert [average for _, _, average in got.values()] == [100 * (n + 1 + n + 8) // 2 for n in range(7)]
    assert all(days == days_with == 2 for days, days_with, _ in got.values())
    assert told(sides(diary.uid, "food", "sunday", *span)) == {"those": (2, 2, 1050), "others": (12, 12, Fraction(8400, 12))}
    assert told(sides(diary.uid, "food", "weekend", *span)) == {"those": (4, 4, 1000), "others": (10, 10, 650)}


def test_a_weekday_with_nothing_logged_has_no_average(diary):
    diary.eat(ago(1), 1000)
    diary.save()
    got = told(sides(diary.uid, "food", "weekday", ago(6)))
    assert [k for k, (_, n, _) in got.items() if n] == ["wednesday"] and got["monday"] == (1, 0, None)


# ================================================================ what a thing holds inside a day

def test_ten_small_servings_come_before_one_big_one(diary):
    for n in range(10):
        diary.eat(ago(n), 200, "Dal", "lunch" if n % 2 else "dinner")
    diary.eat(ago(3), 600, "Cake", "dinner")
    diary.save()
    out = sides(diary.uid, "food", "food")["groups"]
    assert [(g["key"], g["days"], g["total"], g["share"]) for g in out] == [("Dal", 10, 2000, 77), ("Cake", 1, 600, 23)]
    assert [(g["key"], g["total"]) for g in sides(diary.uid, "food", "meal")["groups"]] == [("dinner", 1600), ("lunch", 1000)]


@pytest.mark.parametrize("measure, by, asked", [
    ("volume", "muscle", ("lift_sets", "volume_kg", "muscle")), ("sets", "muscle", ("lift_sets", "sets", "muscle")),
    ("sets", "exercise", ("lift_sets", "sets", "exercise")), ("cardio", "activity", ("cardio", "minutes", "activity")),
    ("protein", "meal", ("food", "protein_g", "meal")), ("food", "food", ("food", "kcal", "food")),
])
def test_a_group_is_what_get_data_says_of_it(diary, measure, by, asked):
    diary.lift(ago(3), ("Back Squat", 100, 5), ("Deadlift", 120, 5), ("Dumbbell Bench Press", 30, 7), ("Plank", 0, None, 60))
    diary.lift(ago(9), ("Bench Press", 62.5, 5))
    diary.cardio(ago(2), "Outdoor Run", 31.5)
    diary.cardio(ago(4), "Rowing Machine", 20)
    diary.eat(ago(1), 330, "Dal", "lunch", 11.5)
    diary.eat(ago(2), 210, "Roti", "dinner", 6)
    diary.eat(ago(3), 335, "dal", "dinner")
    diary.save()
    area, field, group = asked
    said = data.get_data(diary.uid, {"area": area, "group_by": [group], "totals": {field: ["sum", "share"]},
                                     "from_date": ago(83).isoformat()})
    out = sides(diary.uid, measure, by)["groups"]
    quantity = compare.quantity(measure, True)
    assert {(g["key"], formatting.shown_number(float(g["total"]), quantity), g["share"]) for g in out} == {
        tuple(row[:3]) for row in said["rows"] if row[1] is not None}
    assert sum(g["share"] for g in out) == 100


# ================================================================ nothing there, and other people

def test_nothing_of_the_measure_and_nothing_of_the_other(diary):
    diary.eat(ago(1), 1000)
    diary.save()
    assert sides(diary.uid, "sleep", "food") == {"middle": None, "true_middle": True, "groups": [], "unmatched": 0}
    assert sides(diary.uid, "food", "sleep") == {"middle": None, "true_middle": True, "groups": [], "unmatched": 1}
    assert sides(diary.uid, "food", "sleep", None) == {"middle": None, "true_middle": True, "groups": [], "unmatched": 1}


def test_all_there_is_runs_from_the_first_day_of_either(diary):
    diary.lift(ago(900), ("Bench Press", 60, 5))
    diary.eat(ago(890), 1000)
    diary.eat(ago(1), 2000)
    diary.save()
    assert told(sides(diary.uid, "food", "workouts", None)) == {
        "with": (1, 0, None), "without": (0, 0, None), "other": (0, 0, None), "unknown": (900, 2, 1500)}


def test_another_persons_entries_are_never_read(diary, make_user):
    other = Diary(make_user(time_zone="UTC").id)
    for n in range(1, 6):
        other.measure(ago(n), "sleep_hours", 5 + n)
        other.eat(ago(n), 100 * n)
        other.climb(ago(n), "V1")
        other.lift(ago(n), ("Bench Press", 60 + n, 5))
        other.cardio(ago(n), "Outdoor Run", 10)
    other.save()
    diary.eat(ago(1), 1000)
    diary.save()
    for by in ("sleep", "climbs", "bests", "workouts", "lift:bench-press", "activity:run", "food", "meal"):
        out = sides(diary.uid, "food", by)
        assert sum(g["days_with"] for g in out["groups"]) <= 1 and "with" not in {
            g["key"] for g in out["groups"] if g["days_with"]}, by


def test_an_exercise_of_their_own_is_found_by_its_id_and_anothers_is_not(diary, make_user):
    other = Diary(make_user(time_zone="UTC").id)
    theirs = other.mine("Sandbag Walk", "distance and time")
    mine = diary.mine("Odd Squat")
    diary.lift(ago(1), ("Odd Squat", 50, 1))
    diary.eat(ago(1), 1000)
    diary.save()
    assert told(sides(diary.uid, f"lift:own:{mine}", "food")) == {"upper": (1, 1, 50)}
    assert sides(diary.uid, f"lift:own:{theirs}", "food")["groups"] == []

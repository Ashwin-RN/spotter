"""What the end review of the figures rebuild found in what is worked out (contracts figures-phase-1, -2 and -3): each fault as
the rule it broke, on a record worked out by hand."""
import random
import re
from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
from types import SimpleNamespace

import pytest

from app import around, chance, formatting, grades, lifting, pieces, services, worked
from app.services import compare, goals, page_reads, spells
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_reads_details import workout
from tests.test_reads_labels import run
from tests.test_rebirth_memory import person  # noqa: F401 - a fixture
from tests.test_spells import clock, happened  # noqa: F401 - a fixture

NEAR, WARM_UP, LEFT, RIGHT = {"reps_left": 2}, {"warm_up": True}, {"side": "left", "reps_left": 1}, {"side": "right", "reps_left": 1}


def said(uid, text, over=None, on=None) -> str:
    ask, missed = page_reads.asked(uid, [text], over)
    assert not missed, missed
    [result] = page_reads.answer(uid, replace(ask, on=on) if on else ask)["results"]
    assert pieces.FAILED not in " ".join(result["says"]), result
    return " ".join(result["says"])


@pytest.mark.parametrize("scale, grade", [("French", "6c"), ("Font", "6C"), ("Font", "7B+"), ("UIAA", "7+"), ("YDS", "5.10a"),
                                          ("V", "V5")])
def test_a_climb_of_the_grade_reaches_the_goal_whatever_its_place_in_the_order(diary, scale, grade):  # noqa: F811
    made = services.set_goal(diary.uid, {"kind": "climb", "scale": scale, "grade": grade, "target_date": ago(-60).isoformat()}, "web")
    assert "error" not in made, made
    assert goals.reached(float(grades.place(scale, grade).step), float(grades.place(scale, grade).step), False)
    diary.climb(ago(1), grade, scale, 1, True)
    diary.save()
    [goal] = services.get_goals(diary.uid)["goals"]
    assert goal["status"] == "reached"


def test_the_silence_that_goes_on_now_makes_no_other_one():
    """Trained on 1, 3, 11 and 18 November: gaps of 2, 8 and 7 days, none of them twice the usual. On the 20th there is none."""
    def off(*days, today):
        spells_of = SimpleNamespace(id=1)
        real, spells.days = spells.days, SimpleNamespace(trained=lambda s, user, today: {day: {"lift"} for day in days})
        try:
            return [(x.first, x.last) for x in spells._off(None, spells_of, today, False)]
        finally:
            spells.days = real
    november = [date(2026, 11, n) for n in (1, 3, 11, 18)]
    assert off(*november, today=date(2026, 11, 20)) == []
    assert off(*november, today=date(2026, 12, 10)) == [(date(2026, 11, 19), None)]


@pytest.mark.parametrize("between, within", [(2, .5), (1, 1), (.5, 1.5)])
def test_the_sets_of_a_workout_are_alike_and_make_no_claim_by_themselves(between, within):
    """500 made-up records where the rest changes nothing: 20 workouts of 5 sets, long rests in every other one. A claim is
    wrong in each, and at most 8 of 100 may be (phase 1's rule, for phase 2's answers too)."""
    rng, wrong = random.Random(3), 0
    for _ in range(500):
        sets = []
        for n in range(20):
            base = 8 + rng.gauss(0, between)
            sets += [(date(2026, 6, 1) + timedelta(days=3 * n), SimpleNamespace(
                reps=max(1, round(base + rng.gauss(0, within))), weight_kg=60.0, details={"rest_s": 180 if n % 2 else 90}))
                for _ in range(5)]
        wrong += bool(lifting.reps_by_rest(sets).two.claim)
    assert wrong <= 40


def test_the_sets_of_a_workout_still_make_a_claim_where_there_is_one():
    sets = [(date(2026, 6, 1) + timedelta(days=3 * n), SimpleNamespace(
        reps=(10 if n % 2 else 7) + (k > 2), weight_kg=60.0, details={"rest_s": 180 if n % 2 else 90}))
        for n in range(12) for k in range(4)]
    assert lifting.reps_by_rest(sets).two.claim == 1


def test_the_least_change_of_hard_sets_is_2_a_week_around_an_event_too(diary):  # noqa: F811
    """4 hard sets every 4 days before, 7 after: 7 a week and 12.3 a week."""
    for n in range(2, 80, 4):
        workout(diary, ago(n), *[(60, 8, NEAR)] * (4 if n > 38 else 7))
    uid = diary.save().uid
    happened(uid, "ill", "flu", ago(42), ago(38))
    text = said(uid, "hard sets around flu")
    assert "5.3 sets a week more after than before" in text and "14 sets" not in text and "so this is none" not in text
    assert chance.small("hard-sets", 0) == 2


def test_a_bar_of_kilometres_is_never_as_long_as_the_minutes(diary):  # noqa: F811
    run(diary, 3, km=10, minutes=50, gear=["Nike"])
    run(diary, 5, km=None, minutes=60, gear=["Treadmill"])
    uid = diary.save().uid
    ask, _ = page_reads.asked(uid, ["activity:run~gear"], "4w")
    _, _, drawings = page_reads.read(uid, ask, page=True)
    bars = {group["said"]: group["value"] for drawing in drawings for read in drawing.data
            for group in read.groups or ()}
    assert bars == {"Nike": 10, "Treadmill": None}


def test_a_set_of_one_side_is_half_a_set_wherever_sets_are_said(diary):  # noqa: F811
    workout(diary, ago(2), (60, 8, LEFT), (60, 8, RIGHT), (60, 8, LEFT))
    uid = diary.save().uid
    assert said(uid, "sets").startswith("Sets: 1.5 sets")
    assert said(uid, "hard sets").startswith("Sets with 3 or fewer left: 1.5 sets")
    by_muscle = said(uid, "sets by muscle")
    assert "Chest: 1.5 sets, 50%" in by_muscle and "Triceps: 0.8 sets, 25%" in by_muscle


def test_a_warm_up_is_in_no_count_of_an_area(diary):  # noqa: F811
    workout(diary, ago(100), (60, 8), (60, 8))
    workout(diary, ago(2), (20, 8, WARM_UP), (20, 8, WARM_UP))
    diary.lift(ago(3), ("Back Squat", 100, 5))
    uid = diary.save().uid
    chest, shoulders = said(uid, "chest area"), said(uid, "shoulders area")
    assert chest.startswith("Chest: no sets in these 12 weeks. ")
    assert "Counted at half" not in shoulders


@pytest.mark.parametrize("first, last, crossed", [
    ("2026-11-12", "2026-11-12", False),  # a race inside a silence of 39 days: it explains 1 of them
    ("2026-10-26", "2026-11-28", True)])  # an illness of 34 days in the same silence: 5 days are left, which is no break
def test_a_break_around_an_event_is_counted_without_the_events_own_days(first, last, crossed):
    logged = [date(2026, 10, 1) + timedelta(days=n) for n in range(23)] + [date(2026, 12, 2) + timedelta(days=n) for n in range(19)]
    spell = spells.Spell("event", "1", date.fromisoformat(first), date.fromisoformat(last), "Race", "")
    cut = around.cut(spell, [], logged, date(2026, 12, 20))
    assert bool(cut.stretches) is crossed and (crossed or cut.short == {"after": 7})


def test_effort_minutes_are_what_is_done_so_a_day_of_rest_is_a_0(diary):  # noqa: F811
    """60 minutes at 7 every other day up to an illness, and every fourth day after it: half as much a week."""
    for n in [*range(32, 62, 2), *range(0, 27, 4)]:
        workout(diary, ago(n), (60, 8), effort=7, minutes=60)
    uid = diary.save().uid
    from tests.test_reads_labels import rest
    rest(uid, *(n for n in range(0, 62) if not (n >= 32 and n % 2 == 0) and not (n < 27 and n % 4 == 0) and n not in (27, 28, 29, 30)))
    happened(uid, "ill", "flu", ago(30), ago(27))
    text = said(uid, "effort minutes around flu")
    assert " effort minutes a week fewer after than before" in text
    assert "effort-minutes" not in compare.GROWS and "today" not in said(uid, "effort minutes").partition(".")[0]


def test_a_workout_with_no_effort_said_is_not_known_and_never_a_0(diary):  # noqa: F811
    workout(diary, ago(3), (60, 8), effort=7, minutes=60)
    workout(diary, ago(5), (60, 8))
    uid = diary.save().uid
    from app import users
    from app.db import session_scope
    from app.models import User
    from app.services import days
    with session_scope() as s:
        user = s.get(User, uid)
        today = users.today_for(user)
        assert compare.unsure("effort-minutes", days.trained(s, uid, today=today), s, user, today=today) == {ago(5)}


def test_under_a_week_there_is_no_figure_a_week(diary):  # noqa: F811
    workout(diary, ago(2), *[(60, 8, NEAR)] * 7)
    uid = diary.save().uid
    from dataclasses import replace
    ask, _ = page_reads.asked(uid, ["sets~near-failure"])
    [day] = page_reads.answer(uid, replace(ask, on=(ago(2), ago(2))))["results"]
    assert "a week" not in " ".join(day["says"]) and re.search(r"chest 7\.(?!\d)", " ".join(day["says"]))
    [week] = page_reads.answer(uid, replace(ask, on=(ago(6), ago(0))))["results"]
    assert "a week" in " ".join(week["says"]) and re.search(r"chest 7\.(?!\d)", " ".join(week["says"]))


def test_hard_sets_are_a_number_of_the_day_like_any_other(diary):  # noqa: F811
    for n in range(1, 80, 2):
        workout(diary, ago(n), *[(60, 8, NEAR)] * (3 + n % 3))
        diary.measure(ago(n - 1), "sleep_hours", 7 + n % 2)
    uid = diary.save().uid
    assert said(uid, "hard sets usual range").startswith("Sets with 3 or fewer left, usual range: 14 of the 20 days it takes")
    assert "sets with 3 or fewer left" in said(uid, "sleep by hard sets")


@pytest.mark.parametrize("pounds", [180, 200, 220, 240])
def test_exactly_1_percent_a_week_in_lb_is_not_too_fast(pounds):
    kg = 0.45359237 * pounds
    steady = {"kcal": 2800}
    assert worked.for_rate(steady, kg, -round(kg / 100, 2)).refused == ()
    assert worked.for_rate(steady, kg, -round(kg / 100, 2) - 0.02).refused == ("too fast",)


def shown(uid, link) -> list[str]:
    [result] = page_reads.answer(uid, pieces.read_link(f"show={link}", ago(0)))["results"]
    assert pieces.FAILED not in " ".join(result["says"]), result
    return result["says"]


@pytest.mark.parametrize("first, then", [(130, 135), (10, 15), (180, 185), (230, 235), (246, 247)])
def test_the_next_weight_in_lb_is_one_a_bar_holds(first, then):
    """A set keeps kg to 0.01. The step they always take is 5 lb, or the 5 lb of a new person where theirs is under 2%."""
    def workout_of(day, pounds):
        kg = round(pounds * 0.45359237, 2)
        return date(2026, 6, day), [SimpleNamespace(weight_kg=kg, reps=9, details={})] * 3
    held = [workout_of(1, first), workout_of(4, then), workout_of(7, then)]
    up = lifting.next_weight(held, 8, lifting.steps_used(held), date(2026, 6, 8), unit="lb")
    shown_ = [formatting.show(kg, "weight_kg", units=SimpleNamespace(weight="lb", distance="km")) for kg in (up.weight_kg, up.step_kg)]
    assert shown_ == [f"{then + 5} lb", "5 lb"]


def test_hard_sets_a_week_are_one_figure_by_itself_and_by_muscle(diary):  # noqa: F811
    """3 sets on Monday, Wednesday and Friday for 12 weeks, the reps left said in the last 4 alone."""
    for n in range(84):
        if ago(n).weekday() in (0, 2, 4):
            workout(diary, ago(n), *[(100, 5, {"reps_left": 1}) if n < 28 else (100, 5)] * 3)
    uid = diary.save().uid
    alone, by_muscle = " ".join(shown(uid, "hard-sets")), " ".join(shown(uid, "sets~near-failure:chest"))
    a_week = alone.partition(" sets a week")[0].rpartition(" ")[2]
    assert a_week == "9" and f"chest {a_week}." in by_muscle and "with nothing said" not in by_muscle


def test_a_week_with_other_training_is_a_week_without_this_one(diary):  # noqa: F811
    """Lifts on 3 days of every week and a run every second Saturday: each week is known, and the silent days are named."""
    for n in range(140):
        if ago(n).weekday() in (0, 2, 4):
            diary.lift(ago(n), ("Bench Press", 100, 5))
        if ago(n).weekday() == 5 and ago(n).toordinal() // 7 % 2:
            diary.cardio(ago(n), "Outdoor Run", 30, 5)
    said_ = " ".join(shown(diary.save().uid, "activity:run~weeks-kept"))
    assert "6 of the last 12 weeks" in said_ and "not known" not in said_ and "of the weeks without it" in said_


def test_a_scale_that_can_not_be_read_stands_last(diary):  # noqa: F811
    for grade, scale in (("red", "Gym"), ("V4", "V"), ("V6", "V"), ("7a", "French")):
        diary.climb(ago(3), grade, scale)
    text = " ".join(shown(diary.save().uid, "climbs~grade"))
    order = [text.rindex(word) for word in ("7a (French)", "V6 (V)", "V4 (V)", "red (Gym)")]
    assert order == sorted(order)


def test_a_sum_of_today_says_so_far_as_the_last_time_too(diary):  # noqa: F811
    diary.eat(ago(4), 2500)
    diary.eat(ago(0), 300)
    assert "300 kcal so far" in " ".join(shown(diary.save().uid, "food~first-last"))


def test_a_thing_by_a_test_of_the_persons_own(diary):  # noqa: F811
    from app.services import happened as own
    for n in range(40):
        diary.measure(ago(n), "sleep_hours", 7 + n % 3)
        diary.lift(ago(n), ("Bench Press", 100, 5))
    uid = diary.save().uid
    for n in range(40):
        assert "error" not in own.log(uid, "number", {"about": "test", "word": "grip", "value": 50 + n % 4, "unit": "kg",
                                                      "date": ago(n).isoformat()}, "web")
    for text in ("sleep by grip", "bench by grip", "grip by sleep"):
        assert said(uid, text), text


@pytest.mark.parametrize("times", [3, 4])
def test_7_days_a_side_are_compared_however_often_it_happened(diary, times):  # noqa: F811
    """From the 4th time on the 7 days before each start are in no average. They stand beside the days asked for."""
    for n in range(300):
        diary.measure(ago(n), "resting_hr", 55 + n % 3)
    uid = diary.save().uid
    for k in range(times):
        first = happened(uid, "ill", "flu", ago(43 + 50 * k), ago(40 + 50 * k))
    text = " ".join(shown(uid, f"resting-heart-rate~around:event-{first}:7d"))
    assert "too few days before" not in text and "no figure" not in text and text.count("7 of 7 days") >= 2


def test_each_side_of_an_event_has_as_many_days_that_count():
    logged = [date(2025, 1, 1) + timedelta(days=n) for n in range(600)]
    held = [spells.Spell("event", str(k), date(2025, 3, 1) + timedelta(days=90 * k), date(2025, 3, 5) + timedelta(days=90 * k), "Ill", "flu")
            for k in range(5)]
    for some, days in ((held[:3], 28), (held, 28 + around.LATE)):
        cut = around.cut(some[1], some, logged, date(2026, 7, 1))
        assert (cut.stretches["before"].days, cut.stretches["after"].days) == (days, 28)

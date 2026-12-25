"""Days on target (the figures rebuild, contract figures-phase-1, 1o): an answer over several days about a thing that has a
target says on how many of the days it counts the target was met, each day by the target it had, and what the target was.
One rule for the six of them, by the day or by the week. Made-up records in the switched stores. No network, no clock but
the test's."""
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db, services, users
from app.models import User
from app.services import targets, trends
from tests.test_figures_compared import said, says  # noqa: F401 - a fixture
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_pieces_page import main_of, opened
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

SETTING = {"food": "calorie_target_kcal", "protein": "protein_target_g", "carbs": "carbs_target_g", "fat": "fat_target_g",
           "workouts": "target_sessions_per_week", "cardio": "target_cardio_minutes_per_week"}


@pytest.fixture
def sets(switched):
    """sets(uid, n, food=2000): a target set n days before DAY, by the person's own clock."""
    def at(uid, n, hour=12, **values):
        noon = datetime(DAY.year, DAY.month, DAY.day, 12, tzinfo=timezone.utc)
        switched[1][0] = noon.replace(hour=hour) - timedelta(days=n)
        ok(services.update_settings(uid, {SETTING[thing]: value for thing, value in values.items()}, "web"))
        switched[1][0] = noon
    return at


def on_target(uid, thing, over="4w", on=None) -> list[str]:
    """The sentences of an answer about one thing that are about its target or a week that is in no count."""
    [told] = says(uid, thing, over=over, on=on)
    return [x for x in told if re.search(r" target met |in no count|^[0-9]+ to .* is not over yet", x)]


def eats(diary, days, protein=None, kcal=2000):
    for n in days:
        diary.eat(ago(n), kcal, protein=protein(n) if callable(protein) else protein)
    return diary.save()


# ================================================================ by the day

def test_each_day_goes_by_the_target_it_had(diary, sets):
    sets(diary.uid, 60, protein=120)
    sets(diary.uid, 6, protein=150)
    eats(diary, range(1, 21), lambda n: 130)  # met on the 14 days before the change, on none of the 6 since
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 14 of 20 days: 120 g or more from 18 Oct, then 150 g or more from 11 Dec."]


def test_the_count_is_over_the_days_the_average_counts(diary, sets, said):
    sets(diary.uid, 60, protein=120)
    eats(diary, range(0, 21), lambda n: 100 + 2 * n)
    said(food={ago(3): "part", ago(4): "part"})
    [told] = says(diary.uid, "protein", over="4w")
    assert "over 18 logged days" in told[0]
    assert told[1:4] == ["Protein leaves out 2 days of food that may not be whole.",
                         "Protein leaves out today, which is not over yet: 100 g so far.",
                         "Protein target met on 11 of 18 days: 120 g or more from 18 Oct."]


def test_a_day_said_to_be_all_is_in_the_count_today_too(diary, sets, said):
    sets(diary.uid, 60, food=2000)
    eats(diary, range(3))
    assert on_target(diary.uid, "food") == ["Calorie target met on 2 of 2 days: 2,000 kcal or less from 18 Oct."]
    said(food={DAY: "all"})
    assert on_target(diary.uid, "food") == ["Calorie target met on 3 of 3 days: 2,000 kcal or less from 18 Oct."]


@pytest.mark.parametrize("thing, words, met", [
    ("food", "Calorie target met on 2 of 3 days: 1,000 kcal or less from 18 Oct.", (999, 1000, 1001)),
    ("protein", "Protein target met on 2 of 3 days: 100 g or more from 18 Oct.", (99, 100, 101)),
    ("carbs", "Carbs target met on 2 of 3 days: 100 g or more from 18 Oct.", (99, 100, 101)),
    ("fat", "Fat target met on 2 of 3 days: 100 g or more from 18 Oct.", (99, 100, 101))])
def test_kcal_are_met_at_or_under_and_grams_from_the_target_up(diary, sets, thing, words, met):
    sets(diary.uid, 60, **{thing: met[1]})
    for n, value in enumerate(met, 1):
        row = diary.eat(ago(n), value if thing == "food" else 500)
        if thing != "food":
            setattr(row, f"{thing}_g", value)
    diary.save()
    assert on_target(diary.uid, thing) == [words]


def test_a_day_is_judged_by_the_figure_it_is_shown_with(diary, sets):
    sets(diary.uid, 60, protein=120)
    eats(diary, range(1, 4), lambda n: 119.996 if n < 3 else 119.994)
    [told] = says(diary.uid, "protein", over="4w")
    assert "14 Dec 119.99 g, 15 Dec 120 g, 16 Dec 120 g" in told[-1]
    assert "Protein target met on 2 of 3 days: 120 g or more from 18 Oct." in told


def test_a_target_nobody_set_is_said_nowhere(diary):
    eats(diary, range(1, 21), 130)
    for thing in ("food", "protein", "carbs", "fat", "workouts", "cardio"):
        assert not on_target(diary.uid, thing)
    assert "target" not in " ".join(says(diary.uid, "protein", over="4w")[0])


def test_a_target_set_part_way_names_the_days_without_one_and_counts_none_of_them(diary, sets):
    sets(diary.uid, 6, protein=120)
    eats(diary, range(1, 21), 130)
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 6 of 6 days, with no target on the other 14: 120 g or more from 11 Dec."]


def test_a_target_cleared_part_way(diary, sets):
    sets(diary.uid, 60, food=2000)
    sets(diary.uid, 10, food=None)
    eats(diary, range(1, 21))
    assert on_target(diary.uid, "food") == [
        "Calorie target met on 10 of 10 days, with no target on the other 10: 2,000 kcal or less from 18 Oct, then none "
        "from 7 Dec."]


def test_a_target_set_today_judges_no_day_before_it(diary, sets):
    eats(diary, range(0, 21), 130)
    sets(diary.uid, 0, protein=120)
    assert not on_target(diary.uid, "protein")


def test_a_target_changed_today_changes_no_day_before_it(diary, sets):
    sets(diary.uid, 60, protein=120)
    sets(diary.uid, 0, protein=150)
    eats(diary, range(0, 11), 130)
    assert on_target(diary.uid, "protein") == ["Protein target met on 10 of 10 days: 120 g or more from 18 Oct."]


def test_two_changes_on_one_day_are_the_last_of_them(diary, sets):
    sets(diary.uid, 60, protein=120)
    sets(diary.uid, 6, hour=9, protein=200)
    sets(diary.uid, 6, hour=10, protein=130)
    eats(diary, range(1, 11), 130)
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 10 of 10 days: 120 g or more from 18 Oct, then 130 g or more from 11 Dec."]


def test_a_target_changed_and_set_back_on_one_day_is_no_change(diary, sets):
    sets(diary.uid, 60, protein=120)
    sets(diary.uid, 6, hour=9, protein=200)
    sets(diary.uid, 6, hour=10, protein=120)
    eats(diary, range(1, 11), 130)
    assert on_target(diary.uid, "protein") == ["Protein target met on 10 of 10 days: 120 g or more from 18 Oct."]


def test_a_target_put_back_after_days_with_no_entry_is_a_change_of_its_own(diary, sets):
    with db.session_scope() as s:
        s.get(User, diary.uid).protein_target_g = 120  # as an account that had one before its changes were kept
    sets(diary.uid, 40, protein=150)
    sets(diary.uid, 20, protein=120)
    eats(diary, [*range(45, 60), *range(1, 15)], 130)  # none on a day of the 150 g
    assert on_target(diary.uid, "protein", over="12w") == [
        "Protein target met on 29 of 29 days: 120 g or more, start not known, then 120 g or more from 27 Nov."]


def test_a_target_dated_after_the_persons_today_is_from_today(diary, sets, said, switched):
    sets(diary.uid, 60, food=2000)
    ok(services.update_settings(diary.uid, {"time_zone": "Asia/Kolkata"}, "web"))
    sets(diary.uid, 0, hour=20, food=1800)  # it is the 18th there already
    ok(services.update_settings(diary.uid, {"time_zone": "America/Los_Angeles"}, "web"))
    switched[1][0] = datetime(DAY.year, DAY.month, DAY.day, 20, tzinfo=timezone.utc)
    eats(diary, range(3), kcal=1700)
    said(food={DAY: "all"})
    assert on_target(diary.uid, "food") == [
        "Calorie target met on 3 of 3 days: 2,000 kcal or less from 18 Oct, then 1,800 kcal or less from 17 Dec."]


def test_a_target_held_since_nobody_knows_when_says_so(diary, sets):
    with db.session_scope() as s:
        s.get(User, diary.uid).protein_target_g = 120  # as an account that had one before its changes were kept
    eats(diary, range(1, 21), 130)
    assert on_target(diary.uid, "protein") == ["Protein target met on 20 of 20 days: 120 g or more, start not known."]
    sets(diary.uid, 6, protein=150)
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 14 of 20 days: 120 g or more, start not known, then 150 g or more from 11 Dec."]


def test_a_change_before_the_first_day_that_counts_is_not_named(diary, sets):
    sets(diary.uid, 80, protein=120)
    sets(diary.uid, 40, protein=150)
    eats(diary, range(1, 21), 160)
    assert on_target(diary.uid, "protein", over="12w") == ["Protein target met on 20 of 20 days: 150 g or more from 7 Nov."]


def test_a_day_a_target_lasted_and_one_it_came_back_to(diary, sets):
    for n, grams in ((60, 120), (6, 150), (5, 120)):
        sets(diary.uid, n, protein=grams)
    eats(diary, range(1, 11), 130)
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 9 of 10 days: 120 g or more from 18 Oct, then 150 g or more from 11 Dec, then 120 g or "
        "more from 12 Dec."]


def test_ten_years_and_forty_targets_are_one_short_sentence(diary, sets):
    for at in range(40):
        sets(diary.uid, 3600 - 90 * at, food=2000 + 10 * at)
    eats(diary, range(1, 3600, 5), kcal=2200)
    [told] = on_target(diary.uid, "food", over="all")
    assert told.endswith(", after 37 others.") and told.count("kcal") == 3 and len(told) < 240
    with db.new_session() as s:
        held = targets.held(s, s.get(User, diary.uid), DAY)
        judged = [held.on(ago(n))["calorie_target_kcal"] for n in range(1, 3600, 5)]
    assert f"met on {sum(2200 <= x for x in judged)} of 720 days" in told


@pytest.mark.parametrize("met", [True, False])
def test_one_day_logged(diary, sets, met):
    sets(diary.uid, 60, protein=120)
    eats(diary, [3], 130 if met else 90)
    assert on_target(diary.uid, "protein") == [f"Protein target met on {int(met)} of 1 day: 120 g or more from 18 Oct."]


def test_with_no_day_that_counts_nothing_is_said_of_the_target(diary, sets):
    sets(diary.uid, 60, protein=120, food=2000)
    assert not on_target(diary.uid, "protein")
    eats(diary, [0], 130)
    assert not on_target(diary.uid, "protein") and not on_target(diary.uid, "food")


def test_a_fast_is_under_the_calories_and_a_day_nobody_logged_is_in_no_count(diary, sets, said):
    sets(diary.uid, 60, food=2000)
    eats(diary, range(1, 5), kcal=2500)
    said(food={ago(6): "nothing"})
    assert on_target(diary.uid, "food") == ["Calorie target met on 1 of 5 days: 2,000 kcal or less from 18 Oct."]


def test_a_period_that_ended_goes_by_the_targets_of_its_days(diary, sets):
    sets(diary.uid, 80, protein=120)
    sets(diary.uid, 6, protein=150)
    eats(diary, range(1, 60), 130)
    assert on_target(diary.uid, "protein", over=None, on=(date(2026, 11, 1), date(2026, 11, 30))) == [
        "Protein target met on 30 of 30 days: 120 g or more from 28 Sep."]


def test_the_day_of_a_change_is_the_persons_own(diary, sets, switched):
    with db.session_scope() as s:
        s.get(User, diary.uid).time_zone = "Pacific/Kiritimati"  # 14 hours ahead: at noon UTC it is the next day there
    sets(diary.uid, 60, protein=120)
    sets(diary.uid, 7, protein=150)
    eats(diary, range(0, 21), 130)
    assert on_target(diary.uid, "protein") == [
        "Protein target met on 14 of 21 days: 120 g or more from 19 Oct, then 150 g or more from 11 Dec."]


# ================================================================ by the week

def trains(diary, *weeks, day=0):
    """So many workouts in each of these weeks, the newest first, each week the 7 days ending on DAY or a week before."""
    for at, times in enumerate(weeks):
        for n in range(times):
            diary.lift(ago(7 * at + 6 - n), ("Bench Press", 60, 5))
    return diary.save()


THIS_WEEK = "11 to 17 Dec is not over yet: "


def test_workouts_go_by_the_week_and_only_the_weeks_somebody_spoke_for(diary, sets, said):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 3, 4, 2, 0)
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 1 of 2 weeks: 3 workouts or more a week from 28 Sep.",
        THIS_WEEK + "3 workouts so far, and the target is met."]
    assert "over 3 of 4 weeks" in says(diary.uid, "workouts", over="4w")[0][0]
    said(training={ago(n): "rest" for n in range(21, 28)})  # a week of rest is a week of none, and is known
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 1 of 3 weeks: 3 workouts or more a week from 28 Sep.",
        THIS_WEEK + "3 workouts so far, and the target is met."]


def test_cardio_goes_by_its_minutes_and_one_activity_has_no_target(diary, sets):
    sets(diary.uid, 80, cardio=90)
    for n, minutes in ((1, 90), (8, 60), (9, 30), (15, 89), (22, 20)):
        diary.cardio(ago(n), "Outdoor Run", minutes)
    diary.save()
    assert on_target(diary.uid, "cardio") == [
        "Cardio target met in 1 of 3 weeks: 90 min or more a week from 28 Sep.",
        THIS_WEEK + "90 min so far, and the target is met."]
    assert not on_target(diary.uid, "running")


def test_a_week_is_in_the_count_once_it_is_over(diary, sets, said):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 2, 3, 3, 3)
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 3 of 3 weeks: 3 workouts or more a week from 28 Sep.",
        THIS_WEEK + "2 workouts so far, 1 short of the target."]
    said(training={DAY: "rest"})  # so nothing more is to come today
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 3 of 4 weeks: 3 workouts or more a week from 28 Sep."]


def test_a_month_ends_in_a_few_days_that_are_no_week(diary, sets):
    sets(diary.uid, 80, workouts=2)
    for day in (2, 3, 9, 10, 16, 17, 23, 24, 30):
        diary.lift(date(2026, 10, day), ("Bench Press", 60, 5))
    diary.save()
    assert on_target(diary.uid, "workouts", over=None, on=(date(2026, 10, 1), date(2026, 10, 31))) == [
        "Workout target met in 4 of 4 weeks: 2 workouts or more a week from 28 Sep.",
        "29 to 31 Oct is in no count, as it is not 7 whole days: 1 workout."]


def test_with_no_whole_week_nothing_is_said_of_the_target(diary, sets):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 3, 1)
    assert not on_target(diary.uid, "workouts", over=None, on=(ago(12), ago(9)))
    assert not on_target(diary.uid, "workouts", over="this week")


def test_a_week_goes_by_the_target_it_ended_with(diary, sets):
    sets(diary.uid, 80, workouts=2)
    sets(diary.uid, 9, workouts=4)
    trains(diary, 0, 3, 3, 3)
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 2 of 3 weeks: 2 workouts or more a week from 28 Sep, then 4 workouts or more a week from 8 Dec."]


def test_a_week_with_no_target_is_said_and_in_no_count(diary, sets):
    sets(diary.uid, 9, workouts=3)
    trains(diary, 0, 3, 3, 3)
    assert on_target(diary.uid, "workouts") == [
        "Workout target met in 1 of 1 week, with no target in the other 2: 3 workouts or more a week from 8 Dec."]


def test_weeks_of_other_training_are_weeks_of_no_cardio(diary, sets):
    sets(diary.uid, 80, cardio=90)
    trains(diary, 0, 1, 1, 1)
    diary.cardio(ago(8), "Outdoor Run", 95)
    diary.save()
    assert on_target(diary.uid, "cardio") == ["Cardio target met in 1 of 3 weeks: 90 min or more a week from 28 Sep."]


def test_a_target_of_one_is_one(diary, sets):
    sets(diary.uid, 80, workouts=1)
    trains(diary, 0, 1, 1)
    assert on_target(diary.uid, "workouts") == ["Workout target met in 2 of 2 weeks: 1 workout or more a week from 28 Sep."]


def test_ten_years_of_weeks(diary, sets):
    sets(diary.uid, 3600, workouts=2)
    done = range(3500, 0, -4)  # 875 of them from the first day of the first week, so 1 or 2 in each
    for n in done:
        diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    by_week = [sum((3500 - n) // 7 == week for n in done) for week in range(500)]
    assert on_target(diary.uid, "workouts", over="all") == [
        f"Workout target met in {sum(n >= 2 for n in by_week)} of 500 weeks: 2 workouts or more a week from 7 Feb 2017."]


# ================================================================ where else it is said

def test_two_times_each_have_their_count(diary, sets):
    sets(diary.uid, 80, protein=120)
    sets(diary.uid, 6, protein=150)
    eats(diary, range(1, 57), lambda n: 130)
    [told] = says(diary.uid, "protein vs before", over="4w")
    assert [x for x in told if " target " in x] == [
        "Protein target met on 21 of 27 days from 20 Nov to 17 Dec: 120 g or more from 28 Sep, then 150 g or more from 11 Dec.",
        "Protein target met on 28 of 28 days from 23 Oct to 19 Nov: 120 g or more from 28 Sep."]


def test_two_times_of_workouts_go_by_their_own_weeks(diary, sets, said):
    sets(diary.uid, 80, workouts=3)
    trains(diary, 3, 3, 1, 3, 3, 3, 0, 0)
    said(training={ago(n): "rest" for n in range(49, 56)})
    [told] = says(diary.uid, "workouts vs before", over="4w")
    assert [x for x in told if " target " in x] == [
        "Workout target met in 2 of 3 weeks from 20 Nov to 17 Dec: 3 workouts or more a week from 28 Sep.",
        THIS_WEEK + "3 workouts so far, and the target is met.",
        "Workout target met in 2 of 3 weeks from 23 Oct to 19 Nov: 3 workouts or more a week from 28 Sep."]


def test_a_comparison_of_days_says_it_of_the_thing_asked_about(diary, sets):
    sets(diary.uid, 80, food=2000)
    for n in range(1, 57):
        diary.eat(ago(n), 1900 if n % 2 else 2100)
        if n % 2:
            diary.lift(ago(n), ("Bench Press", 60, 5))
    diary.save()
    [told] = says(diary.uid, "food by workouts", over="12w")
    assert told.count("Calorie target met on 28 of 56 days: 2,000 kcal or less from 28 Sep.") == 1


def test_the_page_of_trends_says_it_beside_its_lines(site, sets):
    client, _, uid, _ = site
    diary = Diary(uid)
    sets(uid, 80, food=2000, workouts=3, cardio=90)
    trains(diary, 3, 3, 3, 3)
    for n in range(1, 21):
        diary.eat(ago(n), 1900 if n % 4 else 2100)
        diary.cardio(ago(n), "Outdoor Run", 20)
    diary.save()
    want = ["Calorie target met on 15 of 20 days: 2,000 kcal or less from 28 Sep.",
            "Workout target met in 3 of 3 weeks: 3 workouts or more a week from 28 Sep.",
            "Cardio target met in 2 of 3 weeks: 90 min or more a week from 28 Sep."]
    [told] = says(uid, "trends")
    page = " ".join(main_of(opened(client, "/view?show=trends")).text().split())
    for sentence in want:
        assert told.count(sentence) == 1 and page.count(sentence) == 1, sentence


def test_a_page_and_its_answer_say_the_same_of_a_target(site, sets):
    client, _, uid, _ = site
    diary = Diary(uid)
    sets(uid, 60, protein=120)
    sets(uid, 6, protein=150)
    eats(diary, range(1, 21), 130)
    [sentence] = on_target(uid, "protein")
    for query in ("show=protein&over=4w", "show=protein~workouts&over=4w", "show=protein~workouts,protein&over=4w"):
        page = " ".join(main_of(opened(client, f"/view?{query}")).text().split())
        assert page.count(sentence) == 1, query


# ================================================================ the rule by itself, against a second way of counting

def test_the_count_is_the_same_worked_out_day_by_day(diary, sets):
    """A year of changes, clears and gaps: each day against the target its own page gives."""
    for n, grams in ((360, 100), (300, 140), (222, None), (180, 120), (90, 160), (31, 130), (3, None), (1, 125)):
        sets(diary.uid, n, protein=grams)
    eats(diary, [n for n in range(1, 364) if n % 7], lambda n: 90 + n * 37 % 90)
    [told] = on_target(diary.uid, "protein", over="1y")
    met = judged = without = 0
    with db.new_session() as s:
        held = targets.held(s, s.get(User, diary.uid), DAY)
        for n in [n for n in range(1, 364) if n % 7]:
            aim = held.on(ago(n))["protein_target_g"]
            without += aim is None
            judged += aim is not None
            met += aim is not None and 90 + n * 37 % 90 >= aim
    assert told.startswith(f"Protein target met on {met} of {judged} days, with no target on the other {without}: ")
    assert told.endswith("after 5 others.")


def test_weeks_are_the_ones_the_average_goes_by():
    first = date(2020, 1, 1)
    trained = {first + timedelta(days=n) for n in (0, 8, 30)}
    known = trends.known(trained, set(), first, first + timedelta(days=32))
    assert [(a - first).days for a, _ in known] == [0, 7, 28] and known[-1][1] == first + timedelta(days=32)
    assert trends.week_blocks(trained, set(), first, first + timedelta(days=32)) == (5, 3, 19)


# ================================================================ the question that showed it

def test_the_made_up_person_of_the_evals_hit_their_protein_on_17_of_23_days(diary, switched):
    from evals import figures
    today = date(2026, 12, 25)
    figures.build(diary.uid, today)
    switched[1][0] = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
    with db.new_session() as s:
        assert users.today_for(s.get(User, diary.uid)) == today
    changed = today - timedelta(days=figures.TARGET_CHANGED)
    known = figures.known(today)["protein_days"]
    [told] = [x for x in says(diary.uid, "protein", over="4w")[0] if " target " in x]
    assert (known, changed) == (17, date(2026, 12, 11))
    assert today - timedelta(days=figures.DAYS) == date(2026, 3, 20)  # the first target
    assert told == "Protein target met on 17 of 23 days: 120 g or more from 20 Mar, then 150 g or more from 11 Dec."

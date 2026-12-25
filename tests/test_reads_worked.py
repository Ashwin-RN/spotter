"""The answers of the sums (contract figures-phase-3, 3g): the usual range, calories for a rate, the weekend against the week,
per kilo of body weight, metres per heartbeat and race time, each read from a record worked out by hand. The record is in the
stores the site uses. No network, no clock but the test's: today is Thursday 17 December 2026."""
import time
from dataclasses import replace
from datetime import date

import pytest

from app import charts, db, pieces, users
from app.models import User
from app.fitness_store import ActivityCardio
from app.services import page_reads, reads_worked as sums, trends
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures

PULSE, LOSE, WEEKEND = "resting-heart-rate~usual-range", "food~rate:-0.5", "food~weekend-and-week"
PROTEIN, BENCH, BEAT, RACE = "protein~per-kilo", "lift:bench-press~per-kilo", "activity:run~per-beat", "activity:run~race:10"
READERS = {"usual-range": sums.usual_range, "rate": sums.calories_for_rate, "weekend-and-week": sums.weekend_and_week,
           "per-kilo": sums.per_kilo, "per-beat": sums.per_beat, "race": sums.race_time}
EVERY = (PULSE, LOSE, WEEKEND, PROTEIN, BENCH, BEAT, RACE)


def read(uid, name, *, over=None, on=None) -> pieces.Read:
    thing, _, by = name.partition("~")
    plain = pieces._want(thing)
    with db.new_session() as s:
        user = s.get(User, uid)
        m = page_reads._Moment(s, user, pieces.Ask((plain,), (), on, over, (), False, None, False), users.today_for(user))
        [found] = READERS[by.partition(":")[0]](m, replace(plain, by=by))
    assert pieces.read_name(found) == name
    said = " ".join(found.says + found.rest).lower()
    assert found.says and all(g["text"].lower() in said for g in found.groups or ())  # the picture and the words are of one working
    return found


def says(uid, name, **when) -> list[str]:
    """All it says: the answer, then what stands beside it."""
    found = read(uid, name, **when)
    return [*found.says, *found.rest]


def units(diary, weight="lb", distance="mi"):
    with db.session_scope() as s:
        user = s.get(User, diary.uid)
        user.weight_unit, user.distance_unit = weight, distance


def run(diary, day, minutes, km=None, bpm=None, activity="Outdoor Run"):
    diary._add(ActivityCardio(user_id=diary.uid, date=day, exercise_id=diary.ids[activity], minutes=minutes, distance_km=km,
                              avg_hr=bpm, notes="", logged_by="claude", dedupe_key="made up"))


def eat(diary, days, kcal=2500, protein=160):
    for n in days:
        diary.eat(ago(n), kcal, protein=protein)


def weigh(diary, days, kg=80):
    for n in days:
        diary.weigh(ago(n), kg)


# 28 days in order of size: 48, 49, 52, 55 on 22 days, 58, 60, 61. The 3rd lowest is 52, the 3rd highest 58, and 24 are in it.
BEATS = {3: 48, 9: 60, 11: 52, 14: 49, 17: 58, 22: 61}


def pulse(diary, days=range(1, 29)):
    for n in days:
        diary.measure(ago(n), "resting_hr", BEATS.get(n, 55))


# ------------------------------------------------ the usual range

def test_the_usual_range_is_said_as_what_was_with_today_beside_it(diary):
    pulse(diary)
    diary.measure(DAY, "resting_hr", 61)
    found = read(diary.save().uid, PULSE)
    assert found.says == (
        "Resting heart rate, usual range: between 52 bpm and 58 bpm on 24 of your last 28 logged days, 19 Nov to 16 Dec.",
        "Today 61 bpm, above it.")
    days, now = found.groups
    assert (days["low"], days["high"], days["days"], now["points"]) == (52, 58, 28, [(DAY, 61, "61 bpm")])
    assert "lowest 48\u00a0bpm, highest 61\u00a0bpm." in charts.bars_svg(found.groups, found.said, found.small)


@pytest.mark.parametrize("today, stands", [(59, "above it"), (58, "inside it"), (52, "inside it"), (51, "below it")])
def test_today_is_over_the_range_only_past_its_end(diary, today, stands):
    pulse(diary)
    diary.measure(DAY, "resting_hr", today)
    assert says(diary.save().uid, PULSE)[1] == f"Today {today} bpm, {stands}."


def test_the_range_goes_by_the_figures_as_they_are_said(diary):
    """79.99 and 80 kg are both 176.35 lb, so a person in lb is told that today is inside, and never below its own figure."""
    units(diary)
    weigh(diary, range(1, 29))
    diary.weigh(DAY, 79.99)
    assert says(diary.save().uid, "weight~usual-range")[1] == "Today 176.35 lb, inside it."


def test_19_days_are_one_short_and_20_are_a_range(diary):
    pulse(diary, range(1, 20))
    assert says(diary.save().uid, PULSE) == [
        "Resting heart rate, usual range: 19 of the 20 days it takes, in the 28 days before today."]
    pulse(diary, [20])
    assert "of your last 20 logged days, 27 Nov to 16 Dec." in says(diary.save().uid, PULSE)[0]


def test_the_days_before_a_break_are_in_no_range(diary):
    pulse(diary, [*range(1, 5), 27, 28, *range(29, 60)])
    assert "4 of the 20 days it takes" in says(diary.save().uid, PULSE)[0]


def test_days_in_a_row_outside_are_stated_and_called_nothing(diary):
    pulse(diary, range(3, 40))
    for n in range(3):
        diary.measure(ago(n), "resting_hr", 70)
    assert says(diary.save().uid, PULSE)[1:] == [
        "Today 70 bpm, above it.", "3 days in a row were above the usual range as it stood on each, 15 to 17 Dec."]


def test_a_day_of_food_that_can_still_grow_is_over_the_range_or_not_judged(diary):
    eat(diary, range(1, 29), 2000)
    diary.eat(DAY, 900)
    uid = diary.save().uid
    assert says(uid, "food~usual-range") == [
        "Food, usual range: 2,000 kcal on 28 of your last 28 logged days, 19 Nov to 16 Dec.", "Today 900 kcal so far."]
    diary.eat(DAY, 1200)
    diary.save()
    assert says(uid, "food~usual-range")[1] == "Today 2,100 kcal so far, above it."


# ------------------------------------------------ calories for a rate

def steady(diary, days=range(21)):
    """2,500 kcal a day and no change in weight: 2,500 keeps it steady."""
    eat(diary, days)
    weigh(diary, range(28))
    return diary.save()


def test_a_rate_is_a_place_to_start_from_the_steady_figure(diary):
    uid = steady(diary).uid
    assert trends.get_trends(uid)["maintenance"]["kcal"] == 2500
    assert says(uid, LOSE) == [
        "Calories to lose 0.5 kg a week: about 1,950 kcal a day, a place to start.",
        "About 2,500 kcal a day keeps your weight steady, from 20 days of food, 27 Nov to 17 Dec.",
        "Left out: today, not over yet.",
        "Look again after 4 weeks: weight often falls faster than this in the first month, then slower."]
    assert says(uid, "food~rate:0.25")[0] == "Calories to gain 0.25 kg a week: about 2,780 kcal a day, a place to start."
    assert says(uid, "food~rate:0.25")[-1] == "Look again after 4 weeks."


def test_a_steady_figure_is_get_trends_own_on_a_record_that_moves(diary):
    for n in range(40):
        diary.eat(ago(n), 2200 + n * 37 % 500)
        diary.weigh(ago(n), round(80 - .03 * n + n * 7 % 5 / 10, 2))
    uid = diary.save().uid
    kcal = trends.get_trends(uid)["maintenance"]["kcal"]
    assert says(uid, LOSE)[1].startswith(f"About {round(kcal, -1):,} kcal a day keeps your weight steady")


def test_one_day_of_food_short_there_is_no_rate_and_the_answer_says_what_get_trends_does(diary):
    uid = steady(diary, range(1, 14)).uid
    note = trends.get_trends(uid)["maintenance_note"]
    assert says(uid, LOSE) == ["Calories to lose 0.5 kg a week: no figure yet.", note]
    assert note == "Needs food logged on 1 more of the last 21 days."


def test_after_a_break_a_rate_waits_for_a_weight_on_both_sides(diary):
    eat(diary, [*range(15), *range(165, 200)])
    weigh(diary, [*range(15), *range(165, 200)])
    assert says(diary.save().uid, LOSE)[1] == "Needs weigh-ins in the last 7 days and around 21 days ago."


@pytest.mark.parametrize("kcal, a_week, words", [
    (2500, -0.81, ["Spotter gives none for a loss of over 1% of body weight a week, which is about 0.8 kg a week now."]),
    (1700, -0.5, ["It comes out under 1,200 kcal a day, and Spotter gives none that low."]),
    (1700, -0.9, ["Spotter gives none for a loss of over 1% of body weight a week, which is about 0.8 kg a week now.",
                  "It comes out under 1,200 kcal a day, and Spotter gives none that low."])])
def test_no_figure_for_a_fast_loss_or_a_low_one(diary, kcal, a_week, words):
    eat(diary, range(21), kcal)
    weigh(diary, range(28))
    found = says(diary.save().uid, f"food~rate:{a_week}")
    assert found[0].endswith(" a week: no figure.") and found[1:] == words


@pytest.mark.parametrize("kcal, said", [(2040, True), (2060, False)])
def test_every_figure_under_1500_says_who_is_to_say(diary, kcal, said):
    eat(diary, range(21), kcal)
    weigh(diary, range(28))
    sentence = "Under 1,500 a day for a man, or 1,200 for a woman, is for a doctor to say."
    assert (read(diary.save().uid, LOSE).says[-1] == sentence) is said


# ------------------------------------------------ the weekend against the week

def test_a_weekend_is_set_against_the_week_and_the_steady_figure(diary):
    """27 Nov to 16 Dec: weekends 28, 29 Nov, 5, 6, 12, 13 Dec at 3,000, and 14 other days at 2,000. 46,000 over 20 days is
    2,300 a day, at a weight that stands still."""
    for n in range(21):
        diary.eat(ago(n), 3000 if ago(n).weekday() >= 5 else 2000)
    weigh(diary, range(28))
    found = read(diary.save().uid, WEEKEND)
    assert found.says == (
        "Food, weekend against the week: 1,000 kcal a day more on weekend days, 27 Nov to 17 Dec.",
        "About 2,300 kcal a day keeps your weight steady: the weekend days are 700 kcal over it, the other days 300 kcal under it.")
    assert found.rest == ("3,000 kcal a day on 6 weekend days, 2,000 kcal a day on 14 other days.", "Left out: today, not over yet.")
    assert [(g["value"], g["days"]) for g in found.groups] == [(3000, 6), (2000, 14)]
    assert "bar-average" in charts.bars_svg(found.groups, found.said, found.small)


def test_4_weekend_days_are_one_short(diary):
    eat(diary, [n for n in range(1, 21) if ago(n) not in (date(2026, 11, 28), date(2026, 11, 29))])
    found = read(diary.save().uid, WEEKEND)
    assert found.says == ("Food, weekend against the week: 4 of the 5 weekend days it takes, 27 Nov to 17 Dec.",)
    assert found.groups is None


def test_a_weekend_with_no_steady_figure_says_what_that_lacks(diary):
    """Back for 19 days after 5 months, with no weigh-in since."""
    eat(diary, [*range(1, 20), *range(165, 200)])
    weigh(diary, range(165, 200))
    found = says(diary.save().uid, WEEKEND)
    assert "the same on weekend days as on the others" in found[0]
    assert found[2] == "2,500 kcal a day on 6 weekend days, 2,500 kcal a day on 13 other days."
    assert found[1] == ("What keeps your weight steady is not known yet. Needs weigh-ins in the last 7 days and around 21 days "
                        "ago.")


# ------------------------------------------------ per kilo of body weight

def test_protein_per_kilo_goes_by_the_weight_of_each_day(diary):
    """160 g on 10 days at 80 kg is 2 g, and on 5 days, over 7 weigh-ins of 100 kg alone, 1.6 g: 28 over 15 days is 1.87 g."""
    eat(diary, [*range(1, 11), *range(60, 65)])
    weigh(diary, range(17))
    weigh(diary, range(60, 71), 100)
    found = read(diary.save().uid, PROTEIN)
    assert found.says == ("Protein per kg of body weight: 1.87 g a day on average, over 15 days, 25 Sep to 17 Dec.",)
    [(_, marks)] = found.series
    assert {words for _, number, words in marks if number is not None} == {"2 g", "1.6 g"}
    assert any(number is None for _, number, _ in marks)  # the record broke off between the two, and so does the line


def test_per_kilo_names_which_is_missing(diary):
    eat(diary, range(1, 5))
    weigh(diary, [1])
    uid = diary.save().uid
    assert says(uid, PROTEIN) == [
        "Protein per kg of body weight: 4 of the 5 whole days of food and 1 of the 4 days with a recent weigh-in it takes, in "
        "these 12 weeks.", "A weigh-in counts for its day and the 6 days after it."]
    eat(diary, [5])
    weigh(diary, [6])
    diary.save()
    assert says(uid, PROTEIN) == ["Protein per kg of body weight: 2 g a day on average, over 5 days, 25 Sep to 17 Dec."]


def test_days_with_no_recent_weight_are_in_no_average_and_counted(diary):
    eat(diary, range(1, 16))
    weigh(diary, [8])
    assert says(diary.save().uid, PROTEIN)[1] == (
        "8 days have no recent weigh-in. A weigh-in counts for its day and the 6 days after it.")


def test_a_meal_is_of_the_days_it_was_logged_on(diary):
    """Breakfast on 6 of 10 days, 40 g at 80 kg: 0.5 g. The days with none are not days of 0."""
    for n in range(1, 11):
        diary.eat(ago(n), 600, meal="dinner", protein=100)
        if n > 4:
            diary.eat(ago(n), 300, meal="breakfast", protein=40)
    weigh(diary, range(1, 11))
    uid = diary.save().uid
    assert says(uid, "protein~per-kilo:breakfast")[0] == (
        "Protein at breakfast per kg of body weight: 0.5 g a day on average, over 6 days, 25 Sep to 17 Dec.")
    assert "0 of the 5 whole days of food" in says(uid, "protein~per-kilo:lunch")[0]


def test_a_lift_is_so_many_times_the_weight_of_its_day(diary):
    for n, kg in ((40, 90), (20, 100), (2, 96)):  # one rep each, so the estimated max is the weight
        diary.lift(ago(n), ("Bench Press", kg, 1))
    weigh(diary, [40, 20, 21, 2])
    diary.lift(ago(60), ("Bench Press", 80, 1))
    found = read(diary.save().uid, BENCH)
    assert found.says == (
        "Bench Press by body weight: 1.25 times on 27 Nov, the most in these 12 weeks: estimated max 100 kg at 80 kg.",
        "The latest is 1.2 times on 15 Dec.")
    assert found.rest == (
        "1 day has no recent weigh-in. A weigh-in counts for its day and the 6 days after it.",)
    assert [number for _, number, _ in found.series[0][1]] == [1.13, 1.25, 1.2]


def test_a_weigh_in_counts_for_a_lift_of_the_6_days_after_it(diary):
    weigh(diary, [10])
    for n in (4, 3):
        diary.lift(ago(n), ("Bench Press", 100, 1))
    found = says(diary.save().uid, BENCH)
    assert "1.25 times on 13 Dec" in found[0] and found[1].startswith("1 day has no recent weigh-in.")


def test_a_lift_with_no_weigh_in_near_it_says_so_and_one_of_reps_has_no_figure(diary):
    diary.lift(ago(3), ("Bench Press", 90, 1), ("Pull-Up", 0, 8))
    weigh(diary, [10])
    uid = diary.save().uid
    assert says(uid, BENCH)[0] == (
        "Bench Press by body weight: 0 of the 1 day with a recent weigh-in it takes, in these 12 weeks.")
    assert says(uid, "lift:pull-up~per-kilo") == [
        "Pull-Up by body weight: no figure, since this lift goes by its most reps, which is no weight lifted."]


# ------------------------------------------------ metres per heartbeat

def test_two_stretches_of_runs_each_have_their_own_figure(diary):
    """5 km in 25 minutes at 160 is 200 / 160, 1.25 m a beat. 5 km in 25 at 125 is 1.6. A run too short, one with no heart
    rate and one with no distance are in neither."""
    for n in (10, 20, 30):
        run(diary, ago(n), 25, 5, 125)
        run(diary, ago(n + 84), 25, 5, 160)
    for more in ((19, 5, 150), (30, 6, None), (30, None, 150)):
        run(diary, ago(5), *more)
    found = read(diary.save().uid, BEAT)
    assert found.says == (
        "Running, metres per heartbeat: 0.35 m more over 25 Sep to 17 Dec than over 3 Jul to 24 Sep.",
        "Heat, hills and wind can each move it, and are not counted in.")
    assert found.rest == (
        "1.6 m on 3 runs, 25 Sep to 17 Dec, and 1.25 m on 3 runs, 3 Jul to 24 Sep.",
        "A run counts with 20 minutes or more, a distance and an average heart rate. Left out: 3 other runs.")
    assert [g["value"] for g in found.groups] == [1.6, 1.25]


def test_a_stretch_one_run_short_says_how_many_there_are(diary):
    for n in (10, 20):
        run(diary, ago(n), 25, 5, 125)
    uid = diary.save().uid
    found = read(uid, BEAT)
    assert found.says[0] == ("Running, metres per heartbeat: 2 of the 3 runs it takes, 25 Sep to 17 Dec, and 0 of the 3 runs it "
                             "takes, 3 Jul to 24 Sep.")
    assert found.groups is None
    run(diary, ago(200), 25, 5, 160)  # after a break of 6 months
    run(diary, ago(201), 25, 5, 160)
    run(diary, ago(30), 25, 5, 125)
    diary.save()
    assert says(uid, BEAT)[0].startswith("Running, metres per heartbeat: 1.6 m on 3 runs, 25 Sep to 17 Dec, and 0 of the 3")
    assert says(uid, BEAT, over="all")[0] == "Running, metres per heartbeat: 1.46 m on 5 runs, 30 May to 17 Dec."


# ------------------------------------------------ race time

def test_a_race_time_goes_by_the_best_run_of_12_weeks(diary):
    """5 km in 25 minutes is 25 x 2 to the power 1.07, 52.4858 minutes, over 10 km, and x 8.44 to the same
    power, 244.978 minutes, over 42.2 km. The faster run is 13 weeks old, and a ride
    is no run."""
    run(diary, ago(12), 25, 5)
    run(diary, ago(6), 27, 5)
    run(diary, ago(91), 20, 5)
    diary.cardio(ago(3), "Outdoor Cycling", 15, 10)
    uid = diary.save().uid
    assert says(uid, RACE) == [
        "Running, race time over 10 km: about 52:29.",
        "It goes by the best run of 5 km to 21.1 km in 12 weeks: 5 km in 25:00 on 5 Dec."]
    marathon = says(uid, "activity:run~race:42.2")
    assert marathon[0] == "Running, race time over 42.2 km: about 4:04:59."
    assert marathon[-1] == "Half of marathon runners take 10 minutes or more longer than this rule says."
    assert says(uid, "activity:outdoor-cycling~race:10") == [
        "Outdoor Cycling, race time over 10 km: Spotter works this out for running alone."]


@pytest.mark.parametrize("km, minutes", [(4.9, 24), (21.2, 120), (None, 30)])
def test_no_run_of_5_to_21_1_km_is_said(diary, km, minutes):
    run(diary, ago(5), minutes, km)
    assert says(diary.save().uid, RACE) == ["Running, race time over 10 km: no figure.",
                                            "No run of 5 km to 21.1 km in 12 weeks."]


def test_a_race_under_5_km_gets_no_figure(diary):
    run(diary, ago(5), 25, 5)
    uid = diary.save().uid
    assert says(uid, "activity:run~race:3") == [
        "Running, race time over 3 km: no figure. Spotter gives a race time from 5 km up, since the rule has no proof behind it "
        "under that."]
    assert "about 24:57" in says(uid, "activity:run~race:4.99")[0]  # 3.1 miles, as it is kept


# ------------------------------------------------ every one of them

def whole(diary, moved=0):
    """A record with something for every answer. moved: days its latest entries are dated ahead of today."""
    for n in range(1, 40):
        diary.eat(ago(n), 2500, protein=160)
        diary.weigh(ago(n), 80)
        diary.measure(ago(n), "resting_hr", 55)
    diary.eat(ago(-moved), 800, protein=50)
    diary.weigh(ago(-moved), 80)
    diary.measure(ago(-moved), "resting_hr", 61)
    diary.lift(ago(-moved), ("Bench Press", 100, 1))
    for n in (30, 20, -moved):
        run(diary, ago(n), 25, 5, 125)
    return diary.save()


def test_nothing_logged_is_said_and_is_no_figure(diary):
    for name in EVERY:
        found = read(diary.uid, name)
        assert (found.state, found.says, found.groups, found.series) == ("empty", (found.piece.empty,), None, None)


def test_a_person_in_lb_and_miles_reads_no_other_unit(diary):
    units(whole(diary))
    uid = diary.uid
    assert says(uid, "food~rate:-0.45")[0] == "Calories to lose 1 lb a week: about 2,010 kcal a day, a place to start."
    assert says(uid, "food~rate:-0.9")[1].endswith("which is about 1.75 lb a week now.")
    assert says(uid, PROTEIN)[0].startswith("Protein per lb of body weight: 0.91 g a day on average, over 39 days")
    assert "1.25 times on 17 Dec" in says(uid, BENCH)[0] and says(uid, BENCH)[0].endswith("220.5 lb at 176.4 lb.")
    assert says(uid, "weight~usual-range")[0].startswith("Weight, usual range: 176.35 lb on 28 of your last 28 logged days")
    assert says(uid, RACE.replace("10", "16.09")) == [
        "Running, race time over 10 mi: about 1:27:19.",
        "It goes by the best run of 3.11 mi to 13.11 mi in 12 weeks: 3.11 mi in 25:00 on 17 Nov."]
    assert not any(f" {word}" in " ".join(says(uid, name)) for name in EVERY for word in ("kg", "km", "kilo"))


@pytest.mark.parametrize("name", EVERY)
def test_an_entry_dated_after_the_persons_day_is_todays(diary, make_user, name):
    """Logged on the 18th in Kiritimati, 14 hours ahead, by a person whose day is the 17th now."""
    whole(diary, moved=1)
    other = Diary(make_user(time_zone="UTC").id)
    whole(other)
    assert says(diary.uid, name) == says(other.uid, name)
    with db.session_scope() as s:
        s.get(User, diary.uid).time_zone = "Pacific/Kiritimati"
    assert "18 Dec" in " ".join(says(diary.uid, name)) or name in (RACE, PULSE)


def test_a_period_that_ended_is_read_as_it_stood(diary):
    whole(diary)
    assert says(diary.uid, PULSE, on=(ago(33), ago(10))) == [
        "Resting heart rate, usual range: 55 bpm on 28 of your last 28 logged days, 9 Nov to 6 Dec.",
        "On 7 Dec 55 bpm, inside it."]
    assert says(diary.uid, LOSE, on=(ago(33), ago(5)))[0] == (
        "Calories to lose 0.5 kg a week, as it stood on 12 Dec: about 1,950 kcal a day, a place to start.")
    run(diary, ago(110), 26, 5)
    diary.save()
    assert says(diary.uid, RACE, on=(ago(200), ago(100)))[1].endswith("5 km in 26:00 on 29 Aug.")


def test_nothing_says_why_or_that_it_will_last(diary):
    whole(diary)
    text = " ".join(x for name in EVERY for x in says(diary.uid, name)).lower()
    assert not any(word in text for word in ("because", "caused", "due to", "effect", "thanks to", "tends", "likely", "chance"))


def test_10_years_take_under_400_ms_an_answer(diary):
    for n in range(3650):
        for meal in ("breakfast", "lunch", "dinner"):
            diary.eat(ago(n), 800, meal=meal, protein=50)
        diary.weigh(ago(n), 80 + n % 7 / 10)
        diary.measure(ago(n), "resting_hr", 50 + n % 9)
        if n % 3 == 0:
            diary.lift(ago(n), ("Bench Press", 60 + n % 40, 5))
            run(diary, ago(n), 30, 5 + n % 5, 140 + n % 9)
    uid = diary.save().uid
    took = {}
    for name in (*EVERY, "food~usual-range"):
        times = []
        for _ in range(3):
            began = time.perf_counter()
            assert read(uid, name).state == "ready"
            times.append(time.perf_counter() - began)
        took[name] = round(min(times), 3)
    print(took)
    assert max(took.values()) < .4, took

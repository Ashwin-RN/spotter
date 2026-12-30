"""app/worked.py: calories for a rate, the weekend, per kilo, metres per heartbeat and race time, on records worked out by
hand, and what to eat to reach a goal, for made-up people. No database, no clock."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app import chance, metrics, worked
from app.formatting import LB, MI
from app.usual import Count, Short
from app.worked import Beats, ByWeight, Run, Side

TODAY = date(2026, 6, 28)  # a Sunday


def back(n: int) -> date:
    return TODAY - timedelta(days=n)


def every(days, value) -> dict[date, float]:
    return {back(n): value for n in days}


def keeps(eaten: dict, weigh_ins: list) -> dict | None:
    return metrics.maintenance(list(eaten.items()), weigh_ins, TODAY)


LEVEL = [(back(n), 80.0) for n in range(28)]
FALLING = [(back(n), 79.4 if n < 7 else 80.0) for n in range(28)]  # 0.6 kg in 21 days


# ------------------------------------------------ calories for a rate

@pytest.mark.parametrize("weigh_ins, kg_a_week, kcal", [
    (LEVEL, 0, 2500), (LEVEL, -0.5, 1950), (LEVEL, 0.25, 2775),
    (FALLING, 0, 2720), (FALLING, -0.5, 2170),  # 2,500 eaten and 0.6 kg x 7,700 / 21 days lost: 2,720 keeps it steady
])
def test_a_rate_is_the_steady_figure_and_1100_kcal_a_kg_a_week(weigh_ins, kg_a_week, kcal):
    found = worked.for_rate(keeps(every(range(21), 2500), weigh_ins), 80, kg_a_week)
    assert (found.kcal, found.refused, found.notes) == (kcal, (), ())
    assert found.steady == kcal - 1100 * kg_a_week


def test_one_day_of_food_short_there_is_no_rate_and_1h_says_what_is_missing():
    eaten = every(range(1, 14), 2500)
    assert worked.for_rate(keeps(eaten, LEVEL), 80, -0.5) == Short((Count(worked.STEADY, 0, 1),))
    assert metrics.maintenance_gap(list(eaten.items()), LEVEL, TODAY) == "Needs food logged on 1 more of the last 21 days."
    assert worked.for_rate(keeps(every(range(1, 15), 2500), LEVEL), 80, -0.5).kcal == 1950


def test_a_rate_after_a_break_waits_for_weigh_ins_on_both_sides_of_the_21_days():
    """Back for 15 days after 5 months: the weight from before the break is no start to measure a change from."""
    eaten = {**every(range(165, 200), 3000), **every(range(15), 2500)}
    weighed = [(back(n), 80.0) for n in (*range(165, 200), *range(15))]
    assert worked.for_rate(keeps(eaten, weighed), 80, -0.5) == Short((Count(worked.STEADY, 0, 1),))


@pytest.mark.parametrize("body, a_week, fast", [
    (80, -0.8, False), (80, -0.81, True), (80, 2, False),
    (70, -0.7, False), (55, -0.55, False), (57, -0.57, False), (Decimal("70"), Decimal("-0.71"), True),
    (round(181 * LB, 2), -1.81 * LB, False), (round(181 * LB, 2), -1.82 * LB, True),  # 1% of 181 lb is 1.81 lb
])
def test_a_loss_of_over_1_percent_of_body_weight_a_week_gets_no_figure(body, a_week, fast):
    found = worked.for_rate({"kcal": 3500}, body, a_week)
    assert found.refused == ((worked.TOO_FAST,) if fast else ())
    assert (found.kcal is None) is fast
    assert found.fastest == pytest.approx(float(body) / 100)


@pytest.mark.parametrize("steady, kcal, notes", [
    (1749, None, ()), (1750, 1200, (worked.DOCTOR,)), (2049, 1499, (worked.DOCTOR,)), (2050, 1500, ())])
def test_nothing_under_1200_and_a_sentence_under_1500(steady, kcal, notes):
    found = worked.for_rate({"kcal": steady}, 80, -0.5)
    assert (found.kcal, found.notes) == (kcal, notes)
    assert found.refused == (() if kcal else (worked.TOO_LOW,))


def test_a_low_figure_is_low_whichever_way_the_weight_is_to_go():
    assert worked.for_rate({"kcal": 1100}, 40, 0).refused == (worked.TOO_LOW,)
    assert worked.for_rate({"kcal": 1300}, 40, 0.1) == worked.Rate(1410, 1300, (), 0.4, (worked.DOCTOR,))


def test_both_reasons_are_given():
    assert worked.for_rate({"kcal": 2000}, 60, -1).refused == (worked.TOO_FAST, worked.TOO_LOW)


def test_the_two_sentences_are_the_contract_s():
    assert worked.DOCTOR == "Under 1,500 a day for a man, or 1,200 for a woman, is for a doctor to say."
    assert worked.MARATHON == "Half of marathon runners take 10 minutes or more longer than this rule says."


# ------------------------------------------------ what to eat to reach a goal, and the ways to it

WEDNESDAY = date(2026, 12, 30)
WOBBLE = [0, .4, -.3, .2, -.4, .3, -.2]  # adds up to 0 over any 7 days, so both averages of the steady figure are free of it


def ago(n: int) -> date:
    return WEDNESDAY - timedelta(days=n)


def scale(kg, change=0.0, days=range(28)) -> list:
    """A weigh-in each morning. change: kg over the 21 days."""
    return [(ago(n), round(kg - change * n / 21 + WOBBLE[n % 7], 1)) for n in days]


def person(food=2500, week=None, kg=80.0, goal=77.0, pace=-0.3, met=3.8, easy=0, change=0.0, days=range(7), weighed=None):
    """What a made-up person is told. food: a day over the 21 days, week: over the last 7, on days of them."""
    weigh_ins = scale(kg, change) if weighed is None else weighed
    steady = metrics.maintenance([(ago(n), food) for n in range(21)], weigh_ins, WEDNESDAY)
    eaten = {ago(n): food if week is None else week for n in days} | {ago(n): food for n in range(7, 21)}
    return worked.to_goal(steady, eaten, weigh_ins, WEDNESDAY, kg, goal, pace, met, easy)


FOOD, MOVEMENT, BOTH = worked.BY_FOOD, worked.BY_MOVEMENT, worked.BY_BOTH


def test_80_kg_who_runs_40_minutes_a_week_has_3_ways():
    found = person(met=9.3, easy=80)
    assert (found.case, found.kcal, found.steady, found.need, found.eats, found.notes) == (worked.WAYS, 2150, 2500, 2170, 2500, ())
    assert found.ways == (
        worked.Way(FOOD, 2150, 0, date(2027, 3, 6)),
        worked.Way(MOVEMENT, 2500, 110, date(2027, 5, 5), date(2027, 9, 9)),
        worked.Way(BOTH, 2300, 100, date(2027, 3, 3), date(2027, 3, 21)))


def test_55_kg_who_walks_stops_at_1200_and_at_300_minutes():
    found = person(1400, kg=55, goal=52, easy=60)
    assert (found.kcal, found.need, found.notes) == (1200, 1070, (worked.DOCTOR,))
    assert found.ways == (
        worked.Way(FOOD, 1200, 0, date(2027, 4, 24)),
        worked.Way(MOVEMENT, 1400, 240, date(2027, 9, 6), date(2028, 5, 13)),
        worked.Way(BOTH, 1200, 240, date(2027, 3, 19), date(2027, 4, 2)))


def test_a_gain_is_food_alone():
    found = person(kg=70, goal=72, pace=0.25)
    assert (found.kcal, found.ways) == (2800, (worked.Way(FOOD, 2800, 0, date(2027, 2, 19)),))


def test_a_gain_that_goes_too_fast_is_told_to_eat_less_and_never_to_move_more():
    found = person(2500, 3200, kg=70, goal=72, pace=0.25)
    assert (found.need, found.kcal, [one.way for one in found.ways]) == (2780, 2800, [FOOD])


def test_a_gap_inside_the_swings_is_nothing_to_change():
    found = person(2200, kg=78.6, goal=77, pace=-0.2, change=-0.87)
    assert (found.case, found.kcal, found.steady, round(found.swings), found.ways) == (worked.NO_CHANGE, 2200, 2526, 113, ())


def test_300_minutes_already_leave_the_food_way_alone():
    assert [one.way for one in person(met=8, easy=480).ways] == [FOOD]


def test_under_1200_a_day_the_figure_is_1200_and_there_is_no_way():
    found = person(1100, kg=55, goal=52, easy=60)
    assert (found.case, found.kcal, found.ways) == (worked.UNDER_LOWEST, 1200, ())


def test_at_both_limits_is_not_nothing_to_change():
    found = person(1200, kg=55, goal=52, easy=300, change=0.3)
    assert (found.case, found.kcal, found.ways) == (worked.AT_LIMITS, 1200, ())
    assert worked.AT_LIMITS != worked.NO_CHANGE


def test_with_no_pace_the_figure_is_what_holds_the_weight():
    found = person(goal=None, pace=None)
    assert (found.case, found.kcal, found.ways) == (worked.HOLDS, 2500, ())


@pytest.mark.parametrize("days, case, kcal", [(range(3), worked.TOO_LITTLE, 2170), (range(4), worked.TOO_LITTLE, 2170),
                                              (range(5), worked.WAYS, 2150)])
def test_a_way_takes_food_on_5_of_the_last_7_days(days, case, kcal):
    found = person(2500, 2300, days=days)
    assert (found.case, found.kcal, bool(found.ways)) == (case, kcal, case == worked.WAYS)


def test_a_way_takes_5_weigh_ins_and_what_the_goal_needs_is_never_said_under_1200():
    few = [(ago(n), 55.0) for n in (0, 1, 22, 23)]
    found = person(1400, kg=55, goal=52, weighed=few)
    assert (found.case, found.kcal, found.need) == (worked.TOO_LITTLE, 1200, 1070)
    assert person(1400, kg=55, goal=52, weighed=[*few, (ago(10), 55.0)]).case == worked.WAYS


def test_with_the_steady_figure_not_known_nothing_else_is_said():
    assert worked.to_goal(None, {}, [], WEDNESDAY, 80, 77, -0.3, 3.8, 0) == worked.Calories(worked.NOT_KNOWN)


def test_the_cases_are_all_told_apart():
    cases = [worked.NOT_KNOWN, worked.HOLDS, worked.TOO_LITTLE, worked.UNDER_LOWEST, worked.NO_CHANGE, worked.AT_LIMITS, worked.WAYS]
    assert len(set(cases)) == 7


def test_a_step_once_taken_is_not_taken_again():
    """2 weeks on 2,500 and 1 on 2,150: the average is still 2,383, and the last 7 days are where the goal needs them."""
    assert person(2500).kcal == 2150
    assert person(2500, 2150).case == worked.NO_CHANGE


def test_a_day_that_does_not_count_is_in_neither_side():
    assert person(2500, 2300, days=(0, 2, 3, 5, 6)).eats == 2300


def test_a_step_never_goes_past_what_keeps_the_weight_steady():
    """They lose faster than a slow goal needs. 2,500 would hold their weight, so the step is to 2,450."""
    found = person(2500, 2200, goal=79, pace=-0.01)
    assert (found.need, found.kcal, [one.way for one in found.ways]) == (2490, 2450, [FOOD])


def test_a_way_with_minutes_is_left_out_where_half_of_them_never_reach_the_goal():
    """They eat 700 a day over what keeps their weight steady, so no minutes alone get them there."""
    found = person(2500, 3200, met=9.3)
    assert MOVEMENT not in [one.way for one in found.ways]
    assert all(one.late is not None and one.late > one.day for one in found.ways if one.minutes)


def test_no_day_is_later_than_a_goal_can_be_set_for():
    found = person(1220, kg=150, goal=70, pace=-1.0, easy=300)
    assert (found.case, found.kcal, found.ways) == (worked.AT_LIMITS, 1220, ())


def test_every_figure_of_a_way_is_a_step_and_inside_its_limit():
    for food in range(1200, 4000, 70):
        for easy in (0, 45, 200, 295):
            for met in (3.8, 9.3):
                found = person(food, met=met, easy=easy)
                for one in found.ways:
                    assert one.kcal >= worked.LOWEST and one.minutes % 10 == 0
                    assert easy + one.minutes * (2 if met >= worked.HARD else 1) <= worked.MOST_MINUTES or not one.minutes
                    assert one.kcal == found.eats or (found.eats - one.kcal) % 50 == 0 or one.kcal == worked.LOWEST


def test_what_there_is_too_little_of_is_named():
    few = [(ago(n), 55.0) for n in (0, 1, 22, 23)]
    assert person(1400, kg=55, goal=52, weighed=few).short == (Count(worked.WEIGHED, 4, 5),)
    assert person(days=range(3)).short == (Count(worked.FOOD, 3, 5),)


@pytest.mark.parametrize("sent, need, kcal", [
    (dict(food=2500), 2170, 2150), (dict(food=2500, week=1800), 2170, 2150),               # a loss: on the need or under it
    (dict(food=2500, goal=83, pace=0.3), 2830, 2850), (dict(food=2500, week=3200, goal=83, pace=0.3), 2830, 2850)])  # a gain: or over
def test_a_step_lands_on_the_side_that_keeps_the_goal_s_day(sent, need, kcal):
    found = person(**sent)
    assert (found.need, found.kcal) == (need, kcal)
    assert found.ways[0].day <= WEDNESDAY + timedelta(weeks=10)  # 3 kg at 0.3 kg a week


def test_with_no_goal_what_holds_the_weight_is_never_said_under_1200():
    found = person(1100, kg=55, goal=None, pace=None)
    assert (found.case, found.kcal, found.steady, found.notes) == (worked.HOLDS, 1200, 1100, (worked.DOCTOR,))


def test_at_both_limits_the_day_is_named_where_they_get_there_as_they_eat_now():
    found = person(1200, kg=55, goal=52, easy=300, change=-0.55)
    assert (found.case, found.kcal) == (worked.AT_LIMITS, 1200)
    assert found.ways == (worked.Way(worked.AS_NOW, 1200, 0, date(2027, 4, 25)),)


def test_the_swings_are_of_the_scatter_and_not_of_the_change():
    assert round(worked.swings(scale(80), WEDNESDAY)) == 115
    assert round(worked.swings(scale(80, days=(1, 2, 4, 10, 15, 22, 23, 25)), WEDNESDAY)) == 241
    straight = [(ago(n), 80 + n / 10) for n in range(28)]
    assert worked.swings(straight, WEDNESDAY) == pytest.approx(0, abs=1e-6)


# ------------------------------------------------ the weekend against the week

def by_day(days, weekend, week) -> dict[date, float]:
    return {back(n): weekend if back(n).weekday() >= 5 else week for n in days}


def test_the_weekend_the_week_and_what_keeps_weight_steady():
    """3 weeks: 6 days of 2,800 and 15 of 2,310 are 51,450, 2,450 a day, and the weight did not move."""
    eaten = by_day(range(21), 2800, 2310)
    found = worked.weekend(eaten, keeps(eaten, LEVEL))
    assert found == worked.Weekend(Side(2800, 6, 350), Side(2310, 15, -140), 2450)


def test_with_no_steady_figure_the_two_averages_stand_alone():
    found = worked.weekend(by_day(range(21), Decimal(2800), Decimal(2310)), None)
    assert found == worked.Weekend(Side(2800, 6, None), Side(2310, 15, None), None)


def test_four_days_of_weekend_give_both_counts():
    eaten = by_day(range(14), 2800, 2300)
    found = worked.weekend(eaten, None)
    assert found == Short((Count(worked.WEEKEND, 4, 5), Count(worked.WEEK, 10, 5)))
    assert [count.missing for count in found.counts] == [1, 0]
    assert worked.weekend({**eaten, back(14): 2800}, None).weekend == Side(2800, 5, None)


def test_the_silent_days_of_a_break_are_no_days_of_nothing_eaten():
    """2 weeks, 5 months of silence, 2 weeks: 8 days of weekend at 3,000 and 2,600, 20 of week at 2,400 and 2,000."""
    eaten = {**by_day(range(154, 168), 3000, 2400), **by_day(range(14), 2600, 2000)}
    assert worked.weekend(eaten, {"kcal": 2300}) == worked.Weekend(Side(2800, 8, 500), Side(2200, 20, -100), 2300)


def test_an_average_takes_as_many_days_as_everywhere_else():
    assert worked.LEAST_DAYS == chance.SHOWN


def test_a_weekend_of_nothing_logged():
    assert worked.weekend({}, None) == Short((Count(worked.WEEKEND, 0, 5), Count(worked.WEEK, 0, 5)))


# ------------------------------------------------ per kilo of body weight

def test_a_figure_by_the_7_day_average_of_its_day():
    """79 and 81 in the 7 days, 95 on the 8th day back and 60 the day after: 120 kg is 1.5 times 80."""
    weighed = [(back(7), 95), (back(6), 79), (back(0), 81), (back(-1), 60)]
    assert worked.by_weight(120, weighed, TODAY) == ByWeight(1.5, 80, back(-6))


@pytest.mark.parametrize("day, per_kg", [(date(2026, 3, 1), 2), (date(2026, 3, 7), 2), (date(2026, 3, 8), None),
                                         (date(2026, 2, 28), None)])
def test_a_weigh_in_counts_for_its_day_and_the_6_after_it(day, per_kg):
    found = worked.by_weight(160, [(date(2026, 3, 1), 80)], day)
    assert (found.per_kg, found.kg) == (per_kg, per_kg and 80)
    assert found.good_to == (None if day < date(2026, 3, 1) else date(2026, 3, 7))


def test_each_day_is_by_its_own_weight():
    """160 g at 80 kg is 2, and at 100 kg 1.6: 3 days of one and 2 of the other are 1.84, not 160 by a middle weight."""
    grams = every((0, 1, 2, 20, 21), 160)
    found = worked.per_kilo(grams, [(back(21), 100), (back(2), 80.0)], TODAY)
    assert found.average == pytest.approx(1.84) and found.days == 5 and found.no_weight == ()
    assert found.each == {back(21): 1.6, back(20): 1.6, back(2): 2, back(1): 2, back(0): 2}


def test_a_day_with_no_weigh_in_near_it_is_named_and_not_counted():
    found = worked.per_kilo(every(range(8), Decimal(160)), [(back(6), Decimal(80))], TODAY)
    assert (found.average, found.days, found.no_weight) == (2, 7, (back(7),))


def test_four_days_of_food_say_food_is_missing_and_no_weigh_in():
    found = worked.per_kilo(every(range(4), 160), LEVEL, TODAY)
    assert found == Short((Count(worked.FOOD, 4, 5), Count(worked.WEIGHED, 4, 4)))
    assert [count.missing for count in found.counts] == [1, 0]


def test_food_enough_and_a_weigh_in_too_old_say_the_weigh_in_is_missing():
    """Weighed 9 days ago: too old from the day 2 days ago, so 4 of the 6 days have a weight."""
    found = worked.per_kilo(every(range(1, 7), 160), [(back(9), 80)], TODAY)
    assert found == Short((Count(worked.FOOD, 6, 5), Count(worked.WEIGHED, 4, 5)))


def test_nothing_logged_says_both_and_a_weight_today_says_food_alone():
    assert worked.per_kilo({}, [], TODAY) == Short((Count(worked.FOOD, 0, 5), Count(worked.WEIGHED, 0, 1)))
    assert worked.per_kilo({}, LEVEL, TODAY).counts[1] == Count(worked.WEIGHED, 1, 1)


def test_a_weight_from_before_a_break_is_not_used_after_it():
    grams = {**every(range(150, 155), 160), **every(range(3), 160)}
    found = worked.per_kilo(grams, [(back(155), 80)], TODAY)
    assert (found.average, found.days, found.no_weight) == (2, 5, (back(2), back(1), back(0)))


def test_ten_years_of_days_by_weight():
    held = range(3650)
    found = worked.per_kilo(every(held, 160), [(back(n), 80) for n in held], TODAY)
    assert (found.average, found.days) == (2, 3650)


# ------------------------------------------------ metres per heartbeat

SPRING, NOW = (back(130), back(100)), (back(30), TODAY)
RUNS = [
    Run(back(1), 25, 5, 160),     # 200 m a minute: 1.25 m a beat
    Run(back(5), 30, 6, 125),     # 200: 1.6
    Run(back(30), 20, 4, 160),    # exactly 20 minutes, on the first day: 1.25
    Run(back(100), 50, 10, 160),  # 1.25
    Run(back(110), 40, 6, 150),   # 150: 1
    Run(back(130), 60, 9, 200),   # 150: 0.75
]
LEFT_OUT = [Run(back(2), 19.99, 5, 100), Run(back(2), 30, 6), Run(back(2), 30, None, 150), Run(back(60), 30, 6, 100)]


def test_metres_per_heartbeat_of_each_stretch():
    spring, now = worked.per_beat([*RUNS, *LEFT_OUT], (SPRING, NOW))
    assert spring == Beats(*SPRING, 1, ((back(130), 0.75), (back(110), 1), (back(100), 1.25)))
    assert now.runs == ((back(30), 1.25), (back(5), 1.6), (back(1), 1.25))
    assert now.average == pytest.approx(4.1 / 3)


def test_two_runs_in_a_stretch_give_the_count_of_each():
    found = worked.per_beat([*RUNS[1:], *LEFT_OUT], (SPRING, NOW))
    assert found == Short((Count(worked.RUNS, 3, 3), Count(worked.RUNS, 2, 3)))


def test_one_stretch_over_a_break_rests_on_its_runs_alone():
    [found] = worked.per_beat([Run(r.day, r.minutes, Decimal(r.km), Decimal(r.bpm)) for r in RUNS], ((back(130), TODAY),))
    assert found.average == pytest.approx(7.1 / 6) and len(found.runs) == 6


def test_no_runs_at_all():
    assert worked.per_beat([], (NOW,)) == Short((Count(worked.RUNS, 0, 3),))


# ------------------------------------------------ race time

def test_a_race_time_is_the_run_s_by_the_distance_to_the_power_1_07():
    """2 to the power 1.07 is 2.0994, so 25:00 over 5 km is 52.49 minutes over 10, and 52.49 over 10 is 25 over 5."""
    five = Run(back(10), 25, 5)
    found = worked.race_time([five], 10, TODAY)
    assert found.minutes == pytest.approx(52.486, abs=.001) and (found.km, found.run, found.notes) == (10, five, ())
    assert worked.race_time([Run(back(10), found.minutes, 10)], 5, TODAY).minutes == pytest.approx(25)
    assert worked.race_time([five], 5, TODAY).minutes == 25


@pytest.mark.parametrize("km", [3, 5, 10, 21.0975, 42.195])
def test_the_best_run_is_the_same_for_every_distance(km):
    """51:00 over 10 km is as good as 24:17 over 5, so it beats 24:30. A faster kilometre over 5 is not a better run."""
    best = Run(back(40), 51, 10)
    runs = [Run(back(3), 24.5, 5), best, Run(back(2), 130, 21.1), Run(back(1), 51, 10)]
    assert worked.race_time(runs, km, TODAY).run == best  # of two alike the first


@pytest.mark.parametrize("km, counts", [(4.94, False), (4.96, True), (5, True), (3.1 * MI, True), (13.1 * MI, True),
                                        (21.0975, True), (21.1, True), (21.14, True), (21.16, False), (None, False)])
def test_a_run_counts_from_5_km_to_21_1_km_judged_to_a_tenth(km, counts):
    found = worked.race_time([Run(TODAY, 30, km)], 10, TODAY)
    assert found == Short((Count(worked.RUNS, 0, 1),)) if not counts else found.run.km == km


@pytest.mark.parametrize("ago, counts", [(0, True), (83, True), (84, False), (-1, False)])
def test_a_run_counts_for_12_weeks(ago, counts):
    assert isinstance(worked.race_time([Run(back(ago), 25, 5)], 10, TODAY), worked.RaceTime) is counts


def test_a_run_from_before_a_break_counts_within_the_12_weeks():
    """The best run is one run and no stretch of days: 6 weeks of silence after it leave it as it was, with its date."""
    runs = [Run(back(60), 25, 5), Run(back(4), 30, 5), Run(back(1), 29, 5)]
    assert worked.race_time(runs, 10, TODAY).run.day == back(60)


@pytest.mark.parametrize("km, notes", [(10, ()), (21.1, ()), (21.2, (worked.MARATHON,)), (42.195, (worked.MARATHON,))])
def test_over_21_1_km_the_time_says_how_far_off_it_may_be(km, notes):
    assert worked.race_time([Run(TODAY, 25, 5)], km, TODAY).notes == notes


def test_no_run_at_all():
    assert worked.race_time([], 10, TODAY).counts[0].missing == 1

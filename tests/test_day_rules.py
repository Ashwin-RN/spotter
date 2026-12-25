"""app/day_rules.py: where a record breaks off, and which days of food count as whole (docs/contracts/figures-phase-1.md)."""
from datetime import date, timedelta

import pytest

from app import day_rules

START = date(2026, 3, 2)  # a Monday


def every(step: int, count: int, first: int = 0) -> list[date]:
    return [START + timedelta(days=first + step * n) for n in range(count)]


@pytest.mark.parametrize("step, longest", [(1, 21), (2, 21), (7, 21), (8, 24), (30, 90)])
def test_a_break_is_over_21_days_and_over_3_usual_gaps(step, longest):
    days = every(step, 6)
    assert day_rules.break_after(days) == longest
    at = days + [days[-1] + timedelta(days=longest)]
    past = days + [days[-1] + timedelta(days=longest + 1)]
    assert [len(run) for run in day_rules.runs(at)] == [7]
    assert [len(run) for run in day_rules.runs(past)] == [6, 1]


def test_a_record_with_two_breaks_gives_three_runs_in_order_and_loses_no_day():
    days = every(2, 5) + every(2, 5, 60) + every(2, 5, 200)
    cut = day_rules.runs(reversed(days + days))
    assert [len(run) for run in cut] == [5, 5, 5]
    assert [day for run in cut for day in run] == days


def test_the_run_of_today_is_the_one_since_the_last_break_and_silence_is_none():
    days = every(1, 10) + every(1, 8, 100)
    last = days[-1]
    assert day_rules.current_run(days, last) == days[10:]
    assert day_rules.current_run(days, last + timedelta(days=21)) == days[10:]
    assert day_rules.current_run(days, last + timedelta(days=22)) == []
    assert day_rules.current_run(days, START + timedelta(days=9)) == days[:10]  # a day after today is not read


@pytest.mark.parametrize("days", [[], [START]])
def test_no_day_and_one_day(days):
    assert day_rules.runs(days) == [[d] for d in days]
    assert day_rules.current_run(days, START) == days


def test_a_day_nobody_spoke_of_counts_and_a_part_day_never_does():
    week = every(1, 7)
    assert day_rules.food_days(week, {}) == set(week)
    assert day_rules.food_days(week, {week[6]: "part"}) == set(week[:6])


@pytest.mark.parametrize("whole, counted", [(3, 7), (4, 4), (5, 5)])
def test_a_week_with_four_whole_days_counts_only_those(whole, counted):
    week = every(1, 7)
    other = every(1, 7, 7)
    said = {day: "all" for day in week[:whole]}
    assert day_rules.food_days(week + other, said) == set(week[:counted]) | set(other)


def test_a_fast_counts_as_nothing_eaten_and_all_with_no_food_logged_does_not():
    week = every(1, 7)
    said = {week[0]: "nothing", week[1]: "all"}
    assert day_rules.food_days(week[2:], said) == {week[0], *week[2:]}


def test_food_logged_on_a_day_called_a_fast_is_a_day_nobody_can_call_whole():
    week = every(1, 7)
    said = {day: "all" for day in week[:3]} | {week[3]: "nothing"}
    assert day_rules.food_days(week, said) == {*week[:3], *week[4:]}  # 3 whole days: the week is not judged by them
    assert day_rules.food_days(week, said | {week[4]: "all"}) == {*week[:3], week[4]}

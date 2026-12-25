"""app/usual.py: a person's usual range, on records worked out by hand, and how often the next day is outside it. No database,
no clock."""
import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.usual import DAYS, LEAST_DAYS, Count, Short, Usual, rank, usual

TODAY = date(2026, 6, 30)


def back(n: int) -> date:
    return TODAY - timedelta(days=n)


def ending(values, last: int = 1) -> dict[date, float]:
    """One figure a day in a row, the last of them so many days before today."""
    values = list(values)
    return {back(last + len(values) - 1 - n): value for n, value in enumerate(values)}


# 28 days: 2 under, 24 from 52 to 58, 2 over. The third lowest is 52 and the third highest 58.
HEART = [50, 55, 52, 57, 60, 53, 56, 54, 58, 55, 51, 56, 53, 57, 54, 52, 58, 55, 59, 54, 56, 53, 57, 55, 54, 56, 55, 53]


# ------------------------------------------------ the range

def test_the_contract_s_own_sentence():
    """"Between 52 and 58 on 24 of your last 28 days. Today 61." """
    found = usual({**ending(HEART), TODAY: 61}, TODAY)
    assert found == Usual(low=52, high=58, days=28, first=back(28), last=back(1), inside=24, today=61, side=1, row=(TODAY,))


@pytest.mark.parametrize("days, r", [(20, 2), (21, 2), (22, 2), (23, 2), (24, 3), (25, 3), (26, 3), (27, 3), (28, 3)])
def test_the_range_ends_a_tenth_in_from_each_end(days, r):
    """The figures are 1 to days, each once, so the r-th lowest is r. 24 days give 2.5, and a half goes up."""
    values = list(range(1, days + 1))
    random.Random(days).shuffle(values)
    found = usual(ending(values), TODAY)
    assert rank(days) == r
    assert (found.low, found.high, found.days, found.inside) == (r, days + 1 - r, days, days - 2 * (r - 1))


def test_one_day_short_of_20_gives_the_count():
    found = usual(ending(range(19)), TODAY)
    assert found == Short((Count(DAYS, 19, LEAST_DAYS),)) and found.counts[0].missing == 1
    assert isinstance(usual(ending(range(20)), TODAY), Usual)


def test_today_and_the_29th_day_back_are_not_of_the_28():
    held = ending(HEART)
    same = usual({back(29): 500, back(30): 1, **held, TODAY: 400}, TODAY)
    assert (same.low, same.high, same.days, same.first) == (52, 58, 28, back(28))
    assert usual({back(29): 9, **ending(range(19)), TODAY: 9}, TODAY).counts[0].have == 19


def test_days_without_a_figure_are_not_filled():
    """Every fourth day left out of 28: 21 days, so the second lowest and the second highest."""
    held = {day: value for n, (day, value) in enumerate(ending(range(1, 29)).items()) if n % 4 != 3}
    found = usual(held, TODAY)
    assert (found.days, found.low, found.high, found.inside) == (21, 2, 26, 19)


@pytest.mark.parametrize("now, side", [(59, -1), (60, 0), (61, 1)])
def test_the_same_figure_every_day(now, side):
    found = usual({**ending([60] * 28), TODAY: now}, TODAY)
    assert (found.low, found.high, found.inside, found.side) == (60, 60, 28, side)


def test_a_tie_at_an_end_is_in_the_range():
    """Five days on 7 and five on 9, the rest on 8: the third lowest is a 7, so all 28 are in, and today's 7 is too."""
    found = usual({**ending([7] * 5 + [8] * 18 + [9] * 5), TODAY: 7}, TODAY)
    assert (found.low, found.high, found.inside, found.side, found.row) == (7, 9, 28, 0, ())


def test_exact_fractions_are_taken_too():
    found = usual({day: Decimal(value) for day, value in {**ending(HEART), TODAY: 51}.items()}, TODAY)
    assert (found.low, found.high, found.side) == (52, 58, -1)


@pytest.mark.parametrize("held", [{}, {TODAY: 60}, {back(1): 60}])
def test_a_record_of_nothing_or_of_one_day(held):
    assert usual(held, TODAY) == Short((Count(DAYS, sum(day < TODAY for day in held), 20),))


# ------------------------------------------------ a break

BROKEN = {**ending([50] * 30, last=25), **ending([60] * 3)}  # nothing for 21 days between two days 22 apart


def test_days_before_a_break_are_not_of_the_range():
    """4 of the 28 days are before the break and 3 after it: 3 count."""
    assert len([day for day in BROKEN if back(28) <= day]) == 7
    assert usual(BROKEN, TODAY).counts[0].have == 3


def test_a_day_less_is_no_break():
    assert usual({**BROKEN, back(4): 60}, TODAY).counts[0].have == 8


def test_a_record_breaks_off_where_nothing_was_logged_and_not_where_a_figure_is_left_out():
    logged = [*BROKEN, *(back(n) for n in range(4, 25))]
    assert usual(BROKEN, TODAY, logged=logged).counts[0].have == 7


def test_what_came_before_a_long_break_changes_nothing():
    old = ending([90] * 100, last=180)
    assert usual({**old, **ending(HEART), TODAY: 61}, TODAY) == usual({**ending(HEART), TODAY: 61}, TODAY)


def test_a_record_that_is_silent_has_no_usual_range():
    """The last entry is 22 days back: the days of the 28 before it are of a record that broke off."""
    assert usual(ending([60] * 40, last=22), TODAY).counts[0].have == 0
    assert usual(ending([60] * 40, last=21), TODAY).counts[0].have == 8


# ------------------------------------------------ today, and days in a row

def test_a_sum_that_can_still_grow_is_over_the_range_or_not_said():
    held = ending(HEART)
    assert [usual({**held, TODAY: now}, TODAY, so_far=True).side for now in (10, 55, 61)] == [None, None, 1]
    assert usual({**held, TODAY: 10}, TODAY, so_far=True).today == 10


def test_no_figure_today():
    found = usual(ending(HEART), TODAY)
    assert (found.today, found.side, found.row) == (None, None, ())


def test_days_in_a_row_are_each_judged_by_the_range_of_their_own_day():
    """After 28 days of HEART, a rise. The range of each day holds the ones before it, so its high end goes 58, 58, 58, 61,
    62: a row is not cut at 3 by the days that made it."""
    rise = [61, 62, 63, 64, 65]
    found = usual({**ending(HEART + rise[:-1]), TODAY: rise[-1]}, TODAY)
    assert found.row == tuple(back(n) for n in (4, 3, 2, 1, 0)) and found.high == 62


def test_a_level_that_stays_becomes_the_usual_range():
    found = usual({**ending(HEART + [61, 61, 61]), TODAY: 61}, TODAY)
    assert (found.high, found.side, found.row) == (61, 0, ())


def test_a_row_ends_at_a_day_with_no_figure_and_at_the_other_side():
    held = {**ending(HEART + [61, 62, 63]), TODAY: 64}
    assert len(usual(held, TODAY).row) == 4
    del held[back(2)]
    assert usual(held, TODAY).row == (back(1), TODAY)
    assert usual({**ending(HEART + [61, 40]), TODAY: 41}, TODAY).row == (back(1), TODAY)


def test_a_row_up_to_yesterday_when_today_can_not_be_judged():
    held = ending(HEART + [61, 62])
    assert usual(held, TODAY).row == (back(2), back(1))
    assert usual({**held, TODAY: 5}, TODAY, so_far=True).row == (back(2), back(1))
    del held[back(1)]
    assert usual(held, TODAY).row == ()


def test_a_row_goes_no_further_back_than_a_range():
    """22 days, each above the one before. The first two have fewer than 20 days before them."""
    found = usual({**ending(range(21)), TODAY: 21}, TODAY)
    assert found.row == (back(1), TODAY)


def test_ten_years_of_days_that_only_rise():
    found = usual({**ending(range(3650)), TODAY: 3650}, TODAY)
    assert len(found.row) == 3651 - LEAST_DAYS


# ------------------------------------------------ how often the next day is outside

def made(r: random.Random, alike: float) -> dict[date, float]:
    """28 days and the 3 after them, the last today, on which nothing changes. alike: how much of a swing stays the day
    after."""
    out, swing = [], r.gauss(0, 1)
    for _ in range(31):
        out.append(60 + 3 * swing)
        swing = alike * swing + (1 - alike ** 2) ** .5 * r.gauss(0, 1)
    return ending(out, last=0)


@pytest.mark.parametrize("alike, low, high", [(0, .17, .24), (.5, .19, .28), (.8, .23, .34)])
def test_the_next_day_is_outside_more_often_than_the_days_counted(alike, low, high):
    """The contract gives 21 to 34 of 100, and 3 days in a row in up to 20. With days that are not alike it is 6 of 29 by
    the count. Of the 28 days themselves it is 4 of 28, 14 of 100."""
    r = random.Random(28)
    outside = rows = 0
    for _ in range(600):
        held = made(r, alike)
        first = usual({day: value for day, value in held.items() if day <= back(2)}, back(2))
        assert (first.days, first.inside) == (28, 24)
        outside += first.side != 0
        rows += all(not first.low <= held[back(n)] <= first.high for n in (2, 1, 0))
    assert low <= outside / 600 <= high
    assert rows / 600 <= .20

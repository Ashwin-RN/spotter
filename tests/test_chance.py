"""app/chance.py: when two groups of days differ by more than luck. The verdicts pinned here were compared with those of the
trial the rule was picked in, on 4,516 records, and were the same on each. No database, no clock."""
import random
from datetime import date, timedelta
from fractions import Fraction

import pytest

from app import chance

START = date(2026, 1, 1)


def record(seed: int, days: int, on: float, gap: float, alike: float, drift: float = 0, block: int = 1, logged: float = 1):
    """Made-up days: how many, the share on the first side, the true gap, how much of yesterday's wobble stays today, a slow
    drift over all of it, days in a row on one side, and the share of days logged."""
    r = random.Random(seed)
    out, wobble, side = [], 0.0, False
    for n in range(days):
        if n % block == 0:
            side = r.random() < on
        wobble = alike * wobble + (1 - alike ** 2) ** .5 * r.gauss(0, 250)
        if r.random() < logged:
            out.append((START + timedelta(days=n), side, 2200 + gap * side + wobble + drift * n / days))
    return out


def alternating(n: int, low: float = 10, high: float = 20):
    return [(START + timedelta(days=d), d % 2 == 0, high if d % 2 == 0 else low) for d in range(n)]


KINDS = [(60, .5, gap, alike, drift, block, logged) for gap in (0, 300, -300, 700) for alike in (0, .5, .8)
         for drift, block, logged in ((0, 1, 1), (600, 1, .7), (0, 7, 1))]
PINNED = ("000000000000+000+0000000+000+0000000++++++++0000++++++++0000++++++++0000"
          "--------0000--------0000--------0000++++++++0000++++++++0000++++++++0000")


def test_the_verdicts_are_the_ones_the_rule_was_picked_for():
    said = "".join("-0+"[chance.clear(record(seed, *kind)) + 1] for kind in KINDS for seed in range(4))
    assert said == PINNED


def test_nothing_going_on_is_seldom_called_a_difference():
    """Every kind of record with no gap, 150 of each, 10, 20 and 30 days a side. At most 8 of 100 over all of them; each kind by
    itself is checked by the trial's own 168 sorts, outside the tests."""
    wrong = tried = 0
    for a_side in (10, 20, 30):
        for alike in (0, .5, .8):
            for seed in range(150):
                held = record(seed, 2 * a_side, .5, 0, alike)
                if chance.enough(held):
                    tried += 1
                    wrong += chance.clear(held) != 0
    assert tried > 900 and wrong / tried <= .08


def test_a_true_difference_is_found():
    held = [record(seed, 60, .5, 300, .3) for seed in range(100)]
    found = [chance.claim(points, 100) for points in held if chance.enough(points)]
    assert found.count(1) / len(found) >= .75 and -1 not in found


@pytest.mark.parametrize("days, block, spells", [(40, 1, 20), (40, 10, 2), (39, 13, 1), (8, 1, 4), (1, 1, 0), (0, 1, 0)])
def test_days_in_a_row_on_one_side_are_one_spell(days, block, spells):
    assert chance.spells([(START + timedelta(days=n), n // block % 2 == 0, 1) for n in range(days)]) == spells


def test_a_claim_takes_10_days_and_4_spells_a_side_and_a_change_that_matters():
    assert chance.claim(alternating(18), 1) is None  # 9 a side
    assert chance.claim(alternating(20), 1) == 1
    three = [(START + timedelta(days=n), n // 5 % 2 == 0, float(n // 5 % 2 == 0)) for n in range(30)]  # 15 a side in 3 spells
    assert chance.claim(three, .1) is None and chance.clear(three) == 0
    assert chance.claim(alternating(40), 10) == 0  # no more than what matters
    assert chance.claim(alternating(40), 9.9) == 1 and chance.claim(alternating(40, 20, 10), 9.9) == -1
    assert chance.claim(alternating(40), None) is None  # a thing with no least change has no claim
    assert chance.claim([(d, side, Fraction(int(v), 3)) for d, side, v in alternating(40)], Fraction(1, 2)) == 1


@pytest.mark.parametrize("points", [[], alternating(1), alternating(2), [(START, True, 5)] * 3, alternating(40, 7, 7),
                                    [(START + timedelta(days=n), True, n) for n in range(40)]])
def test_a_record_with_nothing_to_compare_says_nothing(points):
    assert chance.clear(points) == 0


def test_a_slow_drift_is_no_difference():
    """Weight that falls all year, with the thing done only in the first half: a drift, not a difference."""
    held = [(START + timedelta(days=n), n < 60 and n % 2 == 0, 90 - n / 30) for n in range(120)]
    assert chance.clear(held) == 0


def test_the_order_the_days_come_in_does_not_matter():
    held = record(5, 60, .5, 300, .5)
    mixed = random.Random(1).sample(held, len(held))
    assert chance.clear(held) == chance.clear(mixed) and chance.spells(held) == chance.spells(mixed)

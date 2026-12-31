"""How an amount of a thing is said (formatting.amount): by its size alone, whatever the thing and its unit. Every figure is made up."""
import decimal
import random

import pytest

from app import formatting

SAID = [(0, "0"), (0.05, "0.05"), (0.004, "0.004"), (0.00126, "0.0013"), (0.1, "0.1"), (0.996, "1"), (1, "1"), (1.04, "1"), (2.4, "2.4"),
        (13.65, "13.7"), (99.94, "99.9"), (99.96, "100"), (100.4, "100"), (100.5, "101"), (2_361.2, "2,361"), (10_000_000_000, "10,000,000,000"),
        (1e-7, "0.0000001"), (-0.05, "-0.05")]


@pytest.mark.parametrize("value, said", SAID)
def test_a_small_amount_is_said_with_its_own_digits(value, said):
    assert formatting.amount(value, "mg") == f"{said} mg"


@pytest.mark.parametrize("unit", ["mg", "mcg", "g", "IU", "scoop", "mcg DFE"])
def test_the_unit_is_said_as_it_is_and_changes_no_figure(unit):
    assert formatting.amount(0.05, unit) == f"0.05 {unit}"
    assert formatting.amount(0.05, unit, page=True) == f"0.05\u00a0{unit}"


@pytest.mark.parametrize("unit", [None, ""])
def test_a_figure_with_no_unit_is_said_alone(unit):
    assert formatting.amount(2_361.2, unit) == "2,361"


def test_what_is_said_is_never_more_than_a_twentieth_off():
    draw = random.Random(1)
    for value in (10 ** draw.uniform(-9, 9) for _ in range(5_000)):
        assert abs(float(formatting.amount(value, None).replace(",", "")) - value) <= value / 20


def test_what_is_no_number_is_refused_as_every_other_figure_is():
    for wrong in (None, "5", True):
        with pytest.raises(TypeError):
            formatting.amount(wrong, "mg")


def test_a_caller_s_decimal_context_changes_nothing_and_no_exponent_is_ever_said():
    with decimal.localcontext(decimal.Context(prec=2, rounding=decimal.ROUND_DOWN, Emax=3, Emin=-3)):
        assert [formatting.amount(value, None) for value, _ in SAID] == [said for _, said in SAID]
    assert not any("e" in formatting.amount(value, None).lower() for value in (5e-324, 1e-300, 1e300))

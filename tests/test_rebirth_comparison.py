"""A comparison must catch wrong answers, hidden writes and unexpected disclosures."""

from copy import deepcopy

import pytest

from tools.rebirth.compare import differences, prove_detection


def test_three_deliberate_regressions_leave_the_original_intact():
    result = {"day": {"water_ml": 500}, "writes": [{"id": 1}], "other_account": {}}
    original = deepcopy(result)
    assert set(prove_detection(result)) == {"day.water_ml", "writes", "other_account.private_note"}
    assert result == original
    assert not differences(result, deepcopy(result))


@pytest.mark.parametrize("change", [False, 0.0, None, "0", [], {}])
def test_same_looking_values_and_missing_fields_are_distinct(change):
    assert differences({"a": 0}, {"a": change})
    assert differences({"a": change}, {})
    assert differences({}, {"a": change})


def test_no_sorting_rounding_or_ignoring_dates():
    assert differences([1, 2], [2, 1])
    assert differences(81.23, 81.23001)
    assert differences("2026-12-17", "2026-12-18")
    assert differences({"a": [{"id": 1}]}, {"a": [{"id": 2}]}) == ["a[0].id"]


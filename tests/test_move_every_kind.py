"""A move said again looks at the number of every kind, not the highest alone. Synthetic data; no network."""

import pytest

from app import weight_store
from tests.test_move import AFTER, _clock, bare, floors_of, made, run  # noqa: F401 - fixtures


@pytest.mark.parametrize("kind", list(weight_store.TABLES))
def test_a_move_said_again_looks_at_every_kinds_number(bare, kind):
    assert bare.move(new_after=AFTER)[0] == 0
    run(bare.path, f"UPDATE fitness_writer SET last_id = {AFTER - 1} WHERE kind = '{kind}'")
    held = bare.dump()
    status, lines = bare.move(new_after=AFTER)
    assert status == 1 and f"the entries' numbers do not begin after {AFTER}" in "\n".join(lines)
    assert bare.dump() == held
    run(bare.path, f"UPDATE fitness_writer SET last_id = {AFTER} WHERE kind = '{kind}'")
    assert bare.move(new_after=AFTER)[0] == 0 and floors_of(bare.path)[kind] == AFTER

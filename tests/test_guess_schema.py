"""Migration 0041 on SQLite: a saved food's two marks, false for every food there was, up, down and up again over written rows,
and a way down that refuses while a guess would lose its mark."""
import json

import pytest
from alembic import command
from sqlalchemy import create_engine

from app import weight_store
from app.fitness_store import FoodSaved
from migrations.guess_v1 import MARKS
from tests.conftest import alembic_config
from tests.test_details_schema import NOW, _insert


@pytest.fixture
def base(tmp_path):
    """(the settings of alembic, an engine) of a database at 0040 with one saved food and a kept version of it."""
    address = f"sqlite:///{(tmp_path / 'guess.db').as_posix()}"
    config, engine = alembic_config(address), create_engine(address)
    command.upgrade(config, "0040")
    with engine.begin() as c:
        _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
                created_at=NOW, updated_at=NOW, last_seen_at=NOW)
        _insert(c, "food_saved", id=5, user_id=1, name="Roti", name_key="roti", serving_label="1 roti", kcal_per_serving=120,
                revision=2, created_at=NOW, updated_at=NOW)
        _insert(c, "fitness_revision", user_id=1, kind="saved_food", entry_id=5, created_at=NOW, by="claude",
                why="edit", before=json.dumps({"name": "Roti", "kcal_per_serving": 110}))
        _insert(c, "food_log", id=7, user_id=1, date="2026-12-29", meal="lunch", description="Roti", kcal=120, source="saved_food",
                estimated=0, macros_estimated=0, saved_food_id=5, servings=1, revision=2, created_at=NOW, updated_at=NOW,
                logged_by="claude", dedupe_key="roti-lunch")
        _insert(c, "fitness_revision", user_id=1, kind="food_entry", entry_id=7, created_at=NOW, by="claude", why="edit",
                before=json.dumps({"description": "Roti", "source": "claude_estimate", "estimated": True}))
    yield config, engine
    engine.dispose()


def rows(engine) -> list:
    with engine.connect() as c:
        return [dict(row) for row in c.exec_driver_sql("SELECT * FROM food_saved").mappings()]


def test_0041_goes_up_down_and_up_over_a_written_food(base):
    config, engine = base
    [before] = rows(engine)
    for _ in range(2):
        command.upgrade(config, "0041")
        [after] = rows(engine)
        assert after == {**before, "estimated": 0, "macros_estimated": 0} and tuple(after)[-2:] == MARKS
        command.downgrade(config, "0040")
        assert rows(engine) == [before]
    assert weight_store.REVISION >= "0041" and set(MARKS) <= set(FoodSaved.__table__.c.keys())


@pytest.mark.parametrize("marked, found", [
    ("UPDATE food_saved SET estimated = 1", "1 rows of food_saved marked"),
    ("UPDATE food_saved SET macros_estimated = 1", "1 rows of food_saved marked"),
    ("""UPDATE fitness_revision SET before = '{"name": "Roti", "estimated": true}' WHERE kind = 'saved_food'""",
     "1 rows of fitness_revision, of a saved food"),
    ("UPDATE food_log SET estimated = 1, saved_food_id = NULL", "1 rows of food_log"),
    ("""UPDATE fitness_revision SET before = '{"description": "Roti", "source": "saved_food", "estimated": true}'
        WHERE kind = 'food_entry'""", "1 rows of fitness_revision, of an entry"),
])
def test_0041_does_not_go_down_over_a_guess(base, marked, found):
    config, engine = base
    command.upgrade(config, "0041")
    with engine.begin() as c:
        c.exec_driver_sql(marked)
    with pytest.raises(RuntimeError, match="Cannot downgrade") as refused:
        command.downgrade(config, "0040")
    assert found in str(refused.value) and "Roti" not in str(refused.value) and "estimated" in rows(engine)[0]

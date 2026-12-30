"""Migration 0043 on SQLite: which way a person said a target goes, empty for every row there was, up, down and up again over written
rows, and a way down that refuses while a limit would read as a number to reach."""
import io

import pytest
from alembic import command
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from app import shape_store, weight_store
from migrations.sides_v1 import NAME, TABLE
from tests.conftest import alembic_config
from tests.test_details_schema import NOW, _insert

GOAL = dict(user_id=1, kind="amount", unit="steps", start_value=0, start_date="2026-12-01", target_value=8000, status="open", text="", revision=1,
            created_at=NOW, updated_at=NOW)


@pytest.fixture
def base(tmp_path):
    """(the settings of alembic, an engine) of a database at 0041 with 2 changes of a target, a goal of an amount and a change of it."""
    address = f"sqlite:///{(tmp_path / 'side.db').as_posix()}"
    config, engine = alembic_config(address), create_engine(address)
    command.upgrade(config, "0041")
    with engine.begin() as c:
        _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
                created_at=NOW, updated_at=NOW, last_seen_at=NOW)
        _insert(c, TABLE, id=3, user_id=1, name="carbs_target_g", value=None, from_date=None, created_at=NOW)
        _insert(c, TABLE, id=4, user_id=1, name="carbs_target_g", value=30, from_date="2026-12-17", created_at=NOW)
        _insert(c, "plan_goal", id=5, direction="up", **GOAL)
        _insert(c, "plan_change", id=6, user_id=1, kind="goal", entry_id=5, on_date="2026-12-17", field="target_value", old="7000", new="8000", created_at=NOW)
    yield config, engine
    engine.dispose()


def rows(engine, table=TABLE) -> list:
    with engine.connect() as c:
        return [dict(row) for row in c.exec_driver_sql(f"SELECT * FROM {table} ORDER BY id").mappings()]


def test_0043_goes_up_down_and_up_over_written_rows(base):
    config, engine = base
    kept = {table: rows(engine, table) for table in (TABLE, "plan_goal", "plan_change")}
    for _ in range(2):
        command.upgrade(config, "0043")
        after = rows(engine)
        assert after == [{**row, NAME: None} for row in kept[TABLE]] and tuple(after[0])[-1] == NAME
        command.downgrade(config, "0041")
        assert {table: rows(engine, table) for table in kept} == kept
    assert weight_store.REVISION >= "0043" and NAME in shape_store.changes.c


@pytest.mark.parametrize("word", ["up", "down", None])
def test_a_side_is_up_down_or_nothing_said(base, word):
    config, engine = base
    command.upgrade(config, "0043")
    with engine.begin() as c:
        c.exec_driver_sql(f"UPDATE {TABLE} SET direction = ? WHERE id = 4", (word,))
    assert [row[NAME] for row in rows(engine)] == [None, word]


@pytest.mark.parametrize("word", ["less", "none", "", "Up"])
def test_any_other_word_is_refused(base, word):
    config, engine = base
    command.upgrade(config, "0043")
    with pytest.raises(IntegrityError, match="ck_target_change_direction"), engine.begin() as c:
        c.exec_driver_sql(f"UPDATE {TABLE} SET direction = ? WHERE id = 4", (word,))


@pytest.mark.parametrize("said, found", [
    (f"UPDATE {TABLE} SET direction = 'down' WHERE id = 4", f"Found 1 rows of {TABLE} with a direction."),
    (f"UPDATE {TABLE} SET direction = 'up'", f"Found 2 rows of {TABLE} with a direction."),
    ("UPDATE plan_goal SET direction = 'down'", "Found 1 rows of plan_goal, an amount to stay under."),
    ("UPDATE plan_change SET field = 'direction'", "Found 1 rows of plan_change, of a direction."),
])
def test_0043_does_not_go_down_over_a_word_the_person_said(base, said, found):
    config, engine = base
    command.upgrade(config, "0043")
    with engine.begin() as c:
        c.exec_driver_sql(said)
    held = rows(engine)
    with pytest.raises(RuntimeError, match="Cannot downgrade") as refused:
        command.downgrade(config, "0041")
    assert found in str(refused.value) and "30" not in str(refused.value) and rows(engine) == held


def test_a_goal_of_weight_that_points_down_is_no_word_of_an_amount(base):
    config, engine = base
    command.upgrade(config, "0043")
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE plan_goal SET kind = 'bodyweight', direction = 'down'")
    command.downgrade(config, "0041")
    assert NAME not in rows(engine)[0]


def test_the_way_up_is_1_added_column_as_sql_too_and_the_way_down_is_never_written_out():
    config, out = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter"), io.StringIO()  # offline: never connects
    config.output_buffer = out
    command.upgrade(config, "0041:0043", sql=True)
    lines = "\n".join(line for line in out.getvalue().splitlines() if not line.startswith("--"))
    said = [" ".join(line.split()) for line in lines.split(";")]
    assert [line for line in said if line not in ("", "BEGIN", "COMMIT") and "alembic_version" not in line] == [
        "ALTER TABLE target_change ADD COLUMN direction VARCHAR(4) CONSTRAINT ck_target_change_direction CHECK (direction IN ('up', 'down'))"]
    with pytest.raises(RuntimeError, match="never as offline SQL"):
        command.downgrade(config, "0043:0041", sql=True)

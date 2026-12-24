"""The database holds a sign and a ceiling on every number a person's row holds, whatever wrote it (README, "Safety
limits"), on the new stores as on the old: read from a database the migrations made, so a table or a column added later
is looked at too. Synthetic rows; SQLite files of the test's own; no network."""

import re
from datetime import date, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.exc import IntegrityError

from tests.conftest import alembic_config

# Numbers that are nobody's entry: Spotter's own counts, places and ids, and the energy cost it keeps for an activity on
# its own list (a person's own exercise has none). A number a person or an assistant sends is never added here.
OWN = {"id", "user_id", "revision", "entry_id", "undo_group", "undo_cursor", "generation", "attempts", "part", "position",
       "ordinal", "grp", "occurrence", "number", "chunk", "superseded_by", "scope", "usda_fdc_id", "met"}
COUNTS = ("import_batch", "import_item", "import_part", "import_rows", "import_run", "import_run_exercise", "import_stage",
          "import_undo", "import_shape_seen", "call_log")  # tables of counts alone
NUMBERS = (sa.Integer, sa.Numeric, sa.Float)


@pytest.fixture(scope="module")
def migrated(tmp_path_factory):
    address = f"sqlite:///{(tmp_path_factory.mktemp('limits') / 'limits.db').as_posix()}"
    command.upgrade(alembic_config(address), "head")
    engine = sa.create_engine(address)
    yield engine
    engine.dispose()


def limits(engine, table) -> str:
    return " ; ".join(c["sqltext"] for c in sa.inspect(engine).get_check_constraints(table))


def persons(look) -> set[str]:
    """The tables that hold a person's rows: by their own user_id, or by a key to one that does (a session's sets)."""
    found = {"user"} | {t for t in look.get_table_names() if "user_id" in {c["name"] for c in look.get_columns(t)}}
    while more := {t for t in look.get_table_names() if t not in found and found & {
            key["referred_table"] for key in look.get_foreign_keys(t)}}:
        found |= more
    return found


def test_every_number_of_a_persons_row_has_a_floor_and_a_ceiling_in_the_database(migrated):
    seen, bare = 0, []
    look = sa.inspect(migrated)
    tables = persons(look)
    assert {"lift_set", "activity_set", "goal", "plan_goal"} <= tables
    for table in sorted(tables - set(COUNTS)):
        columns = {c["name"]: c for c in look.get_columns(table)}
        keys = {name for key in look.get_foreign_keys(table) for name in key["constrained_columns"]}
        rules = limits(migrated, table)
        for name, column in columns.items():
            if isinstance(column["type"], NUMBERS) and not isinstance(column["type"], sa.Boolean) and name not in OWN | keys:
                seen += 1
                for bound, sign in (("ceiling", "<"), ("floor", ">")):
                    if not re.search(rf"\b{name}\b\s*({sign}|BETWEEN\b|IN\b)", rules):
                        bare.append(f"{table}.{name}: no {bound}")
    assert seen > 50 and bare == []


MADE = datetime(2026, 12, 1, 9)
GOAL = dict(id=1, user_id=1, kind="bodyweight", unit="kg", start_value=80, target_value=75, direction="down", status="open",
            start_date=date(2026, 12, 1), text="Reach 75 kg", revision=1, created_at=MADE, updated_at=MADE)
RUN = dict(kind="cardio_best", unit="min", exercise_id=1, distance_km=5)


@pytest.mark.parametrize("wrong", [
    dict(start_value=-1), dict(start_value=1_000_001), dict(target_value=-1), dict(target_value=1_000_001),
    dict(kind="lift"), dict(kind="measurement"), {**RUN, "exercise_id": None}, {**RUN, "distance_km": None},
    {**RUN, "distance_km": 0}, {**RUN, "distance_km": 10_001}],
    ids=lambda w: ",".join(f"{k}={v}" for k, v in w.items() if k != "unit"))
@pytest.mark.parametrize("table", ["goal", "plan_goal"])
def test_a_goal_no_service_would_write_is_refused_by_the_table_old_and_new(migrated, table, wrong):
    held = sa.Table(table, sa.MetaData(), autoload_with=migrated)
    put = lambda c, **row: c.execute(sa.insert(held).values({k: v for k, v in row.items() if k in held.c}))  # noqa: E731
    with migrated.connect() as c:  # nothing is kept: each test ends in a rollback
        put(c, **GOAL)
        put(c, **{**GOAL, **RUN, "id": 2})  # right ones go in
        with pytest.raises(IntegrityError, match="CHECK"):
            put(c, **{**GOAL, **wrong, "id": 3})

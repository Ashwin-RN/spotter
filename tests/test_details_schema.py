"""Migration 0037 (contract figures-phase-2, section C): up, down and up again over written rows, what the downgrade
refuses, the rule the database holds, the models against the migration, and the index the food cache's clean-up looks by.
Synthetic data only; SQLite files of the test's own; no network."""

import io
import json
import re
from datetime import timedelta

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect as sa_inspect
from sqlalchemy.dialects import sqlite
from sqlalchemy.exc import IntegrityError

import app.main  # noqa: F401 - every model of the app, before the metadata is compared
from app import calllog, db, weight_store
from app.models import Base, UsdaFood
from app.fitness_store import FoodLog
from migrations import details_v1
from tests.conftest import alembic_config, new_database

NOW, FUTURE, PAST = "2026-12-25 08:00:00.000000", "2099-01-01 00:00:00.000000", "2020-01-01 00:00:00.000000"
SECRET = "seat 4, sore knee"  # no refusal may hold any of it
SAID = json.dumps({"setup": [SECRET]})
FIVE = {"activity_session": 1, "activity_set": 2, "activity_cardio": 3, "activity_climb": 4, "plan_goal": 5}
KIND_OF = {"activity_session": "lift_session", "activity_cardio": "cardio_entry", "activity_climb": "climb",
           "plan_goal": "goal"}
PERSON_S = "food_log", "weight_reading", "measurement_event", "weight_revision", "measurement_revision"


def _insert(c, table: str, **values) -> None:
    names = ", ".join(f'"{name}"' for name in values)
    c.exec_driver_sql(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(values))})',
                      tuple(values.values()))


def _seed(c) -> None:
    """At 0036: one person with a row of each of the five tables, and a kept version of a weigh-in and a measurement."""
    _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
            created_at=NOW, updated_at=NOW, last_seen_at=NOW)
    lift, run = (c.exec_driver_sql("SELECT min(id) FROM exercise WHERE kind = ?", (kind,)).scalar()
                 for kind in ("lift", "cardio"))
    stamped = dict(user_id=1, revision=1, created_at=NOW, updated_at=NOW)
    entry = dict(date="2026-12-20", zone="UTC", logged_by="web", dedupe_key="k", **stamped)
    _insert(c, "activity_session", id=1, notes="", **entry)
    _insert(c, "activity_set", id=2, user_id=1, session_id=1, exercise_id=lift, set_number=1, weight_kg=60, reps=5)
    _insert(c, "activity_cardio", id=3, exercise_id=run, minutes=30, notes="", **entry)
    _insert(c, "activity_climb", id=4, scale="V", grade="V4", attempts=3, completed=1, **entry)
    _insert(c, "plan_goal", id=5, kind="bodyweight", unit="kg", start_value=80, start_date="2026-12-01", direction="down",
            status="open", text="", **stamped)
    _insert(c, "food_log", id=6, meal="lunch", description="Rice", kcal=200, source="usda", estimated=0, usda_fdc_id=7,
            grams=100, **entry)
    _insert(c, "weight_reading", id=11, kg=80, original_value="80", original_unit="kg", **entry)
    _insert(c, "measurement_event", id=12, kind="waist", mode="total", value=80, unit="cm", original_value="80",
            original_unit="cm", **entry)
    for table, of in (("weight_revision", 11), ("measurement_revision", 12)):
        _insert(c, table, user_id=1, entry_id=of, revision=1, at=NOW, actor="web", action="edit", snapshot="{}")
    for kind in KIND_OF.values():  # versions from before: a set of four items and one of six
        _version(c, kind, {"notes": SECRET, "sets": [[1, 1, 60, 5], [1, 2, 60, 5, None, None]]})
    _version(c, "food_entry", {"kcal": 210})


def _version(c, kind: str, before: dict) -> None:
    _insert(c, "fitness_revision", user_id=1, kind=kind, entry_id=1, created_at=NOW, by="web", why="edit",
            before=json.dumps(before))


@pytest.fixture
def at_0036(tmp_path):
    url = "sqlite:///" + (tmp_path / "details.db").as_posix()
    engine, cfg = create_engine(url), alembic_config(url)
    new_database(url, "0036")
    with engine.begin() as c:
        if not c.exec_driver_sql("SELECT count(*) FROM exercise").scalar():
            for n, kind in ((1, "lift"), (2, "cardio")):
                _insert(c, "exercise", id=n, name=kind, kind=kind, category="c", key=kind, retired=0)
        _seed(c)
    yield cfg, engine
    engine.dispose()


@pytest.fixture
def at_0037(at_0036):
    command.upgrade(at_0036[0], "0037")
    return at_0036


def _dump(engine) -> dict:
    """The whole database: its schema as written, and every row of every table."""
    with engine.connect() as c:
        schema = c.exec_driver_sql("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").all()
        return {"schema": schema, **{name: sorted(map(repr, c.exec_driver_sql(f'SELECT * FROM "{name}"').all()))
                                     for kind, name, _ in schema if kind == "table"}}


def _columns(engine, table) -> list[str]:
    return [column["name"] for column in sa_inspect(engine).get_columns(table)]


def test_up_down_and_up_again_over_written_rows(at_0036):
    cfg, engine = at_0036
    before = _dump(engine)
    columns = {table: _columns(engine, table) for table in (*FIVE, *PERSON_S)}
    for _ in range(2):
        command.upgrade(cfg, "0037")
        with engine.connect() as c:
            for table, at in FIVE.items():
                assert _columns(engine, table) == [*columns[table], "details"]
                assert c.exec_driver_sql(f"SELECT id, details FROM {table}").all() == [(at, None)]
            for table in details_v1.HISTORIES:
                assert _columns(engine, table) == [*columns[table], "request_id"]
                assert c.exec_driver_sql(f"SELECT request_id FROM {table}").all() == [(None,)]
        assert "ix_food_log_usda" in {x["name"] for x in sa_inspect(engine).get_indexes("food_log")}
        command.downgrade(cfg, "0036")
        after = _dump(engine)
        assert {t: rows for t, rows in after.items() if t != "schema"} == {
            t: rows for t, rows in before.items() if t != "schema"}
        assert {(kind, name) for kind, name, _ in after["schema"]} == {(kind, name) for kind, name, _ in before["schema"]}
        assert {table: _columns(engine, table) for table in columns} == columns


def test_the_upgrade_is_added_columns_and_one_index_on_both_databases(at_0036):
    out = io.StringIO()
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    cfg.output_buffer = out
    command.upgrade(cfg, "0036:0037", sql=True)
    sql = "\n".join(line for line in out.getvalue().splitlines() if not line.startswith("--"))
    said = [" ".join(line.split()) for line in sql.split(";")]
    changes = [line for line in said if line not in ("", "BEGIN", "COMMIT") and "alembic_version" not in line]
    assert [line.split(" ")[2] for line in changes if line.startswith("ALTER TABLE")] == [*FIVE, *details_v1.HISTORIES,
                                                                                               *["import_item"] * 3]
    assert all(" ADD COLUMN " in line and "NOT NULL" not in line for line in changes[:-1])
    assert changes[-1] == "CREATE INDEX ix_food_log_usda ON food_log (usda_fdc_id) WHERE usda_fdc_id IS NOT NULL"
    assert len(changes) == 11


def test_the_database_holds_the_length_and_takes_none(at_0037):
    _, engine = at_0037
    for table in FIVE:
        for text in ("{}", "x" * 4000, None):
            with engine.begin() as c:
                c.exec_driver_sql(f"UPDATE {table} SET details = ?", (text,))
        for text in ("", "x", "x" * 4001):
            with pytest.raises(IntegrityError), engine.begin() as c:
                c.exec_driver_sql(f"UPDATE {table} SET details = ?", (text,))


# ---------------------------------------------------------------- the downgrade refuses, and changes nothing

def _row(table):
    return lambda c: c.exec_driver_sql(f"UPDATE {table} SET details = ?", (SAID,))


def _kept(kind, before):
    return lambda c: _version(c, kind, before)


def _waits(c, expires_at=FUTURE):
    _insert(c, "weight_proposal", user_id=1, token="t", channel="claude", authority="a", evidence="e",
            payload='{"operation":"lifts","n":1,"parts":[]}', expires_at=expires_at)


def _batch(c, status="staged", expires_at=FUTURE):
    _insert(c, "import_batch", id=1, user_id=1, source_digest="d", status=status, ready=1, duplicate=0, changed=0,
            ambiguous=0, excluded=0, invalid=0, created_at=NOW, expires_at=expires_at,
            **({"published_at": NOW} if status == "published" else {}))


def _run(state):
    def change(c):
        _batch(c, "published")
        accepted = state not in ("checking", "ready")
        _insert(c, "import_run", user_id=1, batch_id=1, state=state, reason="stuck" if state == "paused" else None,
                by="web", created_at=NOW, updated_at=NOW, accepted_at=NOW if accepted else None, plan_version=1,
                accepted_version=1 if accepted else None)
    return change


def _review(c):
    _run("done")(c)
    _insert(c, "import_part", user_id=1, batch_id=1, number=1, state="review", reason="changed", entries=1, sets=0,
            from_date="2024-03-01", to_date="2024-03-01", payload="{}")


REFUSED = {**{f"a row of {table}": _row(table) for table in FIVE},
           **{f"a kept version of a {kind}": _kept(kind, {"details": SAID}) for kind in KIND_OF.values()},
           "a kept version of a set": _kept("lift_session", {"sets": [[1, 1, 60, 5, None, None, SAID]]}),
           "a lift that waits": _waits, "a staged import": _batch, "a part in review": _review,
           **{f"a run {state}": _run(state) for state in ("checking", "ready", "queued", "writing", "waiting", "paused",
                                                          "undoing")}}


@pytest.mark.parametrize("change", REFUSED.values(), ids=REFUSED)
def test_down_refuses_and_changes_nothing(at_0037, change):
    cfg, engine = at_0037
    with engine.begin() as c:
        change(c)
    before = _dump(engine)
    with pytest.raises(RuntimeError) as refused:
        command.downgrade(cfg, "0036")
    said = str(refused.value)
    assert "Found 1 " in said and "Nothing was changed" in said and "seat" not in said and "knee" not in said
    assert _dump(engine) == before


def test_down_asks_what_is_held_and_not_whether_a_name_is_there(at_0037):
    cfg, engine = at_0037
    with engine.begin() as c:
        for table in FIVE:
            c.exec_driver_sql(f"UPDATE {table} SET details = '{{}}'")
        for kind in KIND_OF.values():
            for nothing in (None, "{}"):
                _version(c, kind, {"details": nothing, "sets": [[1, 1, 60, 5, None, None]]})
    command.downgrade(cfg, "0036")
    assert "details" not in _columns(engine, "activity_set")


def test_down_passes_with_what_has_ended_and_with_the_ids_of_requests(at_0037):
    cfg, engine = at_0037
    with engine.begin() as c:
        _batch(c, expires_at=PAST)
        c.exec_driver_sql("UPDATE weight_revision SET request_id = '0123456789abcdef'")
    command.downgrade(cfg, "0036")
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0036"


def test_down_refuses_as_offline_sql():
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    with pytest.raises(RuntimeError):
        command.downgrade(cfg, "0037:0036", sql=True)


# ---------------------------------------------------------------- the models, and the clean-up's index

def test_the_models_and_the_migration_agree(tmp_path):
    url = "sqlite:///" + (tmp_path / "models.db").as_posix()
    engine = create_engine(url)
    command.upgrade(alembic_config(url), "head")
    try:
        with engine.connect() as c:
            assert compare_metadata(MigrationContext.configure(c, opts={"compare_server_default": True}),
                                    Base.metadata) == []
    finally:
        engine.dispose()
    assert set(details_v1.TABLES) == set(FIVE)
    for table in FIVE:
        column = Base.metadata.tables[table].c.details
        after = {"plan_goal": ["thing_id"]}.get(table, [])  # 0044 added one after it
        assert column.nullable and [c.name for c in Base.metadata.tables[table].c][-1 - len(after):] == ["details", *after]
    for table in details_v1.HISTORIES:
        column = Base.metadata.tables[table].c.request_id
        assert column.nullable and column.type.length == 16
    assert weight_store.REVISION == "0044"


def _look(engine) -> list[str]:
    """How SQLite looks for the entries that name a food, in both statements of the clean-up, as calllog writes them."""
    before = db.utcnow() - timedelta(days=30)
    named = calllog.exists().where(FoodLog.usda_fdc_id == UsdaFood.fdc_id)
    found = []
    for statement in (calllog.sweep_pick(UsdaFood.fdc_id, UsdaFood.fetched_at, before, ~named),
                      calllog.sweep_delete(UsdaFood.fdc_id, [1, 2], UsdaFood.fetched_at, before, ~named)):
        sql = statement.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}).string
        with engine.connect() as c:
            found += [row[3] for row in c.exec_driver_sql("EXPLAIN QUERY PLAN " + sql) if "food_log" in row[3]]
    return found


def test_the_clean_up_of_the_food_cache_looks_by_the_index(at_0036):
    cfg, engine = at_0036
    assert all(step == "SCAN food_log" for step in _look(engine)) and len(_look(engine)) == 2
    command.upgrade(cfg, "0037")
    engine.dispose()  # a plan alone never reads that the schema changed under its connection
    assert len(_look(engine)) == 2
    assert all(re.fullmatch(r"SEARCH food_log USING .*INDEX ix_food_log_usda \(usda_fdc_id=\?\)", step)
               for step in _look(engine)), _look(engine)

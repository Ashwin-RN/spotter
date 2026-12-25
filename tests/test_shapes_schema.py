"""Migration 0036 (contract figures-phase-1, section C): up, down and up again over written rows, what the downgrade
refuses, the rules the database holds, and the models against the migration. Synthetic data only; SQLite files of the
test's own; no network."""

import io
import json
import re

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect as sa_inspect
from sqlalchemy.exc import IntegrityError

import app.main  # noqa: F401 - every model of the app, before the metadata is compared
from app import config, db, services, shape_store, shapes, weight_store
from app.models import Base
from app.services import account
from migrations import shapes_v1
from tests.conftest import alembic_config, new_database, settings

NOW = "2026-12-24 08:00:00.000000"
NEW = {"day_fact", "target_change", "question_asked", "question_choice"}
SECRET = "slept badly, knee sore"  # no refusal may hold any of it
FACT = dict(user_id=1, shape="day", name="food", on_date="2026-12-20", word="all", notes=SECRET, logged_by="claude",
            dedupe_key="k", revision=1, zone="UTC", created_at=NOW, updated_at=NOW)
CHANGE = dict(user_id=1, name="protein_target_g", value=120, from_date=None, created_at=NOW)
ASKED = dict(user_id=1, name="food_whole", about_date="2026-12-20", asked_on="2026-12-20", answered=None, created_at=NOW)
CHOICE = dict(user_id=1, suggest=0, said_at=NOW)


def _insert(c, table: str, **values) -> None:
    names = ", ".join(f'"{name}"' for name in values)
    c.exec_driver_sql(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(values))})',
                      tuple(values.values()))


@pytest.fixture
def made(tmp_path):
    """(alembic's settings, an engine) for a database at 0036 with one person and a session's kept version."""
    url = "sqlite:///" + (tmp_path / "made.db").as_posix()
    cfg, engine = alembic_config(url), create_engine(url)
    new_database(url, "0035")
    with engine.begin() as c:
        _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
                protein_target_g=150, created_at=NOW, updated_at=NOW, last_seen_at=NOW)
        _insert(c, "fitness_revision", user_id=1, kind="lift_session", entry_id=1, created_at=NOW, by="web", why="edit",
                before=json.dumps({"notes": SECRET}))
    command.upgrade(cfg, "0036")
    yield cfg, engine
    engine.dispose()


def _tables(engine) -> set:
    return set(sa_inspect(engine).get_table_names())


def _older(engine) -> dict:
    """Every table but the new ones as the database keeps it: name, and the words that made it."""
    with engine.connect() as c:
        return dict(tuple(row) for row in c.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
                    if row[0] not in NEW)


def _version(engine) -> str:
    with engine.connect() as c:
        return c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()


def test_up_down_and_up_again_leaves_every_other_row(made):
    cfg, engine = made
    assert NEW <= _tables(engine) and _version(engine) == "0036"
    with engine.begin() as c:
        _insert(c, "target_change", **CHANGE)
        _insert(c, "question_asked", **ASKED)
        _insert(c, "question_choice", **CHOICE)
    built = _older(engine)
    command.downgrade(cfg, "0035")  # an old target, a question and a choice stand in no one's way
    assert not NEW & _tables(engine) and _version(engine) == "0035" and _older(engine) == built
    command.upgrade(cfg, "0036")
    assert NEW <= _tables(engine) and _older(engine) == built  # no older table is altered, down or up
    with engine.connect() as c:
        assert c.exec_driver_sql('SELECT protein_target_g FROM "user"').scalar() == 150
        assert c.exec_driver_sql("SELECT count(*) FROM fitness_revision").scalar() == 1
        assert c.exec_driver_sql("SELECT count(*) FROM target_change").scalar() == 0
        assert c.exec_driver_sql("SELECT count(*) FROM question_choice").scalar() == 0


def test_the_upgrade_alters_no_table_on_postgres_either():
    out = io.StringIO()
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    cfg.output_buffer = out
    command.upgrade(cfg, "0035:0036", sql=True)
    made = out.getvalue()
    assert "ALTER" not in made and re.findall(r"CREATE TABLE (\w+)", made) == [
        "day_fact", "target_change", "question_asked", "question_choice"]
    [choice] = re.findall(r"CREATE TABLE question_choice \((.*?)\n\)", made, re.S)
    assert "user_id INTEGER NOT NULL" in choice and "PRIMARY KEY (user_id)" in choice and "ON DELETE CASCADE" in choice


def test_one_choice_a_person_with_both_its_parts_and_gone_with_them(made):
    _, engine = made
    for wrong in (dict(user_id=2), dict(suggest=None), dict(said_at=None)):
        with pytest.raises(IntegrityError), engine.connect() as c:
            c.exec_driver_sql("PRAGMA foreign_keys=ON")
            _insert(c, "question_choice", **{**CHOICE, **wrong})
    with engine.begin() as c:
        _insert(c, "question_choice", **CHOICE)
    with pytest.raises(IntegrityError), engine.begin() as c:
        _insert(c, "question_choice", **{**CHOICE, "suggest": 1})
    with engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
        c.exec_driver_sql('DELETE FROM "user" WHERE id = 1')
        assert c.exec_driver_sql("SELECT count(*) FROM question_choice").scalar() == 0


@pytest.mark.old_side
def test_an_account_made_with_the_orm_on_a_database_at_0035_is_read_and_written(tmp_path, make_user):
    """Every request reads User, so a column of it would ask this revision of every older database."""
    previous, url = config.get_settings(), "sqlite:///" + (tmp_path / "at-0035.db").as_posix()
    new_database(url, "0035")
    try:
        config.use_settings(settings(database_url=url))
        uid = make_user(time_zone="UTC").id
        assert services.whoami(uid)["account_id"] == uid
        assert services.update_settings(uid, {"weight_unit": "lb"}, "web")["changed"] == ["weight_unit"]
        assert services.whoami(uid)["units"]["weight"] == "lb"
        with db.new_session() as s:
            assert not NEW & set(sa_inspect(s.connection()).get_table_names())
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.mark.parametrize("held", ["live", "deleted", "version"])
def test_down_refuses_while_a_day_fact_or_a_version_of_one_is_held(made, held):
    cfg, engine = made
    with engine.begin() as c:
        if held == "version":
            _insert(c, "fitness_revision", user_id=1, kind="day", entry_id=9, created_at=NOW, by="web", why="edit",
                    before=json.dumps({"notes": SECRET}))
        else:
            _insert(c, "day_fact", **FACT, deleted_at=NOW if held == "deleted" else None)
        _insert(c, "target_change", **CHANGE)
    with pytest.raises(RuntimeError) as refused:
        command.downgrade(cfg, "0035")
    said = str(refused.value)
    assert SECRET not in said and "Nothing was changed" in said
    assert NEW <= _tables(engine) and _version(engine) == "0036"
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT count(*) FROM target_change").scalar() == 1


def test_down_refuses_as_offline_sql():
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    with pytest.raises(RuntimeError):
        command.downgrade(cfg, "0036:0035", sql=True)


@pytest.mark.parametrize("table, row, wrong", [
    ("day_fact", FACT, dict(shape="week")), ("day_fact", FACT, dict(logged_by="other")),
    ("day_fact", FACT, dict(revision=0)), ("day_fact", FACT, dict(until="2026-12-19")),
    ("day_fact", FACT, dict(value=1_000_001)), ("day_fact", FACT, dict(value=-1_000_001)),
    ("day_fact", FACT, dict(moment="later")), ("day_fact", FACT, dict(user_id=2)),
    ("target_change", CHANGE, dict(name="weight")), ("target_change", CHANGE, dict(value=-1)),
    ("target_change", CHANGE, dict(value=1_000_001)), ("target_change", CHANGE, dict(user_id=2)),
    ("question_asked", ASKED, dict(user_id=2)), ("question_asked", ASKED, dict(about_date=None)),
], ids=lambda x: ",".join(f"{k}={v}" for k, v in x.items()) if isinstance(x, dict) and len(x) == 1 else "")
def test_the_database_refuses_a_row_that_cannot_be(made, table, row, wrong):
    _, engine = made
    with engine.begin() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
        _insert(c, table, **row)  # the row itself is one it takes
    with pytest.raises(IntegrityError), engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
        _insert(c, table, **{**row, "name": "training" if table == "day_fact" else "fat_target_g", **wrong})


def test_one_live_answer_a_day_and_kind_and_any_number_of_events(made):
    _, engine = made
    with engine.begin() as c:
        _insert(c, "day_fact", **FACT)
        _insert(c, "day_fact", **{**FACT, "name": "training", "word": "rest"})
        _insert(c, "day_fact", **{**FACT, "on_date": "2026-12-21"})
        _insert(c, "day_fact", **FACT, deleted_at=NOW)
        for _ in range(2):
            _insert(c, "day_fact", **{**FACT, "shape": "event", "name": "illness"})
    with pytest.raises(IntegrityError), engine.begin() as c:
        _insert(c, "day_fact", **{**FACT, "word": "part"})


def test_one_change_a_target_and_day_and_one_value_from_before(made):
    _, engine = made
    with engine.begin() as c:
        _insert(c, "target_change", **CHANGE)
        _insert(c, "target_change", **{**CHANGE, "from_date": "2026-12-20"})
    for day in (None, "2026-12-20"):
        with pytest.raises(IntegrityError), engine.begin() as c:
            _insert(c, "target_change", **{**CHANGE, "from_date": day})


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
    assert weight_store.REVISIONS[-1] == "0037" and weight_store.heads_for() == ("0037",)


def test_the_frozen_lists_are_the_app_s():
    assert shapes_v1.SHAPES == shapes.SHAPES == tuple(shape_store.MODELS)
    assert set(shapes_v1.TARGETS) == set(account.TARGETS)
    names = [kind.name for kind in shapes.KINDS]
    assert len(set(names)) == len(names) and all(len(name) <= 32 for name in names)
    assert all(len(state.word) <= 200 for kind in shapes.KINDS for state in kind.states)

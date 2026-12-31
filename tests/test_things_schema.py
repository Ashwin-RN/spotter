"""Migration 0044 on SQLite: a place for what a person takes and for what a food or a pill holds. Up, down and up again over the rows
of the step before, each the same in every column, what the way down refuses, each rule at its edge, and another person's row
refused. Every row is made up."""
import io
import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError

from app import shapes, thing_store, weight_store
from app.models import Base
from app.services import account
from migrations import things_v1
from tests.conftest import alembic_config, new_database
from tests.test_details_schema import NOW, _insert

BEFORE, UP = "0043", "0044"
MOST = things_v1.MOST
CHANGED = ("plan_goal", "day_fact", "exercise")  # the older tables this step changes
OLD = (*CHANGED, "user", "exercise_alias", "food_log", "food_saved", "fitness_revision", "plan_change")
SHAPES = ("day", "event", "number")
ENTRY = dict(user_id=1, logged_by="claude", revision=1, zone="Asia/Kolkata", created_at=NOW, updated_at=NOW)
GOAL = dict(user_id=1, start_value=0, start_date="2026-12-01", direction="up", target_value=5, status="open", text="", revision=1,
            created_at=NOW, updated_at=NOW)
AMOUNT = {**GOAL, "kind": "amount", "unit": "own"}
FACT = {**ENTRY, "name": "thing", "on_date": "2026-12-20", "notes": ""}
THING = dict(sort="substance", followed="no", unit="mg", revision=1, created_at=NOW, updated_at=NOW)
HELD = dict(user_id=1, thing_id=1, source="label", value=100, created_at=NOW)


def _connect(address):
    engine = create_engine(address)
    event.listen(engine, "connect", lambda raw, _: raw.execute("PRAGMA foreign_keys=ON"))
    return engine


def _old_rows(c) -> None:
    """A record of the step before: what each older table can hold."""
    for who in (1, 2):
        _insert(c, "user", id=who, provider="workos", subject=f"s{who}", claude_can="log", add_back_exercise_kcal=0,
                created_at=NOW, updated_at=NOW, last_seen_at=NOW)
    said = {"day": dict(name="food", word="all"), "event": dict(name="ill", word="a cold", until="2026-12-22"),
            "number": dict(name="test", word="grip", value=41.5, unit="kg", moment="before", method="left hand")}
    for at, shape in enumerate(SHAPES):
        for gone in (None, NOW):
            _insert(c, "day_fact", id=1 + 2 * at + bool(gone), shape=shape, dedupe_key=f"{shape}{gone}", deleted_at=gone,
                    **{**FACT, **said[shape]})
    _insert(c, "fitness_revision", id=1, user_id=1, kind="number", entry_id=5, by="claude", why="edit",
            before=json.dumps({"name": "test", "value": 40}), created_at=NOW)
    _insert(c, "food_saved", id=1, user_id=1, name="Oats", name_key="oat", serving_label="1 bowl", kcal_per_serving=300,
            revision=1, created_at=NOW, updated_at=NOW)
    _insert(c, "food_log", id=1, date="2026-12-20", meal="breakfast", description="Oats", kcal=300, source="saved_food", estimated=0,
            saved_food_id=1, servings=1, dedupe_key="f", notes="", **ENTRY)
    shared = c.exec_driver_sql("SELECT id FROM exercise WHERE user_id IS NULL ORDER BY id LIMIT 1").scalar()
    if shared is None:
        _insert(c, "exercise", id=1, key="back_squat", name="Back Squat", kind="lift", category="squat", retired=0, scope=0)
        shared = 1
    own = dict(kind="lift", category="not linked", user_id=1, scope=1, records="reps", revision=1, created_at=NOW, updated_at=NOW)
    _insert(c, "exercise", id=901, key="box_squat_hold", name="Box squat hold", retired=0, linked_id=shared, **own)
    _insert(c, "exercise", id=902, key="old_press", name="Old press", retired=1, **own)
    _insert(c, "exercise_alias", id=1, user_id=1, scope=1, exercise_id=901, words="my squat", words_key="mysquat", revision=1,
            created_at=NOW, updated_at=NOW)
    for at, goal in enumerate((
            dict(kind="lift", unit="kg", exercise_id=901), dict(kind="bodyweight", unit="kg", direction="down"),
            dict(kind="measurement", unit="cm", measurement_kind="waist"),
            dict(kind="cardio_best", unit="min", exercise_id=shared, distance_km=5, status="hit", closed_at=NOW),
            dict(kind="amount", unit="steps", target_value=1_000_000), dict(kind="amount", unit="h"),
            dict(kind="amount", unit="l", direction="down")), 1):
        _insert(c, "plan_goal", id=at, **{**GOAL, **goal})
    _insert(c, "plan_change", id=1, user_id=1, kind="goal", entry_id=5, on_date="2026-12-17", field="target_value", old="7000",
            new="8000", created_at=NOW)


@pytest.fixture
def base(tmp_path):
    """(the settings of alembic, an engine) of a database at the step before, with its rows."""
    address = f"sqlite:///{(tmp_path / 'things.db').as_posix()}"
    new_database(address, BEFORE)
    config, engine = alembic_config(address), _connect(address)
    with engine.begin() as c:
        _old_rows(c)
    yield config, engine
    engine.dispose()


@pytest.fixture(scope="module")
def filled(tmp_path_factory) -> bytes:
    """A database taken from the step before to 0044 over its rows, with a thing of each of two people, a tally of the first's, and
    another thing to hold one: built once, and each test of a rule has a copy."""
    path = tmp_path_factory.mktemp("things") / "filled.db"
    address = f"sqlite:///{path.as_posix()}"
    new_database(address, BEFORE)
    engine = _connect(address)
    with engine.begin() as c:
        _old_rows(c)
    command.upgrade(alembic_config(address), UP)
    with engine.begin() as c:
        for at, who, name in ((1, 1, "Zorbium"), (2, 2, "Zorbium"), (3, 1, "Quell")):
            _insert(c, "thing", id=at, user_id=who, name=name, **THING)
        _insert(c, "thing", id=4, user_id=1, name="Morning pill", **{**THING, "sort": "own", "unit": "pill"})
        _insert(c, "day_fact", id=50, shape="tally", value=2, thing_id=4, dedupe_key="t", **FACT)
    engine.dispose()
    return path.read_bytes()


@pytest.fixture
def up(filled, tmp_path):
    """(the settings of alembic, an engine) of a copy of filled."""
    path = tmp_path / "up.db"
    path.write_bytes(filled)
    address = f"sqlite:///{path.as_posix()}"
    engine = _connect(address)
    yield alembic_config(address), engine
    engine.dispose()


def rows(engine, tables=OLD) -> dict:
    with engine.connect() as c:
        return {t: [dict(row) for row in c.exec_driver_sql(f"SELECT * FROM {t} ORDER BY id").mappings()] for t in tables}


def words(engine) -> dict:
    """Every table and index of the database, by the words it was made with."""
    with engine.connect() as c:
        found = c.exec_driver_sql("SELECT type || ' ' || name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")
        return {name: " ".join(sql.replace('"', "").split()) for name, sql in found}


def put(engine, table, **values):
    with engine.begin() as c:
        _insert(c, table, **values)


def refused(engine, why, table, **values):
    with pytest.raises(IntegrityError, match=why):
        put(engine, table, **values)


# ---------------------------------------------------------------- up and down

def test_0044_goes_up_down_and_up_over_written_rows(base):
    config, engine = base
    kept, made = rows(engine), words(engine)
    new = {"plan_goal": ("thing_id",), "day_fact": ("thing_id",), "exercise": things_v1.MUSCLES}
    for _ in range(2):
        command.upgrade(config, UP)
        after = rows(engine)
        assert after == {t: [{**row, **dict.fromkeys(new.get(t, ()))} for row in found] for t, found in kept.items()}
        for table, columns in new.items():
            assert tuple(after[table][0])[-len(columns):] == columns
        with engine.connect() as c:
            assert not c.exec_driver_sql("PRAGMA foreign_key_check").all()
            assert not any(rows(engine, ("thing", "thing_name", "amount")).values())
        assert {name for name in made if name not in words(engine)} == set()  # no index was lost
        command.downgrade(config, BEFORE)
        assert rows(engine) == kept and words(engine) == made
    assert weight_store.REVISION >= UP


def test_the_way_down_goes_on_past_the_steps_that_made_the_tables(tmp_path):
    address = f"sqlite:///{(tmp_path / 'far.db').as_posix()}"
    new_database(address, UP)
    config, engine = alembic_config(address), _connect(address)
    step = (*CHANGED, "thing", "thing_name", "amount")

    def ours() -> dict:  # 0040 writes the rules of memory_note in another order on its second way up
        with engine.connect() as c:
            names = c.exec_driver_sql(f"SELECT type || ' ' || name FROM sqlite_master WHERE tbl_name IN {step}").scalars().all()
        return {name: sql for name, sql in words(engine).items() if name in names}
    made = ours()
    assert {f"table {name}" for name in step} <= set(made)
    command.downgrade(config, "0035")
    command.upgrade(config, UP)
    assert ours() == made
    engine.dispose()


def test_the_models_and_the_migration_agree(tmp_path):
    address = f"sqlite:///{(tmp_path / 'models.db').as_posix()}"
    new_database(address)
    engine = create_engine(address)
    with engine.connect() as c:
        assert compare_metadata(MigrationContext.configure(c, opts={"compare_server_default": True}), Base.metadata) == []
    engine.dispose()


def test_every_class_has_every_column_of_its_table():
    for mapper in Base.registry.mappers:
        assert {c.name for c in mapper.local_table.columns} == {c.name for c in mapper.columns}, mapper.class_


def test_the_frozen_words_are_the_app_s():
    assert things_v1.TALLY == shapes.TALLY and shapes.TALLY not in shapes.SHAPES
    held = [m.__tablename__ for m in account.ERASED]
    first = [held.index(name) for name in ("amount", "thing_name", "food_log", "food_saved", "plan_goal", "day_fact", "thing")]
    assert first == sorted(first)  # each before what it points at
    assert thing_store.Tally.__mapper__.polymorphic_identity == shapes.TALLY


HOLDS = {
    "a thing": ("thing", dict(id=9, user_id=1, name="Zorbium", deleted_at=NOW, **THING), "1 rows of thing"),
    "a version of a tally": ("fitness_revision", dict(kind="tally", before="{}"), "1 kept versions"),
    "a version with amounts": ("fitness_revision", dict(kind="food_entry", before='{"amounts": [{"value": 1}]}'), "1 kept versions"),
    "a version of a target on a thing": ("fitness_revision", dict(kind="goal", before='{"thing_id": 9}'), "1 kept versions"),
    "a version with muscles": ("fitness_revision", dict(kind="exercise", before='{"primary_muscles": "[]"}'), "1 kept versions"),
}


@pytest.mark.parametrize("table, values, found", HOLDS.values(), ids=HOLDS)
def test_0044_does_not_go_down_over_anything_of_its_own(base, table, values, found):
    config, engine = base
    command.upgrade(config, UP)
    if table == "fitness_revision":
        values = dict(id=9, user_id=1, entry_id=1, by="claude", why="edit", created_at=NOW, **values)
    put(engine, table, **values)
    held = rows(engine)
    with pytest.raises(RuntimeError, match="Cannot downgrade") as stopped:
        command.downgrade(config, BEFORE)
    assert found in str(stopped.value) and "Zorbium" not in str(stopped.value) and rows(engine) == held


def test_the_refusal_counts_each_kind_of_row(up):
    config, engine = up
    put(engine, "plan_goal", id=60, thing_id=1, **AMOUNT)
    put(engine, "amount", id=1, food_log_id=1, **HELD)
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE exercise SET primary_muscles = '[]', muscle_source = 'said' WHERE id = 901")
        c.exec_driver_sql("UPDATE day_fact SET deleted_at = ? WHERE id = 50", (NOW,))
    with pytest.raises(RuntimeError) as stopped:
        command.downgrade(config, BEFORE)
    for said in ("4 rows of thing", "1 rows of amount", "1 rows of day_fact", "1 rows of plan_goal", "1 rows of exercise"):
        assert said in str(stopped.value)


def test_a_version_with_an_empty_list_of_amounts_is_no_amount(base):
    config, engine = base
    command.upgrade(config, UP)
    put(engine, "fitness_revision", id=9, user_id=1, kind="food_entry", entry_id=1, by="claude", why="edit",
        before='{"kcal": 1, "amounts": []}', created_at=NOW)
    command.downgrade(config, BEFORE)
    assert len(rows(engine)["fitness_revision"]) == 2


# ---------------------------------------------------------------- the rules, each at its edge

@pytest.mark.parametrize("wrong, why", [
    (dict(sort="vitamin"), "ck_thing_sort"), (dict(followed="yes"), "ck_thing_followed"), (dict(same_as=9), "ck_thing_same_as"),
    (dict(revision=0), "ck_thing_identity"), (dict(same_as=2), "FOREIGN KEY")])
def test_a_thing_no_service_would_write_is_refused(up, wrong, why):
    _, engine = up
    refused(engine, why, "thing", **{**THING, "id": 9, "user_id": 1, "name": "Vex", **wrong})


def test_a_name_is_one_thing_s_for_a_person_and_a_sort(up):
    _, engine = up
    name = dict(name="Zorbium", name_key="zorbium", created_at=NOW)
    put(engine, "thing_name", id=1, user_id=1, thing_id=1, sort="substance", **name)
    put(engine, "thing_name", id=2, user_id=2, thing_id=2, sort="substance", **name)
    put(engine, "thing_name", id=3, user_id=1, thing_id=4, sort="own", **name)
    refused(engine, "UNIQUE", "thing_name", id=4, user_id=1, thing_id=3, sort="substance", **name)
    refused(engine, "FOREIGN KEY", "thing_name", id=5, user_id=1, thing_id=2, sort="own", **{**name, "name_key": "other"})


@pytest.mark.parametrize("held", [
    dict(food_log_id=1), dict(food_saved_id=1), dict(day_fact_id=50), dict(holder_id=4), dict(food_log_id=1, value=0),
    dict(food_log_id=1, value=MOST, said_value=MOST, said_per=MOST), dict(food_log_id=1, source="none", value=None)])
def test_an_amount_is_held_by_one_of_the_four(up, held):
    _, engine = up
    put(engine, "amount", id=1, **{**HELD, **held})
    refused(engine, "UNIQUE", "amount", id=2, **{**HELD, **held})  # one row a thing on each
    put(engine, "amount", id=3, **{**HELD, **held, "thing_id": 3})


@pytest.mark.parametrize("wrong, why", [
    ({}, "ck_amount_holder"), (dict(food_log_id=1, holder_id=4), "ck_amount_holder"), (dict(holder_id=1), "ck_amount_itself"),
    (dict(food_log_id=1, source="guess"), "ck_amount_source"), (dict(food_log_id=1, source="none"), "ck_amount_known"),
    (dict(food_log_id=1, value=None), "ck_amount_known"), (dict(food_log_id=1, value=-0.1), "ck_amount_value"),
    (dict(food_log_id=1, value=MOST * 1.01), "ck_amount_value"), (dict(food_log_id=1, said_value=-1), "ck_amount_said_value"),
    (dict(food_log_id=1, said_per=0), "ck_amount_said_per"), (dict(food_log_id=1, said_per=MOST * 1.01), "ck_amount_said_per"),
    (dict(food_log_id=1, thing_id=2), "FOREIGN KEY"), (dict(food_log_id=1, user_id=2, thing_id=2), "FOREIGN KEY"),
    (dict(food_saved_id=1, user_id=2, thing_id=2), "FOREIGN KEY"), (dict(day_fact_id=50, user_id=2, thing_id=2), "FOREIGN KEY"),
    (dict(holder_id=4, user_id=2, thing_id=2), "FOREIGN KEY")])
def test_an_amount_no_service_would_write_is_refused(up, wrong, why):
    _, engine = up
    refused(engine, why, "amount", id=1, **{**HELD, **wrong})


@pytest.mark.parametrize("wrong, why", [
    (dict(thing_id=None), "ck_day_fact_thing"), (dict(value=None), "ck_day_fact_thing"), (dict(value=-1), "ck_day_fact_thing"),
    (dict(shape="number"), "ck_day_fact_thing"), (dict(shape="dose"), "ck_day_fact_shape"),
    (dict(value=1_000_001), "ck_day_fact_value"), (dict(thing_id=2), "FOREIGN KEY")])
def test_a_tally_always_has_its_thing_and_its_count(up, wrong, why):
    _, engine = up
    refused(engine, why, "day_fact", **{**FACT, "id": 51, "shape": "tally", "value": 1, "thing_id": 4, "dedupe_key": "x", **wrong})
    put(engine, "day_fact", **{**FACT, "id": 51, "shape": "tally", "value": 0, "thing_id": 4, "dedupe_key": "x"})


def test_the_older_shapes_keep_their_rules(up):
    _, engine = up
    refused(engine, "UNIQUE", "day_fact", id=51, shape="day", word="part", dedupe_key="x", **{**FACT, "name": "food"})
    refused(engine, "ck_day_fact_moment", "day_fact", id=51, shape="number", value=1, moment="late", dedupe_key="x", **FACT)


def test_a_thing_has_one_open_target_of_each_side(up):
    _, engine = up
    put(engine, "plan_goal", id=60, thing_id=1, **{**AMOUNT, "target_value": MOST})
    refused(engine, "UNIQUE", "plan_goal", id=61, thing_id=1, **AMOUNT)
    put(engine, "plan_goal", id=62, thing_id=1, **{**AMOUNT, "direction": "down"})
    put(engine, "plan_goal", id=63, thing_id=1, **{**AMOUNT, "status": "dropped"})
    put(engine, "plan_goal", id=64, thing_id=3, **AMOUNT)


@pytest.mark.parametrize("wrong, why", [
    (dict(kind="bodyweight"), "ck_plan_goal_thing"), (dict(target_value=MOST * 1.01), "ck_plan_goal_target_value"),
    (dict(target_value=-1), "ck_plan_goal_target_value"), (dict(thing_id=None, target_value=1_000_001), "ck_plan_goal_target_value"),
    (dict(thing_id=2), "FOREIGN KEY"), (dict(details="x"), "ck_plan_goal_details")])
def test_a_target_no_service_would_write_is_refused(up, wrong, why):
    _, engine = up
    refused(engine, why, "plan_goal", **{**AMOUNT, "id": 60, "thing_id": 1, **wrong})


@pytest.mark.parametrize("which, muscles, taken", [
    (901, ("[]", None, "said"), True), (901, ("[]", "[]", "estimate"), True), (901, (None, None, None), True),
    (901, ("[]", None, None), False), (901, (None, None, "said"), False), (901, (None, "[]", None), False),
    (901, (None, "[]", "said"), False), (901, ("[]", None, "guess"), False), ("user_id IS NULL", ("[]", None, "said"), False)])
def test_muscles_are_of_a_person_s_own_exercise_and_say_whose_word_they_are(up, which, muscles, taken):
    _, engine = up
    where = which if isinstance(which, str) else f"id = {which}"

    def write():
        with engine.begin() as c:
            assert c.exec_driver_sql("UPDATE exercise SET primary_muscles = ?, secondary_muscles = ?, muscle_source = ? "
                                     f"WHERE {where}", muscles).rowcount
    if taken:
        return write()
    with pytest.raises(IntegrityError, match="ck_exercise_muscles"):
        write()


# ---------------------------------------------------------------- PostgreSQL, in words: it is run by hand, once, before it ships

def test_on_postgres_the_older_tables_are_altered_and_no_row_of_theirs_is_read():
    config, out = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter"), io.StringIO()  # offline: never connects
    config.output_buffer = out
    command.upgrade(config, f"{BEFORE}:{UP}", sql=True)
    lines = "\n".join(line for line in out.getvalue().splitlines() if not line.startswith("--"))
    said = [" ".join(line.split()) for line in lines.split(";")]
    older = [line for line in said if any(f"TABLE {t} " in line for t in CHANGED)]
    key = "FOREIGN KEY(user_id, thing_id) REFERENCES thing (user_id, id) DEFERRABLE INITIALLY DEFERRED"
    (old_target, target), (old_shape, shape) = (*things_v1.RULES["plan_goal"][0].values(), *things_v1.RULES["day_fact"][0].values())
    assert old_target == "target_value >= 0 AND target_value <= 1000000" and old_shape == "shape IN ('day', 'event', 'number')"
    assert older == [
        "ALTER TABLE plan_goal ADD COLUMN thing_id INTEGER",
        "ALTER TABLE plan_goal DROP CONSTRAINT ck_plan_goal_target_value",
        f"ALTER TABLE plan_goal ADD CONSTRAINT ck_plan_goal_target_value CHECK ({target})",
        "ALTER TABLE plan_goal ADD CONSTRAINT ck_plan_goal_thing CHECK (thing_id IS NULL OR kind = 'amount')",
        f"ALTER TABLE plan_goal ADD CONSTRAINT fk_plan_goal_user_id_thing {key}",
        "ALTER TABLE day_fact ADD COLUMN thing_id INTEGER",
        "ALTER TABLE day_fact DROP CONSTRAINT ck_day_fact_shape",
        f"ALTER TABLE day_fact ADD CONSTRAINT ck_day_fact_shape CHECK ({shape})",
        f"ALTER TABLE day_fact ADD CONSTRAINT ck_day_fact_thing CHECK ({things_v1.RULES['day_fact'][1]['thing']})",
        "ALTER TABLE day_fact ADD CONSTRAINT uq_day_fact_user_id_id UNIQUE (user_id, id)",
        f"ALTER TABLE day_fact ADD CONSTRAINT fk_day_fact_user_id_thing {key}",
        "ALTER TABLE exercise ADD COLUMN primary_muscles TEXT", "ALTER TABLE exercise ADD COLUMN secondary_muscles TEXT",
        f"ALTER TABLE exercise ADD COLUMN muscle_source VARCHAR(8) CONSTRAINT ck_exercise_muscles CHECK ({things_v1.MUSCLE_RULE})"]
    assert not [line for line in said if line.startswith(("INSERT", "DELETE", "SELECT", "DROP"))]
    with pytest.raises(RuntimeError, match="never as offline SQL"):
        command.downgrade(config, f"{UP}:{BEFORE}", sql=True)

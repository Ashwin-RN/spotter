"""Migration 0045 on SQLite: a place for a person's open look. Up, down and up again over written rows with nothing else touched, what
the way down refuses, 1 row a person, a look of the longest kept to the character, and gone with the account. Every row is made up."""
import io
import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db, own_look, weight_store
from app.db import make_engine
from app.look_store import PersonLook
from app.models import Base, User
from tests.conftest import alembic_config, new_database
from tests.test_details_schema import NOW, _insert
from tests.test_wants import _dump

BEFORE, UP, TABLE = "0044", "0045", "person_look"
LOOK = json.dumps({"colours": {"ground": "#101820"}})


@pytest.fixture
def base(tmp_path):
    """(the settings of alembic, an engine) of a database at the step before, with 2 people and a weigh-in."""
    address = f"sqlite:///{(tmp_path / 'look.db').as_posix()}"
    new_database(address, BEFORE)
    engine = make_engine(address)
    with engine.begin() as c:
        for who in (1, 2):
            _insert(c, "user", id=who, provider="workos", subject=f"s{who}", claude_can="log", add_back_exercise_kcal=0,
                    created_at=NOW, updated_at=NOW, last_seen_at=NOW)
        _insert(c, "weight_reading", id=11, user_id=1, revision=1, created_at=NOW, updated_at=NOW, date="2026-12-20",
                zone="UTC", logged_by="web", dedupe_key="k", kg=80, original_value="80", original_unit="kg")
    yield alembic_config(address), engine
    engine.dispose()


def put(engine, **values) -> None:
    with engine.begin() as c:
        _insert(c, TABLE, **{"user_id": 1, "at": NOW, **values})


def test_0045_goes_up_down_and_up_and_touches_nothing_else(base):
    config, engine = base
    before = _dump(engine)
    for _ in range(2):
        command.upgrade(config, UP)
        after = _dump(engine)
        assert {name for _, name, _ in after["schema"]} - {name for _, name, _ in before["schema"]} == {TABLE, "uq_person_look_user_id"}
        assert after.pop(TABLE) == [] and {**after, "schema": before["schema"]} == before
        command.downgrade(config, BEFORE)
        assert _dump(engine) == before
    assert weight_store.REVISION >= UP


@pytest.mark.parametrize("held", [dict(look=LOOK, rules=1), dict(before=LOOK), dict(shown=LOOK), {}],
                         ids=["a look", "the one before", "an example", "a row alone"])
def test_0045_does_not_go_down_over_a_look(base, held):
    config, engine = base
    command.upgrade(config, UP)
    put(engine, **held)
    kept = _dump(engine)
    with pytest.raises(RuntimeError, match=f"Found 1 rows of {TABLE}. Nothing was changed.") as stopped:
        command.downgrade(config, BEFORE)
    assert "101820" not in str(stopped.value) and _dump(engine) == kept


def test_the_number_of_the_rules_is_from_1_to_1000_or_none(base):
    config, engine = base
    command.upgrade(config, UP)
    for wrong in (-1, 0, 1001):
        with pytest.raises(IntegrityError, match="CHECK"):
            put(engine, look=LOOK, rules=wrong)
    put(engine, look=LOOK, rules=1000)
    put(engine, user_id=2, look=LOOK, rules=None)
    assert 1 <= own_look.RULES <= 1000


def test_a_person_has_1_row_and_nobody_has_one_with_no_account(base):
    config, engine = base
    command.upgrade(config, UP)
    put(engine, look=LOOK, rules=1)
    put(engine, user_id=2, shown=LOOK)
    for why, wrong in (("UNIQUE", {}), ("FOREIGN KEY", dict(user_id=3)), ("NOT NULL", dict(user_id=None)), ("NOT NULL", dict(user_id=1, at=None))):
        with pytest.raises(IntegrityError, match=why):
            put(engine, **wrong)


def test_the_models_and_the_migration_agree(base):
    config, engine = base
    command.upgrade(config, "head")
    with engine.connect() as c:
        assert compare_metadata(MigrationContext.configure(c, opts={"compare_server_default": True}), Base.metadata) == []


def test_a_look_of_the_longest_is_kept_to_the_character_and_goes_with_the_account(make_user):
    mine, other = make_user(), make_user()
    look = {"called": ""}
    look["called"] = "é" * (own_look.LONGEST - len(json.dumps(look)))
    sent = json.dumps(look, ensure_ascii=False)
    assert len(sent) == own_look.LONGEST
    with db.session_scope() as s:
        s.add_all(PersonLook(user_id=who.id, look=sent, before="{}", shown=sent, rules=1, at=db.utcnow()) for who in (mine, other))
    with db.session_scope() as s:
        row = s.scalars(select(PersonLook).where(PersonLook.user_id == mine.id)).one()
        assert (row.look, row.before, row.shown, row.rules, row.at.utcoffset().total_seconds()) == (sent, "{}", sent, 1, 0)
        s.delete(s.get(User, mine.id))  # the database's own rule, with no service in between
    with db.session_scope() as s:
        assert [row.user_id for row in s.scalars(select(PersonLook))] == [other.id]


# ---------------------------------------------------------------- PostgreSQL, in words: it is run by hand, once, before it ships

def test_on_postgres_1_table_is_added_and_nothing_else_is_touched():
    config, out = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter"), io.StringIO()  # offline: never connects
    config.output_buffer = out
    command.upgrade(config, f"{BEFORE}:{UP}", sql=True)
    lines = "\n".join(line for line in out.getvalue().splitlines() if not line.startswith("--"))
    assert [said for line in lines.split(";") if (said := " ".join(line.split()))] == [
        "BEGIN",
        "CREATE TABLE person_look ( id SERIAL NOT NULL, user_id INTEGER NOT NULL, look TEXT, before TEXT, shown TEXT, rules INTEGER, "
        "at TIMESTAMP WITH TIME ZONE NOT NULL, CONSTRAINT pk_person_look PRIMARY KEY (id), "
        "CONSTRAINT ck_person_look_rules CHECK (rules BETWEEN 1 AND 1000), "
        'CONSTRAINT fk_person_look_user_id_user FOREIGN KEY(user_id) REFERENCES "user" (id) ON DELETE CASCADE )',
        "CREATE UNIQUE INDEX uq_person_look_user_id ON person_look (user_id)",
        "UPDATE alembic_version SET version_num='0045' WHERE alembic_version.version_num = '0044'", "COMMIT"]
    with pytest.raises(RuntimeError, match="never as offline SQL"):
        command.downgrade(config, f"{UP}:{BEFORE}", sql=True)

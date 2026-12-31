"""Migration 0018 (contract consent-and-policy.md, K1): the record of each yes and take-back, consent_event, and two
times on user, signed_out_at and delete_started_at.

Up, down and up again on SQLite over an active and a suspended account; the rules and the index; the cascade with
the account; the models and the migration agree; the offline Postgres SQL.
"""

import io
import re
import tempfile
from contextlib import contextmanager, redirect_stdout
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, event, inspect, select
from sqlalchemy import text as sql_text

from app import db, services
from app.db import make_engine
from app.models import CONSENT_ACTIONS, CONSENT_BOXES, ConsentEvent, User
from app.services import consent

from .conftest import TEST_DIR, alembic_config
from .test_hardening_schema import _agree, _key_check, _master, _version, before_0018

UP, DOWN = "0018", "0017"
POSTGRES = "postgresql+psycopg://spotter@db.invalid/spotter"  # offline: never connects
STAMP = "2026-12-01 09:00:00.000000"


def _sqlite_at(name: str) -> str:
    return f"sqlite:///{(Path(tempfile.mkdtemp(dir=TEST_DIR)) / name).as_posix()}"


@contextmanager
def _rebuilt() -> Iterator[list[str]]:
    """The tables a migration rebuilds by batch on SQLite, read from its CREATE TABLE _alembic_tmp_ statements."""
    seen: list[str] = []

    def watch(conn, cursor, statement, parameters, context, executemany):
        found = re.match(r'\s*CREATE TABLE "?_alembic_tmp_(\w+)', statement)
        if found:
            seen.append(found.group(1))

    event.listen(Engine, "before_cursor_execute", watch)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", watch)


def test_0018_follows_0017_and_is_the_head():
    script = ScriptDirectory.from_config(alembic_config("sqlite://"))
    assert script.get_revision(UP).down_revision == DOWN and script.get_current_head() == "0045"  # 0041, whose a saved food's numbers are (2026-12-29); 0040, the notebook (2026-12-27); 0020, delete by link (2026-12-15); 0023, weight storage (2026-12-18); 0026, measurements, activities and food (2026-12-19); 0027, plans, and 0028, notes (2026-12-19); 0034, import parts (2026-12-21); 0035, notes (2026-12-22)


def test_the_rules_hold_the_models_lists():
    assert CONSENT_BOXES == consent.BOXES == ("terms", "health", "assistant")
    assert CONSENT_ACTIONS == ("yes", "take_back")
    assert max(len(word) for word in CONSENT_BOXES + CONSENT_ACTIONS) <= ConsentEvent.__table__.c.box.type.length
    assert ConsentEvent.__table__.c.action.type.length == ConsentEvent.__table__.c.box.type.length == 16


def test_0018_up_down_and_up_on_sqlite_over_an_active_and_a_suspended_account():
    address = _sqlite_at("consent.db")
    cfg = alembic_config(address)
    command.upgrade(cfg, DOWN)
    engine = make_engine(address)
    try:
        with engine.begin() as c:
            c.execute(sql_text('INSERT INTO "user" (id, provider, subject, created_at, updated_at, last_seen_at) '
                               "VALUES (7, 'test', 'active', :t, :t, :t)"), {"t": STAMP})
            c.execute(sql_text('INSERT INTO "user" (id, provider, subject, created_at, updated_at, last_seen_at, '
                               "status, status_reason, status_at) VALUES (8, 'test', 'suspended', :t, :t, :t, "
                               "'suspended', 'spam', :t)"), {"t": STAMP})
            c.execute(sql_text("INSERT INTO bodyweight (user_id, date, kg, dedupe_key, logged_by, created_at, "
                               "updated_at) VALUES (7, '2026-11-30', 80, 'k', 'web', :t, :t)"), {"t": STAMP})
        master = _master(engine)
        engine.dispose()

        with _rebuilt() as rebuilt:
            command.upgrade(cfg, UP)
        assert rebuilt == []  # the two columns are added in place: no table is rebuilt
        assert _version(engine) == UP and _key_check(engine) == []
        with engine.connect() as c:
            assert c.execute(sql_text('SELECT id, status, status_reason, signed_out_at, delete_started_at FROM "user" '
                                      "ORDER BY id")).all() == [(7, "active", None, None, None),
                                                                (8, "suspended", "spam", None, None)]
            assert c.execute(sql_text("SELECT count(*) FROM consent_event")).scalar() == 0  # no yes for anyone
            found = inspect(c)
            assert [(col["name"], str(col["type"]), col["nullable"]) for col in found.get_columns("consent_event")] == [
                ("id", "INTEGER", False), ("user_id", "INTEGER", False), ("box", "VARCHAR(16)", False),
                ("action", "VARCHAR(16)", False), ("policy_version", "DATE", False), ("at", "DATETIME", False)]
            user_columns = {col["name"]: col for col in found.get_columns("user")}
            assert all(user_columns[name]["nullable"] for name in ("signed_out_at", "delete_started_at"))
            [key] = found.get_foreign_keys("consent_event")
            assert (key["name"], key["constrained_columns"], key["referred_table"], key["options"].get("ondelete")) == (
                "fk_consent_event_user_id_user", ["user_id"], "user", "CASCADE")
            assert [(i["name"], i["column_names"]) for i in found.get_indexes("consent_event")] == [
                ("ix_consent_event_user_id", ["user_id"])]
            assert {k["name"] for k in found.get_check_constraints("consent_event")} == {
                "ck_consent_event_box", "ck_consent_event_action"}
            assert "ck_user_status" in {k["name"] for k in found.get_check_constraints("user")}
            assert found.get_pk_constraint("consent_event")["name"] == "pk_consent_event"
        assert before_0018(_agree(engine)) == []  # nothing else differs from the models
        with engine.begin() as c:
            c.execute(sql_text('UPDATE "user" SET signed_out_at = :t, delete_started_at = :t WHERE id = 8'),
                      {"t": STAMP})
            for box in CONSENT_BOXES:
                c.execute(sql_text("INSERT INTO consent_event (user_id, box, action, policy_version, at) "
                                   "VALUES (7, :box, 'yes', '2026-12-04', :t)"), {"box": box, "t": STAMP})
        for bad in ("INSERT INTO consent_event (user_id, box, action, policy_version, at) "
                    "VALUES (7, 'marketing', 'yes', '2026-12-04', '2026-12-04')",
                    "INSERT INTO consent_event (user_id, box, action, policy_version, at) "
                    "VALUES (7, 'terms', 'maybe', '2026-12-04', '2026-12-04')",
                    "UPDATE \"user\" SET status = 'banned'"):
            with pytest.raises(Exception, match="CHECK"), engine.begin() as c:
                c.execute(sql_text(bad))
        engine.dispose()

        with _rebuilt() as rebuilt:
            command.downgrade(cfg, DOWN)
        assert rebuilt == ["user"]  # the batch rebuild of user
        assert _master(engine) == master  # 0017's schema, word for word: ck_user_status and every rule kept
        assert _version(engine) == DOWN and _key_check(engine) == []
        with engine.connect() as c:
            assert c.execute(sql_text('SELECT id, subject, status, status_reason FROM "user" ORDER BY id')).all() == [
                (7, "active", "active", None), (8, "suspended", "suspended", "spam")]
            assert c.execute(sql_text("SELECT count(*) FROM bodyweight WHERE user_id = 7")).scalar() == 1
        with pytest.raises(Exception, match="CHECK"), engine.begin() as c:
            c.execute(sql_text("UPDATE \"user\" SET status = 'banned'"))
        engine.dispose()

        command.upgrade(cfg, UP)
        with engine.connect() as c:
            assert c.execute(sql_text("SELECT count(*) FROM consent_event")).scalar() == 0  # the yeses are lost
            assert c.execute(sql_text('SELECT signed_out_at, delete_started_at FROM "user" WHERE id = 8')).one() == (
                None, None)
            assert c.execute(sql_text("SELECT count(*) FROM bodyweight WHERE user_id = 7")).scalar() == 1
        assert _version(engine) == UP and before_0018(_agree(engine)) == []
    finally:
        engine.dispose()


def test_the_record_goes_with_the_account(make_user):
    gone, kept = make_user(), make_user()
    with db.session_scope() as s:
        assert len(s.scalars(select(ConsentEvent).where(ConsentEvent.user_id == gone.id)).all()) == 3
    assert services.delete_account(gone.id)["deleted"] is True
    with db.session_scope() as s:
        assert s.scalars(select(ConsentEvent).where(ConsentEvent.user_id == gone.id)).all() == []
        assert len(s.scalars(select(ConsentEvent).where(ConsentEvent.user_id == kept.id)).all()) == 3
        s.delete(s.get(User, kept.id))  # the database's own cascade, with no service in between
    with db.session_scope() as s:
        assert s.scalars(select(ConsentEvent)).all() == []


def test_the_test_database_at_the_head_matches_the_models():
    assert _agree(db.get_engine()) == []
    assert _version(db.get_engine()) == "0045"  # 0041 (2026-12-29); 0040, the notebook (2026-12-27); 2026-12-15, delete by link; 0023, weight storage (2026-12-18); 0026, measurements, activities and food (2026-12-19); 0027, plans, and 0028, notes (2026-12-19); 0034, import parts (2026-12-21); 0035, notes (2026-12-22)


def test_the_offline_postgres_sql_adds_the_table_and_the_columns_and_its_down_drops_them():
    cfg = alembic_config(POSTGRES)
    out = io.StringIO()
    with redirect_stdout(out):
        command.upgrade(cfg, f"{DOWN}:{UP}", sql=True)
    sql = out.getvalue()
    for line in ("CREATE TABLE consent_event (",
                 "box VARCHAR(16) NOT NULL,",
                 "action VARCHAR(16) NOT NULL,",
                 "policy_version DATE NOT NULL,",
                 "at TIMESTAMP WITH TIME ZONE NOT NULL,",
                 "CONSTRAINT pk_consent_event PRIMARY KEY (id),",
                 'CONSTRAINT fk_consent_event_user_id_user FOREIGN KEY(user_id) REFERENCES "user" (id) ON DELETE CASCADE,',
                 "CONSTRAINT ck_consent_event_box CHECK (box IN ('terms', 'health', 'assistant')),",
                 "CONSTRAINT ck_consent_event_action CHECK (action IN ('yes', 'take_back'))",
                 "CREATE INDEX ix_consent_event_user_id ON consent_event (user_id);",
                 'ALTER TABLE "user" ADD COLUMN signed_out_at TIMESTAMP WITH TIME ZONE;',
                 'ALTER TABLE "user" ADD COLUMN delete_started_at TIMESTAMP WITH TIME ZONE;'):
        assert sql.count(line) == 1, line
    assert sql.count("CREATE TABLE") == 1 and sql.count("ADD COLUMN") == 2
    for word in ("UPDATE", "INSERT", "DELETE", "SELECT"):
        # No data moves, no yes for anyone: the words only as the key's rule and the version's own update.
        assert word not in sql.replace("UPDATE alembic_version", "").replace("ON DELETE CASCADE", ""), word
    down = io.StringIO()
    with redirect_stdout(down):
        command.downgrade(cfg, f"{UP}:{DOWN}", sql=True)
    back = down.getvalue()
    for line in ('ALTER TABLE "user" DROP COLUMN delete_started_at;', 'ALTER TABLE "user" DROP COLUMN signed_out_at;',
                 "DROP INDEX ix_consent_event_user_id;", "DROP TABLE consent_event;"):
        assert back.count(line) == 1, line
    assert back.index("DROP INDEX ix_consent_event_user_id") < back.index("DROP TABLE consent_event")


def test_the_columns_go_on_user_before_the_table_that_keys_to_it_and_come_off_after_it():
    """Each of the two takes a lock on user: the columns' stronger one first, so the key's weaker one never waits on a
    write that holds user. The downgrade is the exact reverse: the index, the table, then the columns."""
    cfg = alembic_config(POSTGRES)
    up, down = io.StringIO(), io.StringIO()
    with redirect_stdout(up):
        command.upgrade(cfg, f"{DOWN}:{UP}", sql=True)
    with redirect_stdout(down):
        command.downgrade(cfg, f"{UP}:{DOWN}", sql=True)
    sql, back = up.getvalue(), down.getvalue()
    order = [sql.index(line) for line in ('ALTER TABLE "user" ADD COLUMN signed_out_at',
                                          'ALTER TABLE "user" ADD COLUMN delete_started_at',
                                          "CREATE TABLE consent_event (", "CREATE INDEX ix_consent_event_user_id")]
    assert order == sorted(order)
    order = [back.index(line) for line in ("DROP INDEX ix_consent_event_user_id", "DROP TABLE consent_event",
                                           'ALTER TABLE "user" DROP COLUMN delete_started_at',
                                           'ALTER TABLE "user" DROP COLUMN signed_out_at')]
    assert order == sorted(order)


def test_policy_version_is_a_date():
    assert isinstance(consent.POLICY_DATE, date) and isinstance(consent.ASK_AGAIN_BEFORE, date)

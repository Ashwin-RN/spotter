"""tests/conftest.py's new_database: a test's own database is the one the migrations build, and nobody else's."""
import sqlite3
from datetime import datetime, timezone

import pytest
from alembic import command

from app import config, db, weight_store
from tests import conftest
from tests.conftest import alembic_config, new_database, settings

PERSON = ("INSERT INTO user (provider, subject, created_at, updated_at, last_seen_at) VALUES ('workos', 'left over', "
          "'2026-12-25', '2026-12-25', '2026-12-25')")


def _url(path) -> str:
    return "sqlite:///" + path.as_posix()


def _text(path) -> list[str]:
    """Every table, index, rule and row, as SQL. A table's rules are sorted: alembic writes them in no fixed order."""
    c = sqlite3.connect(path)
    try:
        return sorted("\n".join(sorted(line.strip().rstrip(",") for line in statement.split("\n")))
                      for statement in c.iterdump())
    finally:
        c.close()


def _people(path) -> int:
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT count(*) FROM user").fetchone()[0]
    finally:
        c.close()


@pytest.fixture
def none_built(monkeypatch):
    """As in a process that has asked for no database yet."""
    monkeypatch.setattr(conftest, "_built", {})


@pytest.fixture
def ran(monkeypatch):
    """The revisions alembic's upgrade was asked for, in order; it still runs."""
    asked, real = [], command.upgrade
    monkeypatch.setattr(command, "upgrade", lambda cfg, revision: (asked.append(revision), real(cfg, revision))[1])
    return asked


@pytest.mark.parametrize("revision", ["0011", "head"])
def test_a_copy_is_what_the_migrations_build_whatever_the_settings_and_the_clock(tmp_path, monkeypatch, revision):
    new_database(_url(tmp_path / "copy.db"), revision)
    writers = {setting: "candidate" for _, _, setting in weight_store.DOMAINS}
    config.use_settings(settings(database_url="sqlite:///no.db", rebuild_enabled=True, import_runner=True,
                                 auth_debug=True, **writers))
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setenv("SPOTTER_REBUILD", "1")
    command.upgrade(alembic_config(_url(tmp_path / "migrated.db")), revision)
    copied = _text(tmp_path / "copy.db")
    assert len(copied) > 20 and copied == _text(tmp_path / "migrated.db")


def test_the_migrations_run_once_for_each_revision_and_every_time_for_alembics_own_command(tmp_path, none_built, ran):
    for n in range(3):
        new_database(_url(tmp_path / f"first-{n}.db"), "0001")
        new_database(_url(tmp_path / f"second-{n}.db"), "0002")
    assert ran == ["0001", "0002"]
    assert _text(tmp_path / "first-0.db") == _text(tmp_path / "first-2.db") != _text(tmp_path / "second-2.db")
    command.upgrade(alembic_config(_url(tmp_path / "own.db")), "0001")
    assert ran == ["0001", "0002", "0001"]


@pytest.mark.parametrize("turn", ["one", "another"])
def test_what_one_test_writes_no_other_sees(tmp_path, turn):
    """The two turns write the same row, so whichever runs second is refused it if the first one's is there."""
    mine, next_one = tmp_path / "mine.db", tmp_path / "next.db"
    new_database(_url(mine))
    assert _people(mine) == 0
    c = sqlite3.connect(mine)
    c.execute("PRAGMA journal_mode=WAL")  # its last writes are in a file beside it while this is open
    c.execute(PERSON)
    c.commit()
    new_database(_url(next_one))
    assert _people(next_one) == 0
    c.close()
    assert _people(mine) == 1


def test_a_database_that_is_there_is_never_written_over(tmp_path):
    path = tmp_path / "held.db"
    new_database(_url(path))
    c = sqlite3.connect(path)
    c.execute(PERSON)
    c.commit()
    c.close()
    with pytest.raises(AssertionError, match="held.db holds a database"):
        new_database(_url(path))
    assert _people(path) == 1


def test_a_failed_build_is_not_kept_and_the_next_one_starts_afresh(tmp_path, none_built, monkeypatch):
    path = tmp_path / "after.db"

    def half(cfg, revision):
        c = sqlite3.connect(cfg.attributes["database_url"].removeprefix("sqlite:///"))
        c.execute("CREATE TABLE user (id INTEGER)")
        c.commit()
        c.close()
        raise RuntimeError("the migration stopped")

    with monkeypatch.context() as patch:
        patch.setattr(command, "upgrade", half)
        with pytest.raises(RuntimeError, match="the migration stopped"):
            new_database(_url(path), "0001")
    assert not path.exists()
    new_database(_url(path), "0001")
    assert any("CREATE TABLE lift_set (" in statement for statement in _text(path))  # not the half made one


def test_a_build_with_writes_still_beside_it_is_refused(tmp_path, none_built, monkeypatch):
    """A write-ahead file holds writes the main file has not: its bytes alone would lack them."""
    left = []

    def left_open(cfg, revision):
        c = sqlite3.connect(cfg.attributes["database_url"].removeprefix("sqlite:///"))
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE user (id INTEGER)")
        c.commit()
        left.append(c)

    monkeypatch.setattr(command, "upgrade", left_open)
    try:
        with pytest.raises(AssertionError, match="not closed and whole.*built.db-wal"):
            new_database(_url(tmp_path / "torn.db"), "0001")
    finally:
        left[0].close()
    assert not (tmp_path / "torn.db").exists() and conftest._built == {}

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.context_write_guard import ContextWriteGuard, Receipt, WriteRejected


@pytest.fixture
def guard():
    with sqlite3.connect(":memory:") as db:
        store = ContextWriteGuard(db)
        store.set_permission(1, allowed=True)
        store.set_permission(2, allowed=True)
        yield store


def test_replay_returns_original_receipt_and_rejects_changed_payload(guard):
    receipt = guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Early sessions.")
    assert receipt == Receipt("bench", 1)
    guard.write(1, 1, "edit", "request", "bench", expected_revision=1, value="Late sessions.")
    assert guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Early sessions.") == receipt
    assert guard.read(1, 1, "bench") == (2, "Late sessions.")
    with pytest.raises(WriteRejected, match="key_reused"):
        guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Other text.")


def test_owner_scope_and_revocation_are_checked_before_replay(guard):
    guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Private.")
    assert guard.read(2, 2, "bench") is None
    assert guard.write(2, 2, "create", "request", "bench", expected_revision=0, value="Other owner.") == Receipt(
        "bench", 1
    )
    with pytest.raises(WriteRejected, match="forbidden"):
        guard.write(2, 1, "create", "request", "bench", expected_revision=0, value="Private.")
    guard.set_permission(1, allowed=False)
    with pytest.raises(WriteRejected, match="forbidden"):
        guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Private.")


def test_stale_edit_cannot_overwrite_and_restore_creates_revision(guard):
    guard.write(1, 1, "create", "create", "bench", expected_revision=0, value="First.")
    guard.write(1, 1, "edit", "edit", "bench", expected_revision=1, value="Second.")
    with pytest.raises(WriteRejected, match="revision_conflict"):
        guard.write(1, 1, "edit", "stale", "bench", expected_revision=1, value="Lost update.")
    assert guard.read(1, 1, "bench") == (2, "Second.")
    assert guard.write(1, 1, "restore", "restore", "bench", expected_revision=2, restore_revision=1) == Receipt(
        "bench", 3
    )
    assert guard.read(1, 1, "bench") == (3, "First.")


def test_erased_target_cannot_replay_or_restore(guard):
    guard.write(1, 1, "create", "create", "bench", expected_revision=0, value="Erase this.")
    assert guard.erase(1, 1, "bench")
    assert not guard.erase(1, 1, "bench")
    assert guard.read(1, 1, "bench") is None
    with pytest.raises(WriteRejected, match="erased"):
        guard.write(1, 1, "create", "create", "bench", expected_revision=0, value="Erase this.")
    with pytest.raises(WriteRejected, match="erased"):
        guard.write(1, 1, "restore", "restore", "bench", expected_revision=1, restore_revision=1)


def test_failure_saves_neither_mutation_nor_receipt():
    with sqlite3.connect(":memory:") as db:
        guard = ContextWriteGuard(db)
        guard.set_permission(1, allowed=True)
        db.execute(
            "CREATE TRIGGER fail_receipt BEFORE INSERT ON context_guard_receipt "
            "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END"
        )
        with pytest.raises(sqlite3.IntegrityError, match="fixture failure"):
            guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Private.")
        assert guard.read(1, 1, "bench") is None
        assert db.execute("SELECT count(*) FROM context_guard_revision").fetchone() == (0,)
        db.execute("DROP TRIGGER fail_receipt")
        assert guard.write(1, 1, "create", "request", "bench", expected_revision=0, value="Private.") == Receipt(
            "bench", 1
        )


def test_concurrent_retries_share_one_receipt(tmp_path):
    path = tmp_path / "guard.sqlite"
    with sqlite3.connect(path) as db:
        ContextWriteGuard(db).set_permission(1, allowed=True)
    gate = Barrier(2)

    def submit():
        with sqlite3.connect(path) as db:
            guard = ContextWriteGuard(db)
            gate.wait(timeout=5)
            return guard.write(1, 1, "create", "same", "bench", expected_revision=0, value="Private.")

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(submit), executor.submit(submit)]
        assert [f.result(timeout=8) for f in futures] == [Receipt("bench", 1)] * 2
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM context_guard_revision").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM context_guard_receipt").fetchone() == (1,)

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass


class WriteRejected(ValueError):
    pass


@dataclass(frozen=True)
class Receipt:
    record_id: str
    revision: int


class ContextWriteGuard:
    def __init__(self, database: sqlite3.Connection):
        self._db = database
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS context_guard_permission (
                account INTEGER PRIMARY KEY, allowed INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS context_guard_record (
                account INTEGER NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                value TEXT, erased INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (account, id)
            );
            CREATE TABLE IF NOT EXISTS context_guard_revision (
                account INTEGER NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, value TEXT NOT NULL,
                PRIMARY KEY (account, id, revision)
            );
            CREATE TABLE IF NOT EXISTS context_guard_receipt (
                account INTEGER NOT NULL, operation TEXT NOT NULL, key TEXT NOT NULL,
                fingerprint TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY (account, operation, key)
            );
        """)

    @contextmanager
    def _transaction(self):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def _authorize(self, actor: int, account: int):
        if type(actor) is not int or type(account) is not int or actor != account or not 0 < account < 2**63:
            raise WriteRejected("forbidden")
        row = self._db.execute(
            "SELECT allowed FROM context_guard_permission WHERE account = ?", (account,)
        ).fetchone()
        if row is None or row[0] != 1:
            raise WriteRejected("forbidden")

    @staticmethod
    def _label(value: str | None, limit: int):
        return isinstance(value, str) and 0 < len(value) <= limit and bool(value.strip())

    def set_permission(self, account: int, *, allowed: bool):
        if type(account) is not int or not 0 < account < 2**63 or type(allowed) is not bool:
            raise WriteRejected("invalid_permission")
        with self._transaction():
            self._db.execute(
                "INSERT INTO context_guard_permission VALUES (?, ?) ON CONFLICT(account) "
                "DO UPDATE SET allowed = excluded.allowed", (account, int(allowed))
            )

    def _get(self, account: int, record_id: str):
        return self._db.execute(
            "SELECT revision, value, erased FROM context_guard_record WHERE account = ? AND id = ?",
            (account, record_id),
        ).fetchone()

    def read(self, actor: int, account: int, record_id: str):
        with self._transaction():
            self._authorize(actor, account)
            row = self._get(account, record_id)
            if row is None or row[2]:
                return None
            return row[:2]

    def write(self, actor: int, account: int, operation: str, key: str, record_id: str, *,
              expected_revision: int, value: str | None = None, restore_revision: int | None = None) -> Receipt:
        if operation not in ("create", "edit", "restore") or not self._label(key, 128):
            raise WriteRejected("invalid_operation_or_key")
        if not self._label(record_id, 128) or type(expected_revision) is not int or not 0 <= expected_revision < 2**63 - 1:
            raise WriteRejected("invalid_target_or_revision")
        if operation == "restore":
            if value is not None or type(restore_revision) is not int or not 0 < restore_revision < 2**63:
                raise WriteRejected("invalid_restore_revision")
        elif not self._label(value, 1024) or restore_revision is not None:
            raise WriteRejected("invalid_value")
        payload = json.dumps([record_id, expected_revision, value, restore_revision], ensure_ascii=True)
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        with self._transaction():
            self._authorize(actor, account)
            previous = self._db.execute(
                "SELECT fingerprint, id, revision FROM context_guard_receipt "
                "WHERE account = ? AND operation = ? AND key = ?", (account, operation, key)
            ).fetchone()
            if previous is not None:
                if previous[0] != fingerprint:
                    raise WriteRejected("key_reused")
                return Receipt(previous[1], previous[2])
            current = self._get(account, record_id)
            if current is not None and current[2]:
                raise WriteRejected("erased")
            if operation == "create":
                if current is not None or expected_revision != 0:
                    raise WriteRejected("revision_conflict")
            elif current is None or current[0] != expected_revision:
                raise WriteRejected("revision_conflict")
            revision = expected_revision + 1
            if operation == "restore":
                snapshot = self._db.execute(
                    "SELECT value FROM context_guard_revision WHERE account = ? AND id = ? AND revision = ?",
                    (account, record_id, restore_revision),
                ).fetchone()
                if snapshot is None:
                    raise WriteRejected("revision_not_found")
                value = snapshot[0]
            if operation == "create":
                self._db.execute(
                    "INSERT INTO context_guard_record (account, id, revision, value) VALUES (?, ?, ?, ?)",
                    (account, record_id, revision, value),
                )
            else:
                self._db.execute(
                    "UPDATE context_guard_record SET revision = ?, value = ? WHERE account = ? AND id = ?",
                    (revision, value, account, record_id),
                )
            self._db.execute(
                "INSERT INTO context_guard_revision VALUES (?, ?, ?, ?)", (account, record_id, revision, value)
            )
            self._db.execute(
                "INSERT INTO context_guard_receipt VALUES (?, ?, ?, ?, ?, ?)",
                (account, operation, key, fingerprint, record_id, revision),
            )
            return Receipt(record_id, revision)

    def erase(self, actor: int, account: int, record_id: str):
        with self._transaction():
            self._authorize(actor, account)
            row = self._get(account, record_id)
            if row is None or row[2]:
                return False
            self._db.execute(
                "UPDATE context_guard_record SET value = NULL, erased = 1 WHERE account = ? AND id = ?",
                (account, record_id),
            )
            self._db.execute("DELETE FROM context_guard_revision WHERE account = ? AND id = ?", (account, record_id))
            self._db.execute("DELETE FROM context_guard_receipt WHERE account = ? AND id = ?", (account, record_id))
            return True

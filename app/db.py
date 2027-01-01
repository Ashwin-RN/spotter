"""The database connection: one engine and one session factory, built from the settings on first use.

The same code runs on SQLite (a laptop, the tests) and Postgres (the host). The schema comes only
from the migrations in migrations/; nothing here creates tables. Importing this module never opens
a connection.

On Postgres the engine is held to fixed limits, so one busy person, a slow query or a stuck transaction
cannot hold the site:
- The pool: DB_POOL_SIZE kept connections and DB_MAX_OVERFLOW more on demand (5 and 5 by default, from
  app.config), a wait of POOL_TIMEOUT seconds for a free one, then sqlalchemy's TimeoutError, which the MCP
  wrapper and the web both show as "the database is busy". Connections are recycled after POOL_RECYCLE.
- Every connection starts with statement_timeout, lock_timeout and idle_in_transaction_session_timeout,
  sent in the connection's startup options. Set there, they are the session's defaults, so no rollback
  can undo them (a SET inside a transaction can be). A query cancelled by one is an OperationalError.
- A migration is held to the same limits but the first (SCHEMA_OPTIONS): an index or a rule on a large table takes as
  long as it takes, and a wait for a lock still ends.
- connect_timeout: a database that does not answer fails in CONNECT_TIMEOUT seconds, not the OS's minutes.
SQLite keeps SQLAlchemy's own pool and no limits: it is a laptop or the tests.
"""

import threading
from contextvars import ContextVar
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import DEFAULT_DB_MAX_OVERFLOW, DEFAULT_DB_POOL_SIZE, get_settings

# Postgres only. Fixed on purpose: they are the safety margin, not something to tune per deploy.
POOL_TIMEOUT = 10  # seconds to wait for a free pooled connection
POOL_RECYCLE = 1800  # seconds a connection is kept before it is replaced
CONNECT_TIMEOUT = 5  # seconds to open a connection
STATEMENT_TIMEOUT_MS = 15_000  # one statement
LOCK_TIMEOUT_MS = 10_000  # one wait for a lock
IDLE_IN_TRANSACTION_MS = 60_000  # a transaction left open with nothing running


def _limits(statement_ms: int) -> str:
    return (f"-c statement_timeout={statement_ms} -c lock_timeout={LOCK_TIMEOUT_MS} "
            f"-c idle_in_transaction_session_timeout={IDLE_IN_TRANSACTION_MS}")


STARTUP_OPTIONS = _limits(STATEMENT_TIMEOUT_MS)  # a person's request
SCHEMA_OPTIONS = _limits(0)  # a change of the schema (migrations/env.py): 0 is no limit

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None
# What the engine was built for: the address (kept private, it may hold a password) and the pool numbers.
_address: tuple | None = None
transaction: ContextVar[Session | None] = ContextVar("transaction", default=None)
reads: ContextVar[Session | None] = ContextVar("reads", default=None)
_lock = threading.Lock()


class DatabaseNotConfigured(RuntimeError):
    """The settings give no usable database (Settings.database_problem says why)."""


def utcnow() -> datetime:
    """The one clock: the current time, timezone-aware, in UTC."""
    return datetime.now(timezone.utc)


def postgres_options(pool_size: int = DEFAULT_DB_POOL_SIZE, max_overflow: int = DEFAULT_DB_MAX_OVERFLOW,
                     options: str = STARTUP_OPTIONS) -> dict:
    """create_engine's keyword arguments for Postgres: the pool and the connection limits (module notes)."""
    return {"pool_size": pool_size, "max_overflow": max_overflow, "pool_timeout": POOL_TIMEOUT,
            "pool_recycle": POOL_RECYCLE,
            "connect_args": {"connect_timeout": CONNECT_TIMEOUT, "options": options}}


def make_engine(address: str, pool_size: int = DEFAULT_DB_POOL_SIZE,
                max_overflow: int = DEFAULT_DB_MAX_OVERFLOW, options: str = STARTUP_OPTIONS) -> Engine:
    """An engine for this address. On Postgres, with the pool and the limits; the pool numbers are ignored
    on SQLite. Builds no connection."""
    postgres = make_url(address).get_backend_name() == "postgresql"
    extra = postgres_options(pool_size, max_overflow, options) if postgres else {}
    engine = create_engine(address, pool_pre_ping=True, hide_parameters=True, **extra)  # no bound value in an error
    if engine.dialect.name == "sqlite":
        # Postgres always enforces foreign keys; make SQLite do the same, so cascades behave alike.
        @event.listens_for(engine, "connect")
        def _foreign_keys_on(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


def get_engine() -> Engine:
    """The engine for the current settings' database. Rebuilt when the settings point elsewhere.
    Raises DatabaseNotConfigured when there is no usable database, so nothing silently writes to a
    throwaway file."""
    global _engine, _factory, _address
    settings = get_settings()
    if settings.database_problem:
        raise DatabaseNotConfigured(settings.database_problem)
    from app import weight_store
    wanted = (settings.database_url, settings.db_pool_size, settings.db_max_overflow)
    with _lock:
        if _engine is None or wanted != _address:
            _dispose()
            _engine = make_engine(*wanted)
            _factory = sessionmaker(_engine, expire_on_commit=False)

            @event.listens_for(_factory, "after_begin")
            def check_stores(session, transaction, connection):
                # One admission check per pool connection. Never read account data before
                # acquiring a mutation lock. The account's lock asks again under it.
                if transaction.nested or connection.info.get("admitted"):
                    return
                weight_store.verify(connection)
                connection.info["admitted"] = True

            _address = wanted
        return _engine


def session_factory() -> sessionmaker[Session]:
    get_engine()
    factory = _factory
    assert factory is not None
    return factory


def new_session() -> Session:
    """A session the caller closes. Rows stay readable after commit (expire_on_commit is off)."""
    return session_factory()()


@contextmanager
def session_scope() -> Iterator[Session]:
    """One unit of work: commits when the block ends, rolls back if it raises, always closes."""
    existing = transaction.get()
    if existing is not None:
        yield existing
        return
    session = new_session()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def reading() -> Iterator[Session]:
    """The one session of all that is read inside, as of one moment: whoever opens another inside is given this one. What was
    asked of the database once is not asked again (_asked_once). So nothing is written through it (common.lock_user), and
    what has to see a change made since, such as the last check of a consent, opens a new_session. What was read stays readable
    after, as rows of any closed session do. A statement that fails ends the session for everyone in it on Postgres, so a part
    that may fail and be left out goes in a begin_nested."""
    held = reads.get()
    if held is not None:
        yield held
        return
    with new_session() as session:
        session.info[_ASKED] = {}
        event.listen(session, "do_orm_execute", _asked_once)
        snapshot(session)
        token = reads.set(session)
        try:
            yield session
        finally:
            reads.reset(token)


_ASKED = "asked"  # {a statement and its values: what came back}


def _asked_once(state) -> object | None:
    """What came back the first time, for the same statement with the same values. None lets a statement run."""
    asked = state.statement._generate_cache_key()
    if asked is None or not state.is_select or state.is_column_load or state.is_relationship_load:
        return None
    held = state.session.info[_ASKED]
    name = asked.key, repr([value.effective_value for value in asked.bindparams]), repr(state.parameters)
    if name not in held:
        held[name] = state.invoke_statement().freeze()
    return held[name]()


def snapshot(session: Session) -> None:
    """From here on the session reads the record as of one moment. Before anything else is asked through it, and with no trip of
    its own: both options go out with Postgres's BEGIN."""
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        session.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})
    elif bind.dialect.name == "sqlite":
        driver = session.connection().connection.driver_connection
        if not driver.in_transaction:
            driver.execute("BEGIN")


def dispose() -> None:
    """Close every pooled connection and forget the engine. The next use builds a new one."""
    with _lock:
        _dispose()


def _dispose() -> None:
    global _engine, _factory, _address
    if _engine is not None:
        _engine.dispose()
    _engine = _factory = _address = None

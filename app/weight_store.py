"""The weight store, and what every store shares: the counter each kind takes its ids from, and what the database must be
for this code to run on it (verify, missing_rights)."""
from hashlib import sha256
from typing import NamedTuple

from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.models import Base, UtcDateTime
from migrations import details_v1
from migrations.notes_v1 import extend
from migrations.weight_v1 import tables

writer, readings, history, receipts, pending = tables(Base.metadata, UtcDateTime())
extend(readings)  # its notes (0035)
details_v1.extend(history)  # the request that kept a version (0037)
LIMIT = 2_147_483_647
# The one revision this code runs at: the last, where every table it names is there and none it does not know. An earlier
# one would lack tables the purge and the account delete read (review, 2026-12-19).
REVISION = "0038"
# Each kind's table, whose ids the kind's counter gives out. Frozen in migrations/versions/0033 too.
TABLES = {"bodyweight": "weight_reading", "measurement": "measurement_event", "lift_session": "activity_session",
          "cardio_entry": "activity_cardio", "climb": "activity_climb", "saved_food": "food_saved",
          "food_entry": "food_log", "goal": "plan_goal", "routine": "plan_routine", "program": "plan_program",
          "note": "memory_note"}
EXHAUSTED = "2200H"  # PostgreSQL's sequence_generator_limit_exceeded


class Weight(Base):
    __tablename__ = readings.name
    __table__ = readings
    public_kind = "bodyweight"


class PriorWeight(Base):
    __tablename__ = history.name
    __table__ = history


class Receipt(Base):
    __tablename__ = receipts.name
    __table__ = receipts


class Proposal(Base):
    __tablename__ = pending.name
    __table__ = pending


class WrongWriter(RuntimeError):
    pass


def receipt_key(key):
    return sha256(key.encode("ascii")).hexdigest()


def revoke(s, uid):
    from app.services.weight import invalidate
    invalidate(s, uid)


def verify(connection) -> None:
    """The database is at the revision this code runs at and every kind has its counter, else WrongWriter. The one check of
    the two: the app's start, a connection's first use (db.get_engine) and the account's lock (common.lock_user) all ask
    it, so no write reaches a database the start would refuse."""
    version = connection.scalar(text("SELECT version_num FROM alembic_version"))
    if version != REVISION:
        raise wrong_revision(version)
    # A plain read: never a shared lock on a counter here. Different accounts may both need to advance it later in this
    # transaction.
    counted = set(connection.scalars(select(writer.c.kind).where(writer.c.generation == 1)))
    lost, strange = sorted(TABLES.keys() - counted), sorted(counted - TABLES.keys())
    if lost:
        raise WrongWriter(f"The database has no counter for {', '.join(lost)}.")
    if strange:
        raise WrongWriter(f"The database counts a kind this code does not know: {', '.join(strange)}.")


def wrong_revision(*found) -> WrongWriter:
    at = ", ".join(filter(None, found)) or "none"
    return WrongWriter(f"The database has to be at revision {REVISION}. It is at {at}.")


# ---------------------------------------------------------------- the rights of the database's role

READ_ONLY = ("alembic_version", writer.name)  # the site reads these; on PostgreSQL it never writes them


class Missing(NamedTuple):
    """One thing the role lacks: what it is about (database, schema, table or sequence), its name and the right."""
    what: str
    name: str
    right: str


def wanted_rights() -> list[tuple[str, str, str | None, str]]:
    """Everything the site's role needs, as (what, name, column, right), from the tables the code names. A row with a
    column asks for the sequence that column takes its numbers from."""
    from app import import_store  # noqa: F401 - the last tables Base.metadata lacks without it; it imports this module

    asked = [("database", "", None, "CONNECT"), ("schema", "", None, "USAGE")]
    asked += [("table", name, None, "SELECT") for name in READ_ONLY]
    for table in Base.metadata.sorted_tables:
        if table.name in READ_ONLY:
            continue
        asked += [("table", table.name, None, right) for right in ("SELECT", "INSERT", "UPDATE", "DELETE")]
        if table.autoincrement_column is not None:
            asked.append(("sequence", table.name, table.autoincrement_column.name, "USAGE"))
    return asked + [("sequence", sequence(kind), None, "USAGE") for kind in TABLES]


def missing_rights(c) -> list[Missing]:
    """What this connection's role lacks of wanted_rights, in one statement; [] when it lacks nothing, and on SQLite. An
    object that is not there, or that this connection may not see, is missing too. PostgreSQL gives a sequence's next
    number for USAGE or for UPDATE, so either will do. A read: it grants nothing."""
    if c.dialect.name != "postgresql":
        return []
    asked = wanted_rights()
    rows = c.execute(text("""
        WITH asked AS (
            SELECT place, what, name, source, needed,
                   CASE WHEN what IN ('table', 'sequence') THEN to_regclass(quote_ident(name)) END AS object
              FROM unnest(CAST(:whats AS text[]), CAST(:names AS text[]), CAST(:sources AS text[]),
                          CAST(:rights AS text[])) WITH ORDINALITY AS t(what, name, source, needed, place)
        ), named AS (
            SELECT place, what, name, source, needed, CAST(CASE
                     WHEN source IS NULL THEN object
                     WHEN object IS NOT NULL
                          THEN CAST(pg_get_serial_sequence(quote_ident(name), source) AS regclass)
                   END AS oid) AS object
              FROM asked
        )
        SELECT what, COALESCE(NULLIF(name, ''), 'this one') AS name, source, needed,
               object IS NOT NULL AS there, CASE what
                 WHEN 'database' THEN has_database_privilege(CAST(current_database() AS text), needed)
                 WHEN 'schema' THEN has_schema_privilege(
                      (SELECT relnamespace FROM pg_class WHERE oid = to_regclass(quote_ident(:home))), needed)
                 WHEN 'table' THEN has_table_privilege(object, needed)
                 ELSE has_sequence_privilege(object, needed || ', UPDATE') END AS held
          FROM named ORDER BY place"""),
                     {"home": writer.name, "whats": [row[0] for row in asked], "names": [row[1] for row in asked],
                      "sources": [row[2] for row in asked], "rights": [row[3] for row in asked]}).all()
    # A column with no sequence behind it needs no right to one; its table's own rows say when the table is not there.
    return [Missing(row.what, row.name if row.source is None else f"of {row.name}.{row.source}", row.needed)
            for row in rows if not row.held and (row.source is None or row.there)]


def shut_schema(c) -> str | None:
    """PostgreSQL: a schema that holds alembic_version and that this role may not use, so that nothing in it can be seen:
    to this role the database looks like one no migration has run on. None when there is none, and on SQLite."""
    if c.dialect.name != "postgresql":
        return None
    return c.scalar(text("SELECT nspname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace WHERE "
                         "relname = 'alembic_version' AND NOT has_schema_privilege(pg_namespace.oid, 'USAGE') "
                         "ORDER BY nspname LIMIT 1"))


# ---------------------------------------------------------------- the ids

def sequence(kind) -> str:
    """The name of a kind's id sequence on PostgreSQL (0033): one of the allowlisted kinds only."""
    if kind not in TABLES:
        raise WrongWriter("No such kind.")
    return f"fitness_id_{kind}"


def allocate_many(s, kind, n) -> list[int]:
    """n new ids of a kind, in ascending order: the first to the first entry written. On PostgreSQL from the kind's
    sequence (0033), so writers of different accounts never wait on each other for an id; a rolled
    back transaction leaves a gap, and no reader assumes ids without gaps. On SQLite the guarded counter, n at once
    (one writer holds the whole database there)."""
    if type(n) is not int or n < 1:
        raise ValueError("n is a whole number from 1.")
    if s.get_bind().dialect.name != "postgresql":
        last = s.scalar(update(writer).where(writer.c.kind == kind, writer.c.generation == 1,
                                            writer.c.last_id <= LIMIT - n)
                        .values(last_id=writer.c.last_id + n).returning(writer.c.last_id))
        if last is None:
            raise WrongWriter("No counter, or an exhausted ID range.")
        return list(range(last - n + 1, last + 1))
    name = sequence(kind)
    try:
        if n == 1:
            ids = [s.scalar(text("SELECT nextval(CAST(:seq AS regclass))"), {"seq": name})]
        else:
            ids = list(s.scalars(text("SELECT nextval(CAST(:seq AS regclass)) FROM generate_series(1, :n)"),
                                 {"seq": name, "n": n}))
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == EXHAUSTED:
            raise WrongWriter("Exhausted ID range.") from exc
        raise
    return sorted(ids)


def allocate(s, kind="bodyweight"):
    return allocate_many(s, kind, 1)[0]


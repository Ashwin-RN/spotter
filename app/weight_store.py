"""Selection and fencing of the weight store. The cutover is explicit and irreversible."""
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256

from sqlalchemy import select, update, func, text, delete
from sqlalchemy.exc import DBAPIError

from app import db
from app.config import REBUILD_FLAG, WRITER_VARIABLES, get_settings
from app.models import Base, Bodyweight, UtcDateTime, WriteKey
from migrations import details_v1
from migrations.notes_v1 import extend
from migrations.weight_v1 import tables

writer, readings, history, receipts, pending = tables(Base.metadata, UtcDateTime())
extend(readings)  # its notes (0035)
details_v1.extend(history)  # the request that kept a version (0037)
LIMIT = 2_147_483_647
# Each switched domain: its row in fitness_writer, the revision that adds its tables, and the setting that selects it.
# One writer serves them all. Weight switches first; a later domain is added here and nowhere else.
DOMAINS = (("bodyweight", "0023", "weight_writer"), ("measurement", "0024", "measure_writer"),
           ("lift_session", "0025", "activity_writer"), ("cardio_entry", "0025", "activity_writer"),
           ("climb", "0025", "activity_writer"),
           ("saved_food", "0026", "food_writer"), ("food_entry", "0026", "food_writer"),
           ("goal", "0027", "plan_writer"), ("routine", "0027", "plan_writer"), ("program", "0027", "plan_writer"),
           ("note", "0028", "memory_writer"))
# The heads a switched process can run at: each domain's, 0029, the record of imports (Stage 9), 0030, the import
# page's mappings and choices, 0031, a person's own exercises, 0032, unknown file shapes and the undo record,
# 0033, one id sequence per kind on PostgreSQL, 0034, an import written in parts, 0035, a note on every entry,
# 0036, what a person says of a day with the targets they had, and 0037, what they say of a set or an entry beside its
# numbers, which switch nothing of their own.
SEQUENCES = "0033"
REVISIONS = tuple(sorted({revision for _, revision, _ in DOMAINS} | {"0029", "0030", "0031", "0032", SEQUENCES,
                                                                     "0034", "0035", "0036", "0037"}))
# Each kind's table, whose ids the kind's counter gives out. Frozen in migrations/versions/0033 too.
TABLES = {"bodyweight": "weight_reading", "measurement": "measurement_event", "lift_session": "activity_session",
          "cardio_entry": "activity_cardio", "climb": "activity_climb", "saved_food": "food_saved",
          "food_entry": "food_log", "goal": "plan_goal", "routine": "plan_routine", "program": "plan_program",
          "note": "memory_note"}
EXHAUSTED = "2200H"  # PostgreSQL's sequence_generator_limit_exceeded


def selected(settings=None):
    """The domains this process is set to use, in order."""
    settings = settings or get_settings()
    return [domain for domain in DOMAINS if getattr(settings, domain[2])]


def heads_for(settings=None):
    """The one revision a switched process starts at: the last, where every table the code names is there. An
    earlier one would lack tables the purge and the account delete read (review, 2026-12-19)."""
    return (REVISIONS[-1],)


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


def active():
    settings = get_settings()
    return bool(settings.rebuild_enabled and settings.weight_writer)


def receipt_key(key):
    return sha256(key.encode("ascii")).hexdigest()


def revoke(s, uid):
    if active():
        from app.services.weight import invalidate
        invalidate(s, uid)


def model():
    return Weight if active() else Bodyweight


def verify(connection, settings=None) -> frozenset[str]:
    """The kinds that have switched on this database, once the settings fit them, else WrongWriter. Its words name
    the settings and the kinds, never a writer's name."""
    settings = settings or get_settings()
    if settings.stores_problem:
        raise WrongWriter(settings.stores_problem)
    # Activation is exclusive. Never take a shared lock on the allocation counter
    # here. Different accounts may both need to advance it later in this transaction.
    # The rows exist only after a switch. Retired tables remain fenced
    # by trigger and database grants even if the selected process is stale.
    rows = {found.kind: found for found in connection.execute(select(writer))}
    if not rows and not settings.weight_writer:
        return frozenset()
    strange = sorted(set(rows) - {kind for kind, _, _ in DOMAINS})
    if strange:
        raise WrongWriter(f"The database has switched a store this code does not know: {', '.join(strange)}.")
    unset, early, other = {}, {}, {}  # {setting's variable: the kinds it does not fit}
    for kind, _, field in DOMAINS:
        chosen, found = getattr(settings, field), rows.get(kind)
        if chosen and found is None:
            early.setdefault(WRITER_VARIABLES[field], []).append(kind)
        elif found is not None and not chosen:
            unset.setdefault(WRITER_VARIABLES[field], []).append(kind)
        elif found is not None and (found.generation, found.writer) != (1, chosen):
            other.setdefault(WRITER_VARIABLES[field], []).append(kind)
    if unset and not settings.rebuild_enabled:
        unset = {REBUILD_FLAG: [], **unset}
    wrong = [f"{says} ({', '.join(kind for kinds in found.values() for kind in kinds)}): {', '.join(found)}."
             for says, found in (("Not set, and the database has switched", unset),
                                 ("Set, and the database has not switched", early),
                                 ("Not the name the database switched to", other)) if found]
    if wrong:
        raise WrongWriter(" ".join(wrong))
    version = connection.scalar(text("SELECT version_num FROM alembic_version"))
    if version not in REVISIONS:
        raise WrongWriter("Weight storage needs revision 0023.")
    # On PostgreSQL every new id comes from its kind's sequence (allocate_many), which 0033 makes: before it, none
    if connection.dialect.name == "postgresql" and version < SEQUENCES:
        raise WrongWriter(f"Switched storage on PostgreSQL needs revision {SEQUENCES}.")
    for kind, revision, _ in DOMAINS:
        if kind in rows and version < revision:
            raise WrongWriter(f"The {kind} store needs revision {revision}.")
    return frozenset(rows)


def scrub_kept(c) -> None:
    """Every person's kept answers emptied, as weight.invalidate empties one person's, and the held proposals gone: a
    key then answers "already done" until it expires. Run in the transaction that switches a later store, so a
    keyed write kept before the switch is never replayed with an id of the table it retired. Weight's own switch
    keeps no answer (carry_keys), so it needs none."""
    c.execute(delete(pending))
    c.execute(update(receipts).values(answer=None, fingerprint=None, authority=None, proposal=None))


def carry_keys(c) -> None:
    """Weight's own step: each unexpired write key becomes a receipt with no answer, and write_key is emptied. It
    retains only protection against an old request being submitted again."""
    from app.calllog import KEY_HOURS
    now = db.utcnow()
    kept = c.execute(select(WriteKey.user_id, WriteKey.key, WriteKey.function, WriteKey.created_at).where(
        WriteKey.created_at >= now - timedelta(hours=KEY_HOURS)))
    carried = [dict(user_id=row.user_id, key=receipt_key(row.key), operation=row.function,
                    expires_at=row.created_at + timedelta(hours=KEY_HOURS)) for row in kept]
    if carried:
        c.execute(receipts.insert(), carried)
    c.execute(delete(WriteKey))


@dataclass(frozen=True)
class Area:
    """What one area's switch needs to know: switch() reads nothing else of it. Each store gives its own by a function
    (area), never while it is imported: the stores and app.models import each other. All six: fitness_store.areas()."""
    name: str
    old: dict[str, type]  # each public kind, and the model whose table it leaves
    retired: dict[str, str]  # each old table that takes no more writes, and what its trigger is named after
    keys: Callable  # what becomes of the answers kept for write keys: carry_keys or scrub_kept
    first: bool = False  # weight: every other area needs it switched, to the same writer

    @property
    def revision(self) -> str:
        """The migration that adds its tables, from DOMAINS."""
        return next(revision for kind, revision, _ in DOMAINS if kind in self.old)


@contextmanager
def exclusive(engine, tables):
    """One transaction that nothing else can read or write beside, committed whole or not at all. SQLite: BEGIN
    EXCLUSIVE is its first statement, as the driver commits a trigger made outside a transaction by itself.
    PostgreSQL: the tables in the order given, each ACCESS EXCLUSIVE, with a limit on the wait for them and none on a
    statement (the app's own limit on one would cut a long read)."""
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN EXCLUSIVE")
        else:
            names = ", ".join(c.dialect.identifier_preparer.quote(name) for name in tables)
            c.exec_driver_sql(f"SET LOCAL lock_timeout = {db.LOCK_TIMEOUT_MS}")
            c.exec_driver_sql("SET LOCAL statement_timeout = 0")
            c.exec_driver_sql(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE")
        yield c


def own_sequence(c, table) -> str | None:
    """PostgreSQL: the sequence a table's id column owns, as a quoted, qualified name. None with none, and on SQLite."""
    if c.dialect.name != "postgresql":
        return None
    return c.scalar(text("SELECT pg_get_serial_sequence(quote_ident(CAST(:name AS text)), 'id')"), {"name": table})


def reached(c, sequence) -> int:
    """The last id a sequence gave, 0 for no sequence. One not called yet gives its last_value next."""
    if not sequence:
        return 0
    last, called = c.exec_driver_sql(f"SELECT last_value, is_called FROM {sequence}").one()
    return last if called else last - 1


def given(c, old) -> int:
    """The highest id an old table can be shown to have given: of its rows and, on PostgreSQL, of its own sequence, so
    a deleted row's id counts there. 0 for a table whose ids are not whole numbers (the pilot's notes): it gave out
    none of the writer's."""
    ids = old.__table__.c.id
    if ids.type.python_type is not int:
        return 0
    return max(c.scalar(select(func.max(ids))) or 0, reached(c, own_sequence(c, old.__table__.name)))


def retire(c, table, name) -> None:
    """The old table takes no insert and no update from here on."""
    if c.dialect.name == "sqlite":
        for operation in ("INSERT", "UPDATE"):
            c.exec_driver_sql(f"CREATE TRIGGER retired_{name}_{operation} BEFORE {operation} ON {table} "
                              f"BEGIN SELECT RAISE(ABORT, 'retired {name} writer'); END")
        return
    c.exec_driver_sql(f"""CREATE FUNCTION retired_{name}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'retired {name} writer'; END $$""")
    c.exec_driver_sql(f"CREATE TRIGGER retired_{name} BEFORE INSERT OR UPDATE ON {table} "
                      f"FOR EACH ROW EXECUTE FUNCTION retired_{name}()")


def switch(c, area: Area, name, floors) -> None:
    """Switch one area to the writer called name, in the transaction exclusive() opened, or raise WrongWriter with
    nothing kept. floors: {public kind: the highest id its old table ever gave out, deleted rows included}. Its
    checks, its rows in fitness_writer, its sequences, the kept answers, then the old tables' triggers."""
    if (not name or name == "legacy" or len(name) > 64 or set(floors) != set(area.old) or
            any(type(n) is not int or not 0 <= n < LIMIT for n in floors.values())):
        raise WrongWriter("A distinct writer and a proven, unexhausted ID range for each kind are required.")
    version = c.scalar(text("SELECT version_num FROM alembic_version")) or ""
    if not (version in REVISIONS if area.first else version >= area.revision):
        raise WrongWriter(f"Upgrade to {area.revision} before activation.")
    rows = {row.kind: row for row in c.execute(select(writer))}
    held = rows.get(DOMAINS[0][0])
    if not area.first and (held is None or (held.generation, held.writer) != (1, name)):
        raise WrongWriter("Weight storage switches first, to the same writer.")
    if any(kind in rows for kind in area.old):
        raise WrongWriter(f"The {area.name} store has already switched.")
    for kind, old in area.old.items():
        if floors[kind] < given(c, old):
            raise WrongWriter(f"The declared floor for {kind} misses allocated IDs.")
        c.execute(writer.insert().values(kind=kind, generation=1, writer=name, last_id=floors[kind]))
        seed(c, kind, floors[kind])
    area.keys(c)
    for table, called in area.retired.items():
        retire(c, table, called)


def switch_alone(engine, area: Area, name, floors) -> None:
    """One area in a transaction of its own: what the three activate functions do."""
    with exclusive(engine, (writer.name, *area.retired)) as c:
        switch(c, area, name, floors)


def area() -> Area:
    return Area("weight", {"bodyweight": Bodyweight}, {Bodyweight.__tablename__: "weight"}, carry_keys, first=True)


def activate(engine, *, writer, historical_max):
    """For isolated rehearsals only. The caller attests the historical allocation high water mark. The move of a whole
    database is app/move.py."""
    switch_alone(engine, area(), writer, {"bodyweight": historical_max})


def sequence(kind) -> str:
    """The name of a kind's id sequence on PostgreSQL (0033): one of the allowlisted kinds only."""
    if kind not in TABLES:
        raise WrongWriter("No such kind.")
    return f"fitness_id_{kind}"


def seed(c, kind, floor) -> None:
    """In an activation's transaction, under its exclusive lock on fitness_writer: on PostgreSQL the kind's sequence is
    set so its next id is 1 + the highest of the floor and every id its table holds. RESTART, never setval: a
    transaction rolled back or cut off leaves a restarted sequence as it was, and a setval stays. Refused before 0033
    (no sequence) and when the range is spent. SQLite keeps the guarded counter, so nothing is done there."""
    if c.dialect.name != "postgresql":
        return
    name = sequence(kind)
    if c.scalar(text("SELECT to_regclass(:seq)"), {"seq": name}) is None:
        raise WrongWriter(f"Upgrade to {SEQUENCES} before activation.")
    top = max(floor, c.scalar(text(f"SELECT COALESCE(MAX(id), 0) FROM {TABLES[kind]}")) or 0)
    if top >= LIMIT:
        raise WrongWriter("Exhausted ID range.")
    c.exec_driver_sql(f"ALTER SEQUENCE {name} RESTART WITH {top + 1}")


def fence(s, kind) -> None:
    """The writer's check, once per kind per transaction (a savepoint counts as its own), before its first new id:
    the kind's row is generation 1 of this process's writer, else WrongWriter. A plain read, so it locks no row: it
    holds ACCESS SHARE on fitness_writer to the end of the transaction, and every cutover takes ACCESS EXCLUSIVE on
    that table first (the three activators), so none can change a kind's writer under a transaction that passed."""
    at = s.get_nested_transaction() or s.get_transaction()
    held = s.info.get("fenced")
    if held is None or held[0] is not at:
        held = (at, set())
        s.info["fenced"] = held
    if kind in held[1]:
        return
    found = s.scalar(select(writer.c.kind).where(writer.c.kind == kind, writer.c.generation == 1,
                                                 writer.c.writer == get_settings().weight_writer))
    if found is None:
        raise WrongWriter("Stale writer.")
    held[1].add(kind)


def allocate_many(s, kind, n) -> list[int]:
    """n new ids of a kind, in ascending order: the first to the first entry written. On PostgreSQL from the kind's
    sequence (0033) after the fence, so writers of different accounts never wait on each other for an id; a rolled
    back transaction leaves a gap, and no reader assumes ids without gaps. On SQLite the guarded counter, n at once
    (one writer holds the whole database there)."""
    if type(n) is not int or n < 1:
        raise ValueError("n is a whole number from 1.")
    if s.get_bind().dialect.name != "postgresql":
        last = s.scalar(update(writer).where(writer.c.kind == kind, writer.c.generation == 1,
                                            writer.c.writer == get_settings().weight_writer,
                                            writer.c.last_id <= LIMIT - n)
                        .values(last_id=writer.c.last_id + n).returning(writer.c.last_id))
        if last is None:
            raise WrongWriter("Stale writer or exhausted ID range.")
        return list(range(last - n + 1, last + 1))
    name = sequence(kind)
    fence(s, kind)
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


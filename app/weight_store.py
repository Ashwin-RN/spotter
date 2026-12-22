"""Selection and fencing of the weight store. The cutover is explicit and irreversible."""
from hashlib import sha256

from sqlalchemy import select, update, func, text, delete
from sqlalchemy.exc import DBAPIError

from app import db
from app.config import get_settings
from app.models import Base, Bodyweight, UtcDateTime, WriteKey
from migrations.notes_v1 import extend
from migrations.weight_v1 import tables

writer, readings, history, receipts, pending = tables(Base.metadata, UtcDateTime())
extend(readings)  # its notes (0035)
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
# 0033, one id sequence per kind on PostgreSQL, 0034, an import written in parts, and 0035, a note on every entry,
# which switch nothing of their own.
SEQUENCES = "0033"
REVISIONS = tuple(sorted({revision for _, revision, _ in DOMAINS} | {"0029", "0030", "0031", "0032", SEQUENCES,
                                                                     "0034", "0035"}))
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


def verify(connection, settings=None):
    settings = settings or get_settings()
    if settings.weight_writer and not settings.rebuild_enabled:
        raise WrongWriter("Weight writer requires the rebuild flag.")
    query = select(writer).where(writer.c.kind == "bodyweight")
    # Activation is exclusive. Never take a shared lock on the allocation counter
    # here. Different accounts may both need to advance it later in this transaction.
    row = connection.execute(query).one_or_none()
    # The activation row exists only after a switch. Retired tables remain fenced
    # by trigger and database grants even if the selected process is stale.
    if row is None and not settings.weight_writer:
        return
    if row is None or (row.generation, row.writer) != (1, settings.weight_writer):
        raise WrongWriter("This process cannot use the selected weight store.")
    version = connection.scalar(text("SELECT version_num FROM alembic_version"))
    if row.generation and version not in REVISIONS:
        raise WrongWriter("Weight storage needs revision 0023.")
    # On PostgreSQL every new id comes from its kind's sequence (allocate_many), which 0033 makes: before it, none
    if row.generation and connection.dialect.name == "postgresql" and version < SEQUENCES:
        raise WrongWriter(f"Switched storage on PostgreSQL needs revision {SEQUENCES}.")
    rows = {found.kind: found for found in connection.execute(select(writer))}
    for kind, revision, field in DOMAINS[1:]:
        chosen, found = getattr(settings, field), rows.get(kind)
        if chosen and chosen != settings.weight_writer:
            raise WrongWriter("One writer serves every switched store.")
        if found is None and not chosen:
            continue
        if found is None or (found.generation, found.writer) != (1, chosen) or version < revision:
            raise WrongWriter(f"This process cannot use the selected {kind} store.")


def scrub_kept(c) -> None:
    """Every person's kept answers emptied, as weight.invalidate empties one person's, and the held proposals gone: a
    key then answers "already done" until it expires. Run in the transaction that switches a later store, so a
    keyed write kept before the switch is never replayed with an id of the table it retired. Weight's own switch
    keeps no answer (activate), so it needs none."""
    c.execute(delete(pending))
    c.execute(update(receipts).values(answer=None, fingerprint=None, authority=None, proposal=None))


def activate(engine, *, writer, historical_max):
    """For isolated rehearsals only. The caller attests the historical allocation high water mark."""
    from app.weight_store import writer as state
    if (not writer or writer == "legacy" or len(writer) > 64 or
            type(historical_max) is not int or not 0 <= historical_max < LIMIT):
        raise WrongWriter("A distinct writer and proven, unexhausted ID range are required.")
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN EXCLUSIVE")
        else:
            c.exec_driver_sql("LOCK TABLE bodyweight, fitness_writer IN ACCESS EXCLUSIVE MODE")
        if c.scalar(text("SELECT version_num FROM alembic_version")) not in REVISIONS:
            raise WrongWriter("Upgrade to 0023 before activation.")
        allocated = c.scalar(select(func.max(Bodyweight.id))) or 0
        if c.dialect.name == "postgresql":
            seq = c.scalar(text("SELECT pg_get_serial_sequence('bodyweight','id')"))
            if seq:
                allocated = max(allocated, c.scalar(text("SELECT pg_sequence_last_value(CAST(:seq AS regclass))"),
                                                     {"seq": seq}) or 0)
        if historical_max < allocated:
            raise WrongWriter("The declared floor misses allocated IDs.")
        if c.scalar(select(state.c.generation).where(state.c.kind == "bodyweight")) is not None:
            raise WrongWriter("Weight storage has already switched.")
        c.execute(state.insert().values(kind="bodyweight", generation=1, writer=writer, last_id=historical_max))
        seed(c, "bodyweight", historical_max)
        # Retain only protection against an old request being submitted again.
        from app.calllog import KEY_HOURS
        from datetime import timedelta
        now = db.utcnow()
        for row in c.execute(select(WriteKey.__table__).where(
                WriteKey.created_at >= now - timedelta(hours=KEY_HOURS))):
            c.execute(receipts.insert().values(user_id=row.user_id, key=receipt_key(row.key), operation=row.function,
                                               expires_at=row.created_at + timedelta(hours=KEY_HOURS)))
        c.execute(delete(WriteKey))
        if c.dialect.name == "sqlite":
            for operation in ("INSERT", "UPDATE"):
                c.exec_driver_sql(f"CREATE TRIGGER retired_weight_{operation} BEFORE {operation} ON bodyweight "
                                  "BEGIN SELECT RAISE(ABORT, 'retired weight writer'); END")
        else:
            c.exec_driver_sql("""CREATE FUNCTION retired_weight() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'retired weight writer'; END $$""")
            c.exec_driver_sql("CREATE TRIGGER retired_weight BEFORE INSERT OR UPDATE ON bodyweight "
                              "FOR EACH ROW EXECUTE FUNCTION retired_weight()")


def sequence(kind) -> str:
    """The name of a kind's id sequence on PostgreSQL (0033): one of the allowlisted kinds only."""
    if kind not in TABLES:
        raise WrongWriter("No such kind.")
    return f"fitness_id_{kind}"


def seed(c, kind, floor) -> None:
    """In an activation's transaction, under its exclusive lock on fitness_writer: on PostgreSQL the kind's sequence is
    set so its next id is 1 + the highest of the floor and every id its table holds. Refused before 0033 (no sequence)
    and when the range is spent. SQLite keeps the guarded counter, so nothing is done there."""
    if c.dialect.name != "postgresql":
        return
    name = sequence(kind)
    if c.scalar(text("SELECT to_regclass(:seq)"), {"seq": name}) is None:
        raise WrongWriter(f"Upgrade to {SEQUENCES} before activation.")
    top = max(floor, c.scalar(text(f"SELECT COALESCE(MAX(id), 0) FROM {TABLES[kind]}")) or 0)
    if top >= LIMIT:
        raise WrongWriter("Exhausted ID range.")
    c.execute(text("SELECT setval(CAST(:seq AS regclass), :value, false)"), {"seq": name, "value": top + 1})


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


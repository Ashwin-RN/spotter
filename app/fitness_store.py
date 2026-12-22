"""The switched stores for activities (Stage 4), food (Stage 5), plans (Stage 6) and private notes (Stage 7, its models
in memory_store), and how a reader picks one.

Each switched model carries the columns of the model it takes over from, under the same names, so the services that
read and write lift sessions, sets, cardio, saved foods and food entries work on either: a function that names
LiftSession takes `LiftSession, LiftSet = fitness_store.lifts()` first. Beside those columns each has a revision, and
an entry has the zone its day was taken in and the time when it is known.

public_kind is the kind the person and the assistant know the entry by ("lift_session"), whatever its table is
called. ids come from fitness_writer, above every id the old table ever gave out, so an old reference never reaches
a new row. A new row is given its id, its times, its revision and its zone when it is first flushed.
The switch is explicit and irreversible, and follows the weight store's: one writer for the process."""
import json
from datetime import date

from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.orm import Session as OrmSession, relationship

from app import db, weight_store
from app.config import get_settings
from app.context_models import ContextClimb, ContextRecord
from app.memory_store import MemoryNote
from app.models import (
    Base, CardioEntry, EntryVersion, Exercise, FoodEntry, Goal, LiftSession, LiftSet, Program, Routine, SavedFood,
    User, UtcDateTime,
)
from migrations.activity_v1 import tables as activity_tables
from migrations.food_v1 import tables as food_tables
from migrations.notes_v1 import extend
from migrations.plan_v1 import tables as plan_tables

sessions, parts, cardio, climbs, revisions = activity_tables(Base.metadata, UtcDateTime())
saved, eaten = food_tables(Base.metadata, UtcDateTime())
extend(climbs, eaten)  # their notes (0035); sessions and cardio have had one from the start
goals, routines, programs, changes = plan_tables(Base.metadata, UtcDateTime())


class ActivitySession(Base):
    __tablename__ = sessions.name
    __table__ = sessions
    public_kind = "lift_session"
    sets = relationship("ActivitySet", back_populates="session", order_by=parts.c.set_number,
                        cascade="all, delete-orphan", passive_deletes=True)


class ActivitySet(Base):
    __tablename__ = parts.name
    __table__ = parts
    session = relationship(ActivitySession, back_populates="sets")
    exercise = relationship(Exercise)


class ActivityCardio(Base):
    __tablename__ = cardio.name
    __table__ = cardio
    public_kind = "cardio_entry"
    exercise = relationship(Exercise)


class ActivityClimb(Base):
    __tablename__ = climbs.name
    __table__ = climbs
    public_kind = "climb"


class Revision(Base):
    """A switched entry's prior version: entry_version's columns, in the new store."""
    __tablename__ = revisions.name
    __table__ = revisions


class FoodSaved(Base):
    __tablename__ = saved.name
    __table__ = saved
    public_kind = "saved_food"


class FoodLog(Base):
    __tablename__ = eaten.name
    __table__ = eaten
    public_kind = "food_entry"
    saved_food = relationship(FoodSaved, foreign_keys=[eaten.c.saved_food_id])


class PlanGoal(Base):
    __tablename__ = goals.name
    __table__ = goals
    public_kind = "goal"
    exercise = relationship(Exercise)


class PlanRoutine(Base):
    __tablename__ = routines.name
    __table__ = routines
    public_kind = "routine"


class PlanProgram(Base):
    __tablename__ = programs.name
    __table__ = programs
    public_kind = "program"


class PlanChange(Base):
    """A dated change of a goal or the program: the day, the field, the old and the new value. No reason, no note."""
    __tablename__ = changes.name
    __table__ = changes


# domain: the setting that selects it, the revision that adds its tables, and per public kind the switched model,
# the model it takes over from, and the old tables that take no more writes once it has switched.
ACTIVITY = {"lift_session": (ActivitySession, LiftSession, ("lift_session", "lift_set")),
            "cardio_entry": (ActivityCardio, CardioEntry, ("cardio_entry",)),
            "climb": (ActivityClimb, ContextClimb, ("context_climb",))}
FOOD = {"saved_food": (FoodSaved, SavedFood, ("saved_food",)),
        "food_entry": (FoodLog, FoodEntry, ("food_entry",))}
PLAN = {"goal": (PlanGoal, Goal, ("goal",)), "routine": (PlanRoutine, Routine, ("routine",)),
        "program": (PlanProgram, Program, ("program",))}
# A note takes over from the pilot's record, and the pilot's four tables take no more writes; nothing is copied.
MEMORY = {"note": (MemoryNote, ContextRecord, ("athlete_context_record", "athlete_context_version",
                                               "athlete_context_receipt", "athlete_context_permission"))}
DOMAINS = {"activity": ("activity_writer", "0025", ACTIVITY), "food": ("food_writer", "0026", FOOD),
           "plan": ("plan_writer", "0027", PLAN), "memory": ("memory_writer", "0028", MEMORY)}
ALLOCATED = {model: kind for _, _, kinds in DOMAINS.values() for kind, (model, _, _) in kinds.items()}
# The entries the entry functions change, whose versions go in fitness_revision. Not a note: memory.py keeps its own.
SWITCHED = (*(model for model in ALLOCATED if model is not MemoryNote), ActivitySet)
TIMED = (ActivitySession, ActivityCardio, ActivityClimb, FoodLog)  # the entries that carry a zone
# Either generation of each kind, for a type check that must hold on both.
SESSIONS, CARDIO = (LiftSession, ActivitySession), (CardioEntry, ActivityCardio)
SAVED, FOOD_ENTRIES = (SavedFood, FoodSaved), (FoodEntry, FoodLog)
GOALS, ROUTINES, PROGRAMS = (Goal, PlanGoal), (Routine, PlanRoutine), (Program, PlanProgram)
PLANS = (PlanGoal, PlanRoutine, PlanProgram)


def active(domain):
    return bool(weight_store.active() and getattr(get_settings(), DOMAINS[domain][0]))


def kind_of(row_or_model):
    """The kind an entry is known by: public_kind on a switched model, the table's name on an old one."""
    model = row_or_model if isinstance(row_or_model, type) else type(row_or_model)
    return getattr(model, "public_kind", None) or model.__tablename__


def lifts():
    """(session model, set model) for this process."""
    return (ActivitySession, ActivitySet) if active("activity") else (LiftSession, LiftSet)


def cardio_model():
    return ActivityCardio if active("activity") else CardioEntry


def climb_model():
    return ActivityClimb if active("activity") else ContextClimb


def foods():
    """(saved food model, food entry model) for this process."""
    return (FoodSaved, FoodLog) if active("food") else (SavedFood, FoodEntry)


def plans():
    """(goal model, routine model, program model) for this process."""
    return PLANS if active("plan") else (Goal, Routine, Program)


def pick(old):
    """The model this process reads and writes in place of an old one: itself unless its domain has switched."""
    for domain, (_, _, kinds) in DOMAINS.items():
        for model, was, _ in kinds.values():
            if was is old:
                return model if active(domain) else old
    if old is LiftSet:
        return lifts()[1]
    return old


def versions(row):
    """The model that keeps this entry's prior versions."""
    return Revision if isinstance(row, SWITCHED) else EntryVersion


def stale(row, revision):
    """stale_revision when a caller's revision is not the switched entry's own. A call with none is not checked."""
    if revision is None or not isinstance(row, SWITCHED):
        return None
    if type(revision) is not int or revision != row.revision:
        from app import rules
        return rules.error("stale_revision", "This entry changed.", "Read it again before making a change.")


def turn(row):
    """A switched entry moves to its next revision: once for each change kept, deleted or restored."""
    if isinstance(row, SWITCHED) and getattr(row, "revision", None) is not None:
        row.revision += 1


def plan_facts(row) -> dict:
    """What plan_change records of a switched goal or program, as the row stands: a goal's target_value,
    target_date and status, the program's name, start_on and weeks (the total). {} for any other row."""
    if isinstance(row, PlanGoal):
        return {"target_value": row.target_value, "target_date": row.target_date, "status": row.status}
    if isinstance(row, PlanProgram):
        return {"name": row.name, "start_on": row.start_on,
                "weeks": sum(block["weeks"] for block in json.loads(row.blocks))}
    return {}


def _as_text(value) -> str | None:
    """A plan_change value as text: a date as YYYY-MM-DD, a whole float without its .0, null as null."""
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def note_changes(s, row, on, before: dict) -> None:
    """One plan_change row for each field of plan_facts that moved since `before` (plan_facts as the row stood),
    dated `on`, the person's own day, in the change's own transaction."""
    after = plan_facts(row)
    for field, old in before.items():
        if after[field] != old:
            s.add(PlanChange(user_id=row.user_id, kind=kind_of(row), entry_id=row.id, on_date=on, field=field,
                             old=_as_text(old), new=_as_text(after[field]), created_at=db.utcnow()))


@event.listens_for(OrmSession, "before_flush")
def _complete(session, flush_context, instances):
    """A new switched row takes its id from the writer, its times, revision 1 and, for an entry, the person's zone.
    A set takes its owner from its session. The ids of each kind are taken at once (weight_store.allocate_many),
    ascending in the order the rows were added, and the person's zone is read once a flush (stage 9, T-C)."""
    fresh = list(session.new)
    wanting: dict[str, list] = {}
    for row in fresh:
        kind = ALLOCATED.get(type(row))
        if kind is not None and row.id is None:
            wanting.setdefault(kind, []).append(row)
    for kind, rows in wanting.items():
        for row, new_id in zip(rows, weight_store.allocate_many(session, kind, len(rows))):
            row.id = new_id
    zones: dict = {}
    for row in fresh:
        if isinstance(row, ActivitySet):
            if row.user_id is None and row.session is not None:
                row.user_id = row.session.user_id
            continue
        kind = ALLOCATED.get(type(row))
        if kind is None:
            continue
        now = db.utcnow()
        if row.revision is None:
            row.revision = 1
        if row.created_at is None:
            row.created_at = now
        if row.updated_at is None:
            row.updated_at = row.created_at
        if isinstance(row, TIMED) and row.zone is None:
            if row.user_id not in zones:
                zones[row.user_id] = session.scalar(select(User.time_zone).where(User.id == row.user_id))
            row.zone = zones[row.user_id]
        if getattr(row, "notes", "") is None:
            row.notes = ""
    for row in session.dirty:  # a changed plan row's updated_at moves, as the old tables' own columns did
        if (isinstance(row, PLANS) and session.is_modified(row)
                and not inspect(row).attrs.updated_at.history.has_changes()):
            row.updated_at = db.utcnow()


def activate(engine, domain, *, writer, historical_max):
    """For isolated rehearsals only. Weight switches first; the same writer takes this domain. historical_max is
    {public kind: the highest id its old table ever gave out, deleted rows included}, attested by the caller. In the
    switch's own transaction, every answer kept for a write key is scrubbed (weight_store.scrub_kept)."""
    setting, revision, kinds = DOMAINS[domain]
    state = weight_store.writer
    floors = historical_max if isinstance(historical_max, dict) else {}
    if (not writer or writer == "legacy" or len(writer) > 64 or set(floors) != set(kinds) or
            any(type(n) is not int or not 0 <= n < weight_store.LIMIT for n in floors.values())):
        raise weight_store.WrongWriter("A distinct writer and a proven, unexhausted ID range for each kind are required.")
    old_tables = [name for _, _, names in kinds.values() for name in names]
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN EXCLUSIVE")
        else:
            c.exec_driver_sql(f"LOCK TABLE {', '.join(old_tables)}, fitness_writer IN ACCESS EXCLUSIVE MODE")
        if c.scalar(text("SELECT version_num FROM alembic_version")) < revision:
            raise weight_store.WrongWriter(f"Upgrade to {revision} before activation.")
        first = c.execute(select(state).where(state.c.kind == "bodyweight")).one_or_none()
        if first is None or (first.generation, first.writer) != (1, writer):
            raise weight_store.WrongWriter("Weight storage switches first, to the same writer.")
        if c.scalar(select(func.count()).select_from(state).where(state.c.kind.in_(tuple(kinds)))):
            raise weight_store.WrongWriter("This storage has already switched.")
        for kind, (_, old, _) in kinds.items():
            # An old table whose ids are not whole numbers (the pilot's notes) gave out none of the writer's.
            numbered = old.__table__.c.id.type.python_type is int
            allocated = (c.scalar(select(func.max(old.id))) or 0) if numbered else 0
            if numbered and c.dialect.name == "postgresql":
                seq = c.scalar(text("SELECT pg_get_serial_sequence(:name,'id')"), {"name": old.__tablename__})
                if seq:
                    allocated = max(allocated, c.scalar(
                        text("SELECT pg_sequence_last_value(CAST(:seq AS regclass))"), {"seq": seq}) or 0)
            if floors[kind] < allocated:
                raise weight_store.WrongWriter(f"The declared floor for {kind} misses allocated IDs.")
            c.execute(state.insert().values(kind=kind, generation=1, writer=writer, last_id=floors[kind]))
            weight_store.seed(c, kind, floors[kind])
        weight_store.scrub_kept(c)  # no answer kept before the switch, with an id of a retired table, is replayed
        for name in old_tables:
            if c.dialect.name == "sqlite":
                for operation in ("INSERT", "UPDATE"):
                    c.exec_driver_sql(f"CREATE TRIGGER retired_{name}_{operation} BEFORE {operation} ON {name} "
                                      f"BEGIN SELECT RAISE(ABORT, 'retired {name} writer'); END")
            else:
                c.exec_driver_sql(f"""CREATE FUNCTION retired_{name}() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN RAISE EXCEPTION 'retired {name} writer'; END $$""")
                c.exec_driver_sql(f"CREATE TRIGGER retired_{name} BEFORE INSERT OR UPDATE ON {name} "
                                  f"FOR EACH ROW EXECUTE FUNCTION retired_{name}()")

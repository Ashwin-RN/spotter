"""The stores for activities (Stage 4), food (Stage 5), plans (Stage 6) and private notes (Stage 7, its models in
memory_store): one model a table.

Every entry has a revision, and one of the TIMED the zone its day was taken in and the time when it is known.

public_kind is the kind the person and the assistant know the entry by ("lift_session"), whatever its table is
called. ids come from the kind's counter (weight_store.allocate_many). A new row is given its id, its times, its revision
and its zone when it is first flushed."""
import json
from datetime import date

from sqlalchemy import event, select
from sqlalchemy.orm import Session as OrmSession, relationship

from app import db, measure_store, shape_store, thing_store, weight_store
from app.memory_store import MemoryNote
from app.models import Base, Exercise, User, UtcDateTime
from migrations import details_v1
from migrations.activity_v1 import tables as activity_tables
from migrations.food_v1 import tables as food_tables
from migrations.guess_v1 import extend as marked
from migrations.notebook_v1 import loosen
from migrations.notes_v1 import extend
from migrations.plan_v1 import tables as plan_tables
from migrations.things_v1 import with_targets

sessions, parts, cardio, climbs, revisions = activity_tables(Base.metadata, UtcDateTime())
saved, eaten = food_tables(Base.metadata, UtcDateTime())
marked(saved)  # which of its numbers are an estimate (0041)
extend(climbs, eaten)  # their notes (0035); sessions and cardio have had one from the start
goals, routines, programs, changes = plan_tables(Base.metadata, UtcDateTime())
details_v1.extend(sessions, parts, cardio, climbs, goals)  # what a person said of one beside its numbers (0037)
details_v1.named_foods(eaten)
loosen(climbs)  # a climb may have no tries (0040)
with_targets(goals)  # an amount may be of a thing (0044)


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
    """An entry's prior version: the row as it stood, as JSON, a lift session's sets with it."""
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


PLANS = (PlanGoal, PlanRoutine, PlanProgram)
AMOUNT = "amount"  # the kind of a plan_goal row that holds an amount to keep to each day or week (services/targets.py)


def goals_of(user_id: int, *, open_only: bool = False) -> tuple:
    """What selects a person's goals. The one place that leaves their amounts out, which are kept beside them and are no goal: they
    have no start, no day to be there by and no plan line."""
    return (PlanGoal.user_id == user_id, PlanGoal.kind != AMOUNT, *((PlanGoal.status == "open",) if open_only else ()))


# The entries whose id comes from their kind's counter, and the kind. A weigh-in and a measurement take theirs where they
# are written.
ALLOCATED = {model: model.public_kind for model in (
    ActivitySession, ActivityCardio, ActivityClimb, FoodSaved, FoodLog, *PLANS)} | {MemoryNote: "note"}
FACTS = (*shape_store.MODELS.values(), thing_store.Tally)  # what a person says of a day, and what they took on one
# The entries the entry functions change, whose versions go in fitness_revision. Not a note: memory.py keeps its own.
SWITCHED = (*(model for model in ALLOCATED if model is not MemoryNote), ActivitySet, *FACTS)
TIMED = (ActivitySession, ActivityCardio, ActivityClimb, FoodLog, *FACTS)  # the entries that carry a zone


def kind_of(row_or_model):
    """The kind an entry is known by, whatever its table is called."""
    return row_or_model.public_kind


def _stale_word(row) -> str | None:
    """What a stale caller is told has changed; None for a note, which has words of its own. Every other row
    that is changed by its revision is held to it, whichever kind comes next. Read at the call: the stores import each other, so
    another store's model is not there yet while this module loads."""
    if isinstance(row, weight_store.Weight):
        return "reading"
    if isinstance(row, measure_store.Event):
        return "measurement"
    return None if isinstance(row, MemoryNote) else "entry"


def stale(row, revision):
    """stale_revision when a caller's revision is not the row's own, for every store but the notes' (memory.py has its own
    words). A call with none is not checked."""
    word = _stale_word(row)
    if revision is None or word is None:
        return None
    if type(revision) is not int or revision != row.revision:
        from app import rules
        return rules.error("stale_revision", f"This {word} changed.", "Read it again before making a change.")


def plan_facts(row) -> dict:
    """What plan_change records of a goal or the program, as the row stands: a goal's target_value, target_date, status and
    limits (low and high, None for a goal to reach), for how many days an amount is, the program's name, start_on and weeks (the total). {} for any other
    row."""
    if isinstance(row, PlanGoal):
        held = json.loads(row.details) if row.details else {}
        return {"target_value": row.target_value, "target_date": row.target_date, "status": row.status,
                "low": held.get("low"), "high": held.get("high"), **({"direction": row.direction, "days": held.get("days", 1)} if row.kind == AMOUNT else {})}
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
    """A new row takes its id from its kind's counter, its times, revision 1 and, for an entry, the person's zone.
    A set takes its owner from its session. What a person says of a day takes the same but for its id, which is the
    database's own. The ids of each kind are taken at once (weight_store.allocate_many),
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
        if type(row) not in ALLOCATED and not isinstance(row, FACTS):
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

"""The rows of a person's record, in the stores the site uses, by the short names the tests have for them.

A test that puts a row in by hand gives what it is about, and the store gives the rest: fitness_store does so for a
workout, cardio, food and plans, whoever makes the row. A weigh-in and a measurement are made whole by the function
that writes them, so weigh_in and measured here make one whole for a test: its number, its first revision, the
person's zone and the value as it was said."""
from contextlib import contextmanager

from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app import db, weight_store
from app.fitness_store import (  # noqa: F401 - the names the tests take from here
    ActivityCardio as CardioEntry, ActivityClimb as Climb, ActivitySession as LiftSession, ActivitySet as LiftSet,
    FoodLog as FoodEntry, FoodSaved as SavedFood, PlanGoal as Goal, PlanProgram as Program, PlanRoutine as Routine,
    Revision as EntryVersion,
)
from app.measure_store import Event as Measurement
from app.models import User
from app.weight_store import Weight as Bodyweight

_by_hand: dict[int, object] = {}  # id(row): the row, from when a test makes it until it is written


def _whole(row, **left_out):
    now = db.utcnow()
    for name, value in {"revision": 1, "created_at": now, "updated_at": now, **left_out}.items():
        if getattr(row, name) is None:
            setattr(row, name, value)
    _by_hand[id(row)] = row
    return row


def weigh_in(**fields) -> Bodyweight:
    row = Bodyweight(**fields)
    return _whole(row, original_value=str(row.kg), original_unit="kg")


def measured(**fields) -> Measurement:
    row = Measurement(**fields)
    return _whole(row, mode="total", original_value=str(row.value), original_unit=row.unit)


@contextmanager
def before_the_move():
    """A session that writes as the site did before the move: the locks of the old tables (triggers) are off for it alone,
    in its own transaction, and back at its end."""
    with db.session_scope() as s:
        locks = s.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND sql LIKE '%retired%'")).all()
        assert locks, "the old tables have no locks here"
        for name, _ in locks:
            s.execute(text(f'DROP TRIGGER "{name}"'))
        yield s
        s.flush()
        for _, made in locks:
            s.connection().exec_driver_sql(made)


@event.listens_for(Session, "before_flush")
def _numbered(session, flush_context, instances):
    """A row made here takes its number from its kind's counter, and the zone of its person."""
    for row in [row for row in session.new if _by_hand.pop(id(row), None) is row]:
        if row.id is None:
            row.id = weight_store.allocate(session, "bodyweight" if isinstance(row, Bodyweight) else "measurement")
        if row.zone is None:
            row.zone = session.scalar(select(User.time_zone).where(User.id == row.user_id)) or "UTC"


ENTRIES = {"lift_session": LiftSession, "cardio_entry": CardioEntry, "climb": Climb, "food_entry": FoodEntry,
           "saved_food": SavedFood, "goal": Goal, "routine": Routine, "program": Program, "bodyweight": Bodyweight,
           "measurement": Measurement}


def revision_of(kind: str, entry_id: int) -> int:
    """The entry's revision as it stands: what a change of it is sent with."""
    with db.session_scope() as session:
        return session.scalar(select(ENTRIES[kind].revision).where(ENTRIES[kind].id == entry_id))


def brought_in(user_id: int, sent: dict, by: str = "claude") -> dict:
    """An import as an assistant makes one: shown first, then written with the token its preview gave. A preview that is
    refused, or that gives no token, is the answer."""
    from app import services
    shown = services.import_entries(user_id, {**sent, "dry_run": True}, by)
    if "token" not in shown:
        return shown
    return services.import_entries(user_id, {**sent, "dry_run": False, "token": shown["token"]}, by)

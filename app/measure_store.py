"""Selection and fencing of the measurement store, and the one fold every reader takes a day's value from.

Body measurements, sleep and resting heart rate keep one live value a day. Water and steps (ADDING) are ordered
events: a stated total replaces the running value at that point, an increment adds to it. The switch is explicit and
irreversible, and follows the weight store's: one writer for the process."""
from decimal import Decimal

from sqlalchemy import func, select, text

from app import metrics, weight_store
from app.config import get_settings
from app.models import Base, Measurement, UtcDateTime
from migrations.measure_v1 import ADDING, tables
from migrations.notes_v1 import extend

events, history = tables(Base.metadata, UtcDateTime())
extend(events)  # their notes (0035)
DOMAIN = "measurement"
REVISION = "0024"
MODES = ("total", "increment")


class Event(Base):
    __tablename__ = events.name
    __table__ = events


class PriorEvent(Base):
    __tablename__ = history.name
    __table__ = history


def active():
    return bool(weight_store.active() and get_settings().measure_writer)


def model():
    return Event if active() else Measurement


def allocate(s):
    return weight_store.allocate(s, DOMAIN)


def activate(engine, *, writer, historical_max):
    """For isolated rehearsals only. Weight switches first; the same writer takes measurements. The caller attests
    the historical allocation high water mark of the old measurement table, deleted rows included."""
    state = weight_store.writer
    if (not writer or writer == "legacy" or len(writer) > 64 or
            type(historical_max) is not int or not 0 <= historical_max < weight_store.LIMIT):
        raise weight_store.WrongWriter("A distinct writer and proven, unexhausted ID range are required.")
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN EXCLUSIVE")
        else:
            c.exec_driver_sql("LOCK TABLE measurement, fitness_writer IN ACCESS EXCLUSIVE MODE")
        if c.scalar(text("SELECT version_num FROM alembic_version")) < REVISION:
            raise weight_store.WrongWriter(f"Upgrade to {REVISION} before activation.")
        first = c.execute(select(state).where(state.c.kind == "bodyweight")).one_or_none()
        if first is None or (first.generation, first.writer) != (1, writer):
            raise weight_store.WrongWriter("Weight storage switches first, to the same writer.")
        allocated = c.scalar(select(func.max(Measurement.id))) or 0
        if c.dialect.name == "postgresql":
            seq = c.scalar(text("SELECT pg_get_serial_sequence('measurement','id')"))
            if seq:
                allocated = max(allocated, c.scalar(text("SELECT pg_sequence_last_value(CAST(:seq AS regclass))"),
                                                     {"seq": seq}) or 0)
        if historical_max < allocated:
            raise weight_store.WrongWriter("The declared floor misses allocated IDs.")
        if c.scalar(select(state.c.generation).where(state.c.kind == DOMAIN)) is not None:
            raise weight_store.WrongWriter("Measurement storage has already switched.")
        c.execute(state.insert().values(kind=DOMAIN, generation=1, writer=writer, last_id=historical_max))
        weight_store.seed(c, DOMAIN, historical_max)
        weight_store.scrub_kept(c)  # no answer kept before the switch, with an id of the old table, is replayed
        if c.dialect.name == "sqlite":
            for operation in ("INSERT", "UPDATE"):
                c.exec_driver_sql(f"CREATE TRIGGER retired_measurement_{operation} BEFORE {operation} ON measurement "
                                  "BEGIN SELECT RAISE(ABORT, 'retired measurement writer'); END")
        else:
            c.exec_driver_sql("""CREATE FUNCTION retired_measurement() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'retired measurement writer'; END $$""")
            c.exec_driver_sql("CREATE TRIGGER retired_measurement BEFORE INSERT OR UPDATE ON measurement "
                              "FOR EACH ROW EXECUTE FUNCTION retired_measurement()")


# ---------------------------------------------------------------- the day's value

def order(event):
    """A day's order: the events with a known time by that time, then those without one, each in capture order."""
    return (0, event.occurred_at, event.id) if event.occurred_at is not None else (1, None, event.id)


def fold(day_events):
    """The value the ordered live events of one kind and local day come to, or None with none. Sums are decimal."""
    value = None
    for event in sorted(day_events, key=order):
        amount = Decimal(str(event.value))
        value = amount if event.mode == "total" or value is None else value + amount
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else float(value)


class Day:
    """One kind's value on one local day, with the live events behind it in their order. It reads as a row of the
    old table does (id, date, kind, value, unit, logged_by, created_at, updated_at): the id, the source and the
    revision are those of the event that last set or added to the value."""
    deleted_at = None

    def __init__(self, day_events, on=None):
        """on: the day they count for, when it is not the date of each."""
        self.events = sorted(day_events, key=order)
        last = self.events[-1]
        self.id, self.user_id, self.date, self.kind, self.unit = last.id, last.user_id, on or last.date, last.kind, last.unit
        self.logged_by, self.revision, self.created_at = last.logged_by, last.revision, last.created_at
        self.updated_at = max(e.updated_at for e in self.events)
        self.value = fold(self.events)

    @property
    def notes(self) -> str:
        """The live events' notes in the day's order, a line each; "" with none."""
        return "\n".join(event.notes for event in self.events if event.notes)

    def as_dict(self, *, with_events=None):
        out = dict(id=self.id, date=self.date.isoformat(), kind=self.kind, value=self.value, unit=self.unit,
                   logged_by=self.logged_by, revision=self.revision, created_at=self.created_at.isoformat(),
                   updated_at=self.updated_at.isoformat(), deleted_at=None)
        if with_events if with_events is not None else self.kind in ADDING:
            out["events"] = [event_dict(e) for e in self.events]
        if self.kind not in ADDING and self.notes:  # water and steps: each event under events carries its own
            out["notes"] = self.notes
        return out


def event_dict(event):
    from app.services.common import row_dict
    return row_dict(event)


def live(s, user_id, *, kinds=None, start=None, end=None):
    """The person's live events, oldest id first."""
    query = select(Event).where(Event.user_id == user_id, Event.deleted_at.is_(None))
    if kinds is not None:
        query = query.where(Event.kind.in_(tuple(kinds)))
    if start is not None:
        query = query.where(Event.date >= start)
    if end is not None:
        query = query.where(Event.date <= end)
    return list(s.scalars(query.order_by(Event.id)))


def days(s, user_id, *, kinds=None, start=None, end=None, today=None):
    """One Day per kind and local day that has a live event, oldest day first, then by the deciding event's id. today: an
    event dated after it is one of today's (metrics.on_or_before), so the two make one value by the one fold."""
    groups = {}
    for event in live(s, user_id, kinds=kinds, start=start, end=end):
        on = event.date if today is None else metrics.on_or_before(event.date, today)
        groups.setdefault((on, event.kind), []).append(event)
    return sorted((Day(group, on) for (on, _), group in groups.items()), key=lambda d: (d.date, d.id))

"""The four tables of migration 0036 as the code reads them: DayFact, what a person says of a day (app/shapes.py lists
its kinds), TargetChange, the targets they had (services/targets.py), QuestionAsked, what Spotter offered to ask, and
QuestionChoice, whether it may suggest a question (both services/asks.py).

DayFact is one table with a model for each shape: MODELS["day"] reads and writes the rows of shape day alone, so an id
of one shape is never found as another's. public_kind is the kind the person and the assistant know it by, the shape's
own name, and its prior versions are kept in fitness_revision under it.

Their ids are the database's own: they have no row in fitness_writer."""
import sqlalchemy as sa
from sqlalchemy.orm import synonym

from app import shapes
from app.models import Base, UtcDateTime
from migrations.shapes_v1 import tables
from migrations.sides_v1 import extend as sided
from migrations.things_v1 import with_tallies

facts, changes, questions, choices = tables(Base.metadata, UtcDateTime())
sided(changes)  # which way the person said a target goes (0043)
with_tallies(facts)  # one time a thing was taken (0044)


class DayFact(Base):
    __tablename__ = facts.name
    __table__ = facts
    __mapper_args__ = {"polymorphic_on": facts.c.shape}
    date = synonym("on_date")  # the day of any entry, as the code that serves every kind asks for it


def of_shape(shape: str) -> type[DayFact]:
    return type(f"FactOf{shape.capitalize()}", (DayFact,), {
        "__mapper_args__": {"polymorphic_identity": shape}, "public_kind": shape,
        "__doc__": f"A row of day_fact of shape {shape}."})


MODELS = {shape: of_shape(shape) for shape in shapes.SHAPES}


class TargetChange(Base):
    __tablename__ = changes.name
    __table__ = changes


class QuestionAsked(Base):
    __tablename__ = questions.name
    __table__ = questions


class QuestionChoice(Base):
    __tablename__ = choices.name
    __table__ = choices


def live(s, user_id: int, shape: str = shapes.DAY, first=None, last=None) -> list[DayFact]:
    """A person's live rows of a shape between two days, both included, in the order of their days."""
    model = MODELS[shape]
    query = sa.select(model).where(model.user_id == user_id, model.deleted_at.is_(None))
    if first is not None:
        query = query.where(model.on_date >= first)
    if last is not None:
        query = query.where(model.on_date <= last)
    return list(s.scalars(query.order_by(model.on_date, model.id)))


def over(s, user_id: int, first, last) -> list[DayFact]:
    """A person's live events with a day from first to last, both included, by first day: one that began before is there, and
    one with no last day said goes on. first or last None: open."""
    Event = MODELS[shapes.EVENT]
    query = sa.select(Event).where(Event.user_id == user_id, Event.deleted_at.is_(None))
    if first is not None:
        query = query.where(sa.or_(Event.until.is_(None), Event.until >= first))
    if last is not None:
        query = query.where(Event.on_date <= last)
    return list(s.scalars(query.order_by(Event.on_date, Event.id)))

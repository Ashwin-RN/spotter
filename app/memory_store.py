"""The store for private notes (Stage 7, "memory"): the person's notes, their prior versions, the two choices, and the
order they put their goals and notes in. app/services/memory.py is the one reader and writer of the first three. A note's id
comes from fitness_writer, kind note, when it is first flushed (fitness_store)."""
from sqlalchemy import MetaData

from app.models import Base, UtcDateTime
from migrations import memory_v1, notebook_v1

notes, orders = notebook_v1.tables(Base.metadata, UtcDateTime())  # a note as 0040 left it
# 0028's other two stand as they were made, and point at the note above: its own note never joins the app's tables.
revisions, choices = (table.to_metadata(Base.metadata) for table in memory_v1.tables(MetaData(), UtcDateTime())[1:])


class MemoryNote(Base):
    __tablename__ = notes.name
    __table__ = notes
    public_kind = "context"


class MemoryRevision(Base):
    """A note as it stood before a change, kept 10 versions and 90 days. Never in fitness_revision."""
    __tablename__ = revisions.name
    __table__ = revisions


class MemoryChoice(Base):
    """The person's two choices, keep and share, and their revision. No row: the boxes they ticked say it."""
    __tablename__ = choices.name
    __table__ = choices


class PersonOrder(Base):
    """The place a person gives one of their goals or notes (services/wants.py)."""
    __tablename__ = orders.name
    __table__ = orders

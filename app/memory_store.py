"""The switched store for private notes (Stage 7, "memory"): the person's notes, their prior versions and the two
choices. Only with the memory store switched (fitness_store.active("memory")); app/services/memory.py is the one
reader and writer. A note's id comes from fitness_writer, kind note, when it is first flushed (fitness_store)."""
from app.models import Base, UtcDateTime
from migrations.memory_v1 import tables
from migrations.notes_v1 import loosen

notes, revisions, choices = tables(Base.metadata, UtcDateTime())
loosen(notes)  # a note may have no kind and no subject (0035)


class MemoryNote(Base):
    __tablename__ = notes.name
    __table__ = notes
    public_kind = "context"


class MemoryRevision(Base):
    """A note as it stood before a change, kept 10 versions and 90 days. Never in fitness_revision."""
    __tablename__ = revisions.name
    __table__ = revisions


class MemoryChoice(Base):
    """The person's two choices, keep and share, and their revision. No row: both off."""
    __tablename__ = choices.name
    __table__ = choices

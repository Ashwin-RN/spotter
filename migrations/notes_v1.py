"""Frozen Stage 10 columns, used by 0035 and the mappings of the four stores: a note on a weigh-in, a measurement, a
food entry and a climb, as lift sessions and cardio have had one from the start, and a private note that may have no
kind and no subject.

notes_column gives one definition to the migration and the mapping, its server default included: an old row reads "",
and so does a row whose insert names no notes. loosen changes no rule: kind IN (...) and subject IN (...) are unknown on
a null, and a CHECK passes on unknown. Never edit this file once 0035 has run on the host."""
import sqlalchemy as sa

TABLES = ("weight_reading", "measurement_event", "food_log", "activity_climb")  # the four that gain notes


def notes_column() -> sa.Column:
    # The default written as SQL, not as "": Alembic's comparison on SQLite reads "" and DEFAULT '' as different.
    return sa.Column("notes", sa.Text, nullable=False, server_default=sa.text("''"))


def extend(*tables) -> None:
    """Each mapped table of the four with its notes column, last, as ALTER TABLE adds it."""
    for table in tables:
        table.append_column(notes_column())


def loosen(note) -> None:
    """The mapped memory_note, whose kind and subject may be null."""
    note.c.kind.nullable = note.c.subject.nullable = True

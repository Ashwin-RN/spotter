"""Frozen Stage 7 tables, used by 0028 and the first memory mapping: private notes, their prior versions and the two
choices. A note is text the person asked Spotter to keep, never a number. Its prior versions go in memory_revision,
apart from fitness_revision, which the default export reads. memory_choice holds the two choices, keep and share, and
their revision; with no row, both are off. No column of an older table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner

KINDS = ("fact", "constraint", "preference", "intention")
SUBJECTS = ("aims", "body", "food", "training", "life", "gaps")  # decision 21's six
STATES = ("active", "resolved", "superseded", "done", "cancelled")
SOURCES = ("chat", "web")


def _one_of(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def tables(metadata, instant):
    note = sa.Table("memory_note", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("subject", sa.String(8), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("exercise", sa.String(64)),  # a movement's key on the exercise list
        sa.Column("family", sa.String(64)),  # its family's key
        sa.Column("body_region", sa.String(16)),
        sa.Column("effective_on", sa.Date, nullable=False),  # the person's own day it became true
        sa.Column("for_date", sa.Date),  # an intention's day
        sa.Column("until", sa.Date),  # an explicit last day
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("ended_on", sa.Date),
        sa.Column("superseded_by", sa.Integer),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint("length(text) BETWEEN 1 AND 1024", name="text"),
        sa.CheckConstraint(_one_of("kind", KINDS), name="kind"),
        sa.CheckConstraint(_one_of("subject", SUBJECTS), name="subject"),
        sa.CheckConstraint(_one_of("state", STATES), name="state"),
        sa.CheckConstraint(_one_of("source", SOURCES), name="source"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_memory_note_subject", "user_id", "state", "subject"),
        sa.Index("ix_memory_note_exercise", "user_id", "exercise"),
        sa.Index("ix_memory_note_family", "user_id", "family"))
    revision = sa.Table("memory_revision", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("note_id", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("at", instant, nullable=False),
        sa.Column("actor", sa.String(8), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(["user_id", "note_id"], ["memory_note.user_id", "memory_note.id"],
                                ondelete="CASCADE"),
        sa.Index("ix_memory_revision_note", "user_id", "note_id", "revision"),
        sa.Index("ix_memory_revision_at", "at"))
    choice = sa.Table("memory_choice", metadata,
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("keep", sa.Boolean, nullable=False),
        sa.Column("share", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.CheckConstraint("revision > 0", name="identity"),
        sa.CheckConstraint("keep OR NOT share", name="share"))
    return note, revision, choice

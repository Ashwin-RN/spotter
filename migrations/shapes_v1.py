"""Frozen Phase 1 tables of the figures rebuild, used by 0036 and app/shape_store.py: what a person says of a day, an
event or a number of their own (day_fact), the targets they had before (target_change), the questions Spotter offered
to ask (question_asked), and whether it may suggest one (question_choice). None takes over from an older table, so none
has a writer of its own: ids are the database's. Never edit this file once 0036 has run on the host."""
import sqlalchemy as sa

from migrations.activity_v1 import SOURCE, entry, owner
from migrations.notes_v1 import notes_column

SHAPES = ("day", "event", "number")
MOMENTS = ("before", "during", "after")
TARGETS = ("calorie_target_kcal", "protein_target_g", "carbs_target_g", "fat_target_g", "target_sessions_per_week",
           "target_cardio_minutes_per_week")
LIVE_DAY = "shape = 'day' AND deleted_at IS NULL"


def _in(column, words) -> str:
    return f"{column} IN ({', '.join(repr(word) for word in words)})"


def tables(metadata, instant):
    """(day_fact, target_change, question_asked, question_choice)."""
    fact = sa.Table("day_fact", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("shape", sa.String(8), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("on_date", sa.Date, nullable=False),
        sa.Column("until", sa.Date),
        sa.Column("word", sa.String(200)),
        sa.Column("value", sa.Float),
        sa.Column("unit", sa.String(16)),
        sa.Column("moment", sa.String(8)),
        sa.Column("place", sa.String(32)),
        sa.Column("method", sa.String(200)),
        notes_column(),
        *entry(instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(SOURCE, name="source"),
        sa.CheckConstraint(_in("shape", SHAPES), name="shape"),
        sa.CheckConstraint("until >= on_date", name="span"),
        sa.CheckConstraint("value >= -1000000 AND value <= 1000000", name="value"),
        sa.CheckConstraint(_in("moment", MOMENTS), name="moment"),
        sa.Index("ix_day_fact_day", "user_id", "on_date", "id"),
        sa.Index("ix_day_fact_created", "user_id", "created_at"),
        # One answer a person, day and kind for the shape day. A deleted row does not count.
        sa.Index("uq_day_fact_day_live", "user_id", "on_date", "name", unique=True, sqlite_where=sa.text(LIVE_DAY),
                 postgresql_where=sa.text(LIVE_DAY)))
    change = sa.Table("target_change", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("value", sa.Float),  # null: no target from that day
        sa.Column("from_date", sa.Date),  # null: the value before the first change, whose start is not known
        sa.Column("created_at", instant, nullable=False),
        sa.CheckConstraint(_in("name", TARGETS), name="name"),
        sa.CheckConstraint("value >= 0 AND value <= 1000000", name="value"),
        sa.Index("uq_target_change_day", "user_id", "name", "from_date", unique=True),
        sa.Index("uq_target_change_first", "user_id", "name", unique=True, sqlite_where=sa.text("from_date IS NULL"),
                 postgresql_where=sa.text("from_date IS NULL")))
    question = sa.Table("question_asked", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("about_date", sa.Date, nullable=False),
        sa.Column("asked_on", sa.Date, nullable=False),
        sa.Column("answered", sa.Boolean),  # null: not yet
        sa.Column("created_at", instant, nullable=False),
        sa.Index("ix_question_asked_person", "user_id", "name", "asked_on"))
    # With no row, Spotter may suggest a question, as every account starts.
    choice = sa.Table("question_choice", metadata,
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("suggest", sa.Boolean, nullable=False),
        sa.Column("said_at", instant, nullable=False))  # when they last said either
    return fact, change, question, choice

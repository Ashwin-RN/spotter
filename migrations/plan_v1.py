"""Frozen Stage 6 tables, used by 0027 and the first plan mapping: goals, routines and the program. Each carries the
columns of the table it takes over from, and adds a revision. Their prior versions go in fitness_revision. plan_change
is the dated record of a goal's or the program's meaningful changes, kept after the versions are gone: the day, the
field, the old and the new value."""
import sqlalchemy as sa
from migrations.activity_v1 import owner


def tables(metadata, instant):
    goal = sa.Table("plan_goal", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("exercise_id", sa.Integer, sa.ForeignKey("exercise.id")),
        sa.Column("distance_km", sa.Float),
        sa.Column("measurement_kind", sa.String(16)),
        sa.Column("unit", sa.String(8), nullable=False),
        sa.Column("start_value", sa.Float, nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("direction", sa.String(4), nullable=False),
        sa.Column("target_value", sa.Float),
        sa.Column("target_date", sa.Date),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("closed_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint("direction IN ('up', 'down')", name="direction"),
        sa.CheckConstraint("status IN ('open', 'hit', 'dropped')", name="status"),
        # The old goal table's own limits (migration 0012), whichever store is on: added 2026-12-24, before any
        # database outside a test had this table.
        sa.CheckConstraint("start_value >= 0 AND start_value <= 1000000", name="start_value"),
        sa.CheckConstraint("target_value >= 0 AND target_value <= 1000000", name="target_value"),
        sa.CheckConstraint("distance_km > 0 AND distance_km <= 10000", name="distance_km"),
        sa.CheckConstraint("kind NOT IN ('lift', 'cardio_best') OR exercise_id IS NOT NULL", name="exercise"),
        sa.CheckConstraint("kind <> 'cardio_best' OR distance_km IS NOT NULL", name="distance"),
        sa.CheckConstraint("kind <> 'measurement' OR measurement_kind IS NOT NULL", name="measurement"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_plan_goal_status", "user_id", "status"))
    routine = sa.Table("plan_routine", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("name_key", sa.String(255), nullable=False),
        sa.Column("lifts", sa.Text, nullable=False),
        sa.Column("saved_on", sa.Date, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.UniqueConstraint("user_id", "id"),
        sa.UniqueConstraint("user_id", "name_key"))
    program = sa.Table("plan_program", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("start_on", sa.Date, nullable=False),
        sa.Column("blocks", sa.Text, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.UniqueConstraint("user_id"))
    change = sa.Table("plan_change", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("entry_id", sa.Integer, nullable=False),
        sa.Column("on_date", sa.Date, nullable=False),
        sa.Column("field", sa.String(16), nullable=False),
        sa.Column("old", sa.Text),
        sa.Column("new", sa.Text),
        sa.Column("created_at", instant, nullable=False),
        sa.Index("ix_plan_change_entry", "user_id", "kind", "entry_id", "id"))
    return goal, routine, program, change

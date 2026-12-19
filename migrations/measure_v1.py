"""Frozen Stage 3 tables, used by 0024 and the first measurement mapping."""
import sqlalchemy as sa

# kind: canonical unit, lowest, highest. Frozen here: a later change to the rules needs its own migration.
RANGES = {"waist": ("cm", 30, 300), "hips": ("cm", 30, 300), "chest": ("cm", 30, 300), "arm": ("cm", 10, 100),
          "thigh": ("cm", 20, 150), "steps": ("steps", 0, 200000), "sleep_hours": ("h", 0, 24),
          "resting_hr": ("bpm", 20, 250), "water_ml": ("ml", 0, 20000)}
ADDING = ("water_ml", "steps")


def tables(metadata, instant):
    in_range = " OR ".join(f"(kind = '{kind}' AND unit = '{unit}' AND value BETWEEN {low} AND {high})"
                           for kind, (unit, low, high) in RANGES.items())
    adding = ", ".join(f"'{kind}'" for kind in ADDING)
    event = sa.Table("measurement_event", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(9), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("unit", sa.String(8), nullable=False),
        sa.Column("original_value", sa.String(48), nullable=False),
        sa.Column("original_unit", sa.String(8), nullable=False),
        sa.Column("occurred_at", instant),
        sa.Column("original_time", sa.String(64)),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("logged_by", sa.String(8), nullable=False),
        sa.Column("dedupe_key", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(in_range, name="measure"),
        sa.CheckConstraint(f"mode = 'total' OR (mode = 'increment' AND kind IN ({adding}) AND value > 0)",
                           name="mode"),
        sa.CheckConstraint("logged_by IN ('web','claude','import')", name="source"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_measure_day", "user_id", "kind", "date", "id"),
        sa.Index("ix_measure_import", "user_id", "logged_by", "created_at"),
        sa.Index("ix_measure_key", "user_id", "dedupe_key"))
    history = sa.Table("measurement_revision", metadata,
        sa.Column("user_id", sa.Integer, primary_key=True),
        sa.Column("entry_id", sa.Integer, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("at", instant, nullable=False),
        sa.Column("actor", sa.String(12), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(["user_id", "entry_id"], ["measurement_event.user_id", "measurement_event.id"],
                                ondelete="CASCADE"), sa.Index("ix_measure_history_expiry", "at"))
    return event, history

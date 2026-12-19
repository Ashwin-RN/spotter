"""Frozen Stage 4 tables, used by 0025 and the first activity mapping: sessions with their ordered sets, cardio,
climbs, and the history every later switched kind keeps its prior versions in. Each table carries the columns and
number rules of the table it takes over from, and adds a revision and, where the day is the person's own, the zone
and the time when it is known."""
import sqlalchemy as sa

SOURCE = "logged_by IN ('web', 'claude', 'import')"


def owner():
    return sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)


def entry(instant):
    """The columns every switched entry carries beside its own."""
    return (sa.Column("logged_by", sa.String(8), nullable=False),
            sa.Column("dedupe_key", sa.String(64), nullable=False),
            sa.Column("revision", sa.Integer, nullable=False),
            sa.Column("zone", sa.String(64)),
            sa.Column("occurred_at", instant),
            sa.Column("original_time", sa.String(64)),
            sa.Column("created_at", instant, nullable=False),
            sa.Column("updated_at", instant, nullable=False),
            sa.Column("deleted_at", instant))


def tables(metadata, instant):
    session = sa.Table("activity_session", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("notes", sa.Text, nullable=False),
        *entry(instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(SOURCE, name="source"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_activity_session_day", "user_id", "date", "id"),
        sa.Index("ix_activity_session_created", "user_id", "created_at"),
        sa.Index("ix_activity_session_key", "user_id", "dedupe_key", "created_at"))
    part = sa.Table("activity_set", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("session_id", sa.Integer, nullable=False),
        sa.Column("exercise_id", sa.Integer, sa.ForeignKey("exercise.id"), nullable=False),
        sa.Column("set_number", sa.Integer, nullable=False),
        sa.Column("weight_kg", sa.Float, nullable=False),
        sa.Column("reps", sa.Integer),
        sa.Column("time_s", sa.Integer),
        sa.Column("distance_m", sa.Float),
        sa.ForeignKeyConstraint(["user_id", "session_id"], ["activity_session.user_id", "activity_session.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("session_id", "exercise_id", "set_number"),
        sa.CheckConstraint("weight_kg >= -1000 AND weight_kg <= 1000", name="weight_kg"),
        sa.CheckConstraint("reps >= 1 AND reps <= 1000", name="reps"),
        sa.CheckConstraint("set_number >= 1 AND set_number <= 1000", name="set_number"),
        sa.CheckConstraint("time_s >= 1 AND time_s <= 100000", name="time_s"),
        sa.CheckConstraint("distance_m > 0 AND distance_m <= 100000", name="distance_m"),
        sa.CheckConstraint("reps IS NOT NULL OR time_s IS NOT NULL OR distance_m IS NOT NULL", name="measure"),
        sa.Index("ix_activity_set_session", "user_id", "session_id"),
        sa.Index("ix_activity_set_exercise", "exercise_id"))
    cardio = sa.Table("activity_cardio", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("exercise_id", sa.Integer, sa.ForeignKey("exercise.id"), nullable=False),
        sa.Column("minutes", sa.Float, nullable=False),
        sa.Column("distance_km", sa.Float),
        sa.Column("incline_pct", sa.Float),
        sa.Column("speed_kmh", sa.Float),
        sa.Column("avg_hr", sa.Integer),
        sa.Column("machine_kcal", sa.Integer),
        sa.Column("estimated_kcal", sa.Float),
        sa.Column("estimate_weight_kg", sa.Float),
        sa.Column("notes", sa.Text, nullable=False),
        *entry(instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(SOURCE, name="source"),
        sa.CheckConstraint("minutes > 0 AND minutes <= 10000", name="minutes"),
        sa.CheckConstraint("distance_km > 0 AND distance_km <= 10000", name="distance_km"),
        sa.CheckConstraint("speed_kmh > 0 AND speed_kmh <= 1000", name="speed_kmh"),
        sa.CheckConstraint("incline_pct >= 0 AND incline_pct <= 100", name="incline_pct"),
        sa.CheckConstraint("avg_hr >= 1 AND avg_hr <= 1000", name="avg_hr"),
        sa.CheckConstraint("machine_kcal >= 0 AND machine_kcal <= 100000", name="machine_kcal"),
        sa.CheckConstraint("estimated_kcal >= 0 AND estimated_kcal <= 1000000", name="estimated_kcal"),
        sa.CheckConstraint("estimate_weight_kg > 0 AND estimate_weight_kg <= 1000", name="estimate_weight_kg"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_activity_cardio_day", "user_id", "date", "id"),
        sa.Index("ix_activity_cardio_created", "user_id", "created_at"),
        sa.Index("ix_activity_cardio_exercise", "user_id", "exercise_id", "date"))
    climb = sa.Table("activity_climb", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("scale", sa.String(32), nullable=False),
        sa.Column("grade", sa.String(24), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("completed", sa.Boolean, nullable=False),
        *entry(instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(SOURCE, name="source"),
        sa.CheckConstraint("attempts BETWEEN 1 AND 1000", name="attempts"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_activity_climb_day", "user_id", "date", "id"),
        sa.Index("ix_activity_climb_created", "user_id", "created_at"))
    revision = sa.Table("fitness_revision", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("entry_id", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("by", sa.String(8), nullable=False, quote=True),
        sa.Column("why", sa.String(8), nullable=False),
        sa.Column("request_id", sa.String(16)),
        sa.Column("before", sa.Text, nullable=False),
        sa.CheckConstraint("\"by\" IN ('web', 'claude')", name="by"),
        sa.CheckConstraint("why IN ('edit', 'undo')", name="why"),
        sa.Index("ix_fitness_revision_entry", "user_id", "kind", "entry_id", "id"),
        sa.Index("ix_fitness_revision_expiry", "created_at"))
    return session, part, cardio, climb, revision

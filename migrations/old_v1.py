"""Frozen: the 16 tables of before the move as they stood at 0037, for 0038, which drops them and whose downgrade makes them
again: a weigh-in, a measurement, a lift session and its sets, a cardio entry, a climb, a saved food, a food entry, a goal, a
routine and the program, the pilot's 4 tables of notes, and what an entry held before an edit. Each carries the columns, keys,
rules and indexes that 0001 to 0022 gave it. In the order their foreign keys need: a table after the one it points at. No table
that is left points at one of them.

LOCKS: the tables the move locked, by the kind that moved: {kind: {table: what its trigger is named after}}. Never edit this
file once 0038 has run on the host."""
import sqlalchemy as sa

LOCKS = {"bodyweight": {"bodyweight": "weight"}, "measurement": {"measurement": "measurement"},
         "lift_session": {"lift_session": "lift_session", "lift_set": "lift_set"},
         "cardio_entry": {"cardio_entry": "cardio_entry"}, "climb": {"context_climb": "context_climb"},
         "saved_food": {"saved_food": "saved_food"}, "food_entry": {"food_entry": "food_entry"}, "goal": {"goal": "goal"},
         "routine": {"routine": "routine"}, "program": {"program": "program"},
         "note": {name: name for name in ("athlete_context_record", "athlete_context_version", "athlete_context_receipt",
                                          "athlete_context_permission")}}
MOST_GRAMS = 100_000  # and kcal
MOST = 1_000_000


def _owner(**more):
    return sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, **more)


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _times(instant):
    return (sa.Column("created_at", instant, nullable=False), sa.Column("updated_at", instant, nullable=False),
            sa.Column("deleted_at", instant))


def _entry(table, instant):
    """What each of the five kinds of entry ends with: its key, its source and times, the rule of the source and 2 indexes."""
    return (sa.Column("dedupe_key", sa.String(64), nullable=False), sa.Column("logged_by", sa.String(8), nullable=False),
            *_times(instant), sa.CheckConstraint("logged_by IN ('web', 'claude', 'import')", name="logged_by"),
            sa.Index(f"ix_{table}_user_id_date", "user_id", "date"),
            sa.Index(f"ix_{table}_user_id_created_at", "user_id", "created_at"))


def _live(name, *columns):
    """One live row of these: a deleted one does not count."""
    live = sa.text("deleted_at IS NULL")
    return sa.Index(name, *columns, unique=True, sqlite_where=live, postgresql_where=live)


def _from(column, low, high):
    return sa.CheckConstraint(f"{column} >= {low} AND {column} <= {high}", name=column)


def _above_0(column, high):
    return sa.CheckConstraint(f"{column} > 0 AND {column} <= {high}", name=column)


def tables(metadata, instant):
    """metadata holds user and exercise."""
    whole, number, text = sa.Integer, sa.Float, sa.Text
    return (
        sa.Table("bodyweight", metadata, _id(), _owner(),
                 sa.Column("date", sa.Date, nullable=False),
                 sa.Column("kg", number, nullable=False),
                 *_entry("bodyweight", instant), _above_0("kg", 1000),
                 _live("uq_bodyweight_user_id_date_live", "user_id", "date")),
        sa.Table("measurement", metadata, _id(), _owner(),
                 sa.Column("date", sa.Date, nullable=False),
                 sa.Column("kind", sa.String(16), nullable=False),
                 sa.Column("value", number, nullable=False),
                 sa.Column("unit", sa.String(8), nullable=False),
                 *_entry("measurement", instant), _from("value", 0, MOST),
                 sa.Index("ix_measurement_user_id_kind_date", "user_id", "kind", "date"),
                 _live("uq_measurement_user_id_kind_date_live", "user_id", "kind", "date")),
        sa.Table("lift_session", metadata, _id(), _owner(),
                 sa.Column("date", sa.Date, nullable=False),
                 sa.Column("notes", text, nullable=False),
                 *_entry("lift_session", instant),
                 sa.Index("ix_lift_session_user_id_dedupe_key_created_at", "user_id", "dedupe_key", "created_at")),
        sa.Table("lift_set", metadata, _id(),
                 sa.Column("session_id", whole, sa.ForeignKey("lift_session.id", ondelete="CASCADE"), nullable=False),
                 sa.Column("exercise_id", whole, sa.ForeignKey("exercise.id"), nullable=False),
                 sa.Column("set_number", whole, nullable=False),
                 sa.Column("weight_kg", number, nullable=False),
                 sa.Column("reps", whole),
                 sa.Column("time_s", whole),
                 sa.Column("distance_m", number),
                 sa.UniqueConstraint("session_id", "exercise_id", "set_number"),
                 _from("set_number", 1, 1000), _from("reps", 1, 1000), _from("weight_kg", -1000, 1000),
                 _from("time_s", 1, 100_000), _above_0("distance_m", 100_000),
                 sa.CheckConstraint("reps IS NOT NULL OR time_s IS NOT NULL OR distance_m IS NOT NULL", name="measure"),
                 sa.Index("ix_lift_set_session_id", "session_id"),
                 sa.Index("ix_lift_set_exercise_id", "exercise_id")),
        sa.Table("cardio_entry", metadata, _id(), _owner(),
                 sa.Column("date", sa.Date, nullable=False),
                 sa.Column("exercise_id", whole, sa.ForeignKey("exercise.id"), nullable=False),
                 sa.Column("minutes", number, nullable=False),
                 sa.Column("distance_km", number),
                 sa.Column("incline_pct", number),
                 sa.Column("speed_kmh", number),
                 sa.Column("avg_hr", whole),
                 sa.Column("machine_kcal", whole),
                 sa.Column("estimated_kcal", number),
                 sa.Column("estimate_weight_kg", number),
                 sa.Column("notes", text, nullable=False),
                 *_entry("cardio_entry", instant), _above_0("minutes", 10_000), _above_0("distance_km", 10_000),
                 _above_0("speed_kmh", 1000), _from("incline_pct", 0, 100), _from("avg_hr", 1, 1000),
                 _from("machine_kcal", 0, 100_000), _from("estimated_kcal", 0, MOST), _above_0("estimate_weight_kg", 1000),
                 sa.Index("ix_cardio_entry_user_id_exercise_id_date", "user_id", "exercise_id", "date")),
        sa.Table("context_climb", metadata, _id(), _owner(),
                 sa.Column("on_date", sa.Date, nullable=False),
                 sa.Column("scale", sa.String(32), nullable=False),
                 sa.Column("grade", sa.String(24), nullable=False),
                 sa.Column("attempts", whole, nullable=False),
                 sa.Column("completed", sa.Boolean, nullable=False),
                 sa.Column("request_key", sa.String(64), nullable=False),
                 sa.UniqueConstraint("user_id", "request_key"),
                 sa.CheckConstraint("attempts BETWEEN 1 AND 1000", name="attempts_range"),
                 sa.Index("ix_context_climb_user_date", "user_id", "on_date")),
        sa.Table("saved_food", metadata, _id(), _owner(),
                 sa.Column("name", sa.String(128), nullable=False),
                 sa.Column("name_key", sa.String(384), nullable=False),
                 sa.Column("serving_label", sa.String(64), nullable=False),
                 sa.Column("kcal_per_serving", number, nullable=False),
                 sa.Column("grams_per_serving", number),
                 *_times(instant),
                 sa.Column("protein_g_per_serving", number),
                 sa.Column("carbs_g_per_serving", number),
                 sa.Column("fat_g_per_serving", number),
                 sa.Column("items", text),
                 sa.UniqueConstraint("user_id", "name_key"), sa.UniqueConstraint("user_id", "id"),
                 _from("kcal_per_serving", 0, MOST_GRAMS), _above_0("grams_per_serving", MOST_GRAMS),
                 *(_from(f"{name}_g_per_serving", 0, MOST_GRAMS) for name in ("protein", "carbs", "fat"))),
        sa.Table("food_entry", metadata, _id(), _owner(),
                 sa.Column("date", sa.Date, nullable=False),
                 sa.Column("meal", sa.String(10), nullable=False),
                 sa.Column("description", sa.String(200), nullable=False),
                 sa.Column("kcal", number, nullable=False),
                 sa.Column("source", sa.String(16), nullable=False),
                 sa.Column("estimated", sa.Boolean, nullable=False),
                 sa.Column("saved_food_id", whole, sa.ForeignKey("saved_food.id", ondelete="SET NULL")),
                 sa.Column("servings", number),
                 sa.Column("usda_fdc_id", whole),
                 sa.Column("grams", number),
                 *_entry("food_entry", instant),
                 sa.Column("protein_g", number),
                 sa.Column("carbs_g", number),
                 sa.Column("fat_g", number),
                 sa.Column("macros_estimated", sa.Boolean),
                 sa.Column("portion", sa.String(64)),
                 sa.ForeignKeyConstraint(["user_id", "saved_food_id"], ["saved_food.user_id", "saved_food.id"],
                                         deferrable=True, initially="DEFERRED"),
                 _from("kcal", 0, MOST_GRAMS), _above_0("servings", 1000), _above_0("grams", MOST_GRAMS),
                 *(_from(f"{name}_g", 0, MOST_GRAMS) for name in ("protein", "carbs", "fat")),
                 sa.Index("ix_food_entry_user_id_saved_food_id", "user_id", "saved_food_id")),
        sa.Table("goal", metadata, _id(), _owner(),
                 sa.Column("kind", sa.String(16), nullable=False),
                 sa.Column("exercise_id", whole, sa.ForeignKey("exercise.id")),
                 sa.Column("distance_km", number),
                 sa.Column("unit", sa.String(8), nullable=False),
                 sa.Column("start_value", number, nullable=False),
                 sa.Column("start_date", sa.Date, nullable=False),
                 sa.Column("direction", sa.String(4), nullable=False),
                 sa.Column("target_value", number),
                 sa.Column("target_date", sa.Date),
                 sa.Column("status", sa.String(8), nullable=False),
                 sa.Column("text", text, nullable=False),
                 sa.Column("created_at", instant, nullable=False),
                 sa.Column("updated_at", instant, nullable=False),
                 sa.Column("closed_at", instant),
                 sa.Column("measurement_kind", sa.String(16)),
                 _from("start_value", 0, MOST), _from("target_value", 0, MOST), _above_0("distance_km", 10_000),
                 sa.CheckConstraint("kind NOT IN ('lift', 'cardio_best') OR exercise_id IS NOT NULL", name="exercise"),
                 sa.CheckConstraint("kind <> 'cardio_best' OR distance_km IS NOT NULL", name="distance"),
                 sa.CheckConstraint("kind <> 'measurement' OR measurement_kind IS NOT NULL", name="measurement"),
                 sa.CheckConstraint("direction IN ('up', 'down')", name="direction"),
                 sa.CheckConstraint("status IN ('open', 'hit', 'dropped')", name="status"),
                 sa.Index("ix_goal_user_id_status", "user_id", "status")),
        sa.Table("routine", metadata, _id(), _owner(),
                 sa.Column("name", sa.String(64), nullable=False),
                 sa.Column("name_key", sa.String(255), nullable=False),
                 sa.Column("lifts", text, nullable=False),
                 sa.Column("saved_on", sa.Date, nullable=False),
                 *_times(instant),
                 sa.UniqueConstraint("user_id", "name_key")),
        sa.Table("program", metadata, _id(), _owner(),
                 sa.Column("name", sa.String(64), nullable=False),
                 sa.Column("start_on", sa.Date, nullable=False),
                 sa.Column("blocks", text, nullable=False),
                 *_times(instant),
                 sa.UniqueConstraint("user_id")),
        sa.Table("athlete_context_record", metadata, _owner(primary_key=True),
                 sa.Column("id", sa.String(32), primary_key=True),
                 sa.Column("kind", sa.String(32)),
                 sa.Column("scope", sa.String(160)),
                 sa.Column("text", text),
                 sa.Column("source_domain", sa.String(80)),
                 sa.Column("expires_at", instant),
                 sa.Column("confirmed_at", instant),
                 sa.Column("revision", whole, nullable=False)),
        sa.Table("athlete_context_version", metadata, _owner(primary_key=True),
                 sa.Column("record_id", sa.String(32), primary_key=True),
                 sa.Column("revision", whole, primary_key=True),
                 sa.Column("payload", sa.JSON, nullable=False)),
        sa.Table("athlete_context_receipt", metadata, _owner(primary_key=True),
                 sa.Column("operation", sa.String(12), primary_key=True),
                 sa.Column("key_hash", sa.String(64), primary_key=True),
                 sa.Column("fingerprint", sa.String(64)),
                 sa.Column("record_id", sa.String(32), nullable=False),
                 sa.Column("revision", whole, nullable=False)),
        sa.Table("athlete_context_permission", metadata, _owner(primary_key=True),
                 sa.Column("retain", sa.Boolean, nullable=False),
                 sa.Column("share", sa.Boolean, nullable=False)),
        sa.Table("entry_version", metadata, _id(), _owner(),
                 sa.Column("kind", sa.String(16), nullable=False),
                 sa.Column("entry_id", whole, nullable=False),
                 sa.Column("created_at", instant, nullable=False),
                 sa.Column("by", sa.String(8), nullable=False, quote=True),  # BY is SQL's own word
                 sa.Column("why", sa.String(8), nullable=False),
                 sa.Column("request_id", sa.String(16)),
                 sa.Column("before", text, nullable=False),
                 sa.CheckConstraint("\"by\" IN ('web', 'claude')", name="by"),
                 sa.CheckConstraint("why IN ('edit', 'undo')", name="why"),
                 sa.Index("ix_entry_version_user_id_kind_entry_id_id", "user_id", "kind", "entry_id", "id"),
                 sa.Index("ix_entry_version_created_at", "created_at")),
    )

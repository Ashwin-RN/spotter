"""Frozen Stage 2 tables, used by 0023 and the first weight mapping."""
import sqlalchemy as sa


def tables(metadata, instant):
    def owner():
        return sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)

    writer = sa.Table("fitness_writer", metadata,
        sa.Column("kind", sa.String(32), primary_key=True),
        sa.Column("generation", sa.Integer, nullable=False),
        sa.Column("writer", sa.String(64), nullable=False),
        sa.Column("last_id", sa.Integer, nullable=False),
        sa.CheckConstraint("last_id BETWEEN 0 AND 2147483647", name="id_range"))
    weight = sa.Table("weight_reading", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("occurred_at", instant),
        sa.Column("original_time", sa.String(64)),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("kg", sa.Float, nullable=False),
        sa.Column("original_value", sa.String(48), nullable=False),
        sa.Column("original_unit", sa.String(2), nullable=False),
        sa.Column("logged_by", sa.String(8), nullable=False),
        sa.Column("dedupe_key", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint("kg BETWEEN 20 AND 400 AND original_unit IN ('kg','lb')", name="weight"),
        sa.CheckConstraint("logged_by IN ('web','claude','import')", name="source"),
        sa.UniqueConstraint("user_id", "id"),
        sa.Index("ix_weight_day", "user_id", "date", "id"),
        sa.Index("ix_weight_import", "user_id", "logged_by", "created_at"),
        sa.Index("ix_weight_key", "user_id", "dedupe_key"))
    history = sa.Table("weight_revision", metadata,
        sa.Column("user_id", sa.Integer, primary_key=True),
        sa.Column("entry_id", sa.Integer, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("at", instant, nullable=False),
        sa.Column("actor", sa.String(12), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(["user_id", "entry_id"], ["weight_reading.user_id", "weight_reading.id"],
                                ondelete="CASCADE"), sa.Index("ix_weight_history_expiry", "at"))
    receipt = sa.Table("fitness_receipt", metadata,
        owner(), sa.Column("key", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "key"),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("proposal", sa.String(64)),
        sa.Column("held_until", instant),
        sa.Column("fingerprint", sa.String(64)),
        sa.Column("authority", sa.String(64)),
        sa.Column("answer", sa.Text),
        sa.Column("expires_at", instant, nullable=False, index=True))
    pending = sa.Table("weight_proposal", metadata,
        owner(), sa.Column("token", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "token"),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("authority", sa.String(64), nullable=False),
        sa.Column("evidence", sa.String(64), nullable=False),
        sa.Column("payload", sa.Text, nullable=False),
        sa.Column("expires_at", instant, nullable=False, index=True))
    return writer, weight, history, receipt, pending


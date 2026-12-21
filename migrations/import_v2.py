"""Frozen Stage 9 tables, used by 0030: a mapping the person confirmed on the import page, saved against the header
fingerprint of the file it was made for, and the choices the person made for a staged import's held days. A mapping
holds column names and the Spotter field, unit, date format and zone each was given, and the exercise names the person
mapped with the Spotter name chosen for each; no other value of a file is kept. Account
and parent go together in every key. No column of an older table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner
from migrations.import_v1 import KINDS, _one_of

CHOICES = ("spotter", "file", "both")  # keep Spotter's entry, take the file's in its place, or keep both
MAPPING_CHARACTERS = 16_384  # the most a saved mapping's JSON holds


def tables(metadata, instant):
    mapping = sa.Table("import_mapping", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("fingerprint", sa.String(64), nullable=False),  # SHA-256 of the file's headers, in order
        sa.Column("shape", sa.String(32), nullable=False),  # the recognised shape, or "mapped"
        sa.Column("mapping", sa.Text, nullable=False),  # the confirmed mapping, as JSON
        sa.Column("created_at", instant, nullable=False),
        sa.Column("used_at", instant, nullable=False),
        sa.CheckConstraint("length(fingerprint) = 64", name="fingerprint"),
        sa.CheckConstraint(f"length(mapping) <= {MAPPING_CHARACTERS}", name="size"),
        sa.UniqueConstraint("user_id", "fingerprint"),
        sa.Index("ix_import_mapping_used", "user_id", "used_at"))
    choice = sa.Table("import_choice", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(16)),  # the kind it covers, or every kind
        sa.Column("part", sa.Integer),  # a cardio choice's one activity (its exercise id), or every activity
        sa.Column("measure", sa.String(16)),  # a measurement choice's one kind (waist, hips), or every kind
        sa.Column("from_date", sa.Date, nullable=False),
        sa.Column("to_date", sa.Date, nullable=False),
        sa.Column("choice", sa.String(8), nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.CheckConstraint(_one_of("choice", CHOICES), name="choice"),
        sa.CheckConstraint("kind IS NULL OR " + _one_of("kind", KINDS), name="kind"),
        sa.CheckConstraint("part IS NULL OR kind = 'cardio_entry'", name="part"),
        sa.CheckConstraint("measure IS NULL OR kind = 'measurement'", name="measure"),
        sa.CheckConstraint("from_date <= to_date", name="dates"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"),
        sa.Index("ix_import_choice_batch", "user_id", "batch_id"))
    return mapping, choice

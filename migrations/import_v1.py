"""Frozen Stage 9 tables, used by 0029 and the first import mapping: the record of each import (a batch), one item for
each entry a published batch wrote, and the parsed rows a file's preview holds until it is published, cancelled or
expires. Only what reconciliation and undo need: no file, no row text beyond a staged row's parsed payload, no vendor
name beyond its namespace. Account and parent go together in every key. No column of an older table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner

STATUSES = ("staged", "published", "undone", "expired", "cancelled")
OUTCOMES = ("written", "updated")  # what a published item did to its entry
KINDS = ("bodyweight", "measurement", "lift_session", "food_entry", "cardio_entry")  # the kinds an import writes
COUNTS = ("ready", "duplicate", "changed", "ambiguous", "excluded", "invalid")  # the six a preview shows


def _one_of(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def tables(metadata, instant):
    # A batch's id is never given again, so an undo or a token read for a batch that was erased finds nothing, never
    # a later batch: SQLite's AUTOINCREMENT, as Postgres's sequence already is.
    batch = sa.Table("import_batch", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("namespace", sa.String(32)),  # the source app, as the call named it
        sa.Column("mapping_version", sa.String(16)),  # a file's saved mapping: a later package fills it
        sa.Column("source_digest", sa.String(64), nullable=False),  # SHA-256 of the rows and units as sent
        sa.Column("proposal", sa.String(64)),  # SHA-256 of the preview's token: a write sent again finds its batch
        sa.Column("status", sa.String(10), nullable=False),
        *(sa.Column(name, sa.Integer, nullable=False) for name in COUNTS),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("published_at", instant),
        sa.Column("expires_at", instant, nullable=False),  # a staged batch's end: the sweep deletes it after
        # What a staged batch's preview made of the person's exercises and names, as JSON (import_file._undoes): taken
        # away again when the batch is cancelled or ends unpublished. Null once nothing is to be taken away.
        sa.Column("made", sa.Text),
        sa.CheckConstraint(_one_of("status", STATUSES), name="status"),
        sa.CheckConstraint(" AND ".join(f"{name} >= 0" for name in COUNTS), name="counts"),
        sa.CheckConstraint("status NOT IN ('published', 'undone') OR published_at IS NOT NULL", name="published"),
        sa.UniqueConstraint("user_id", "id"),
        sa.UniqueConstraint("user_id", "proposal"),
        sa.Index("ix_import_batch_expiry", "expires_at"),  # the sweep's, across every account
        sa.Index("ix_import_batch_created", "user_id", "created_at"),
        sqlite_autoincrement=True)
    item = sa.Table("import_item", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("namespace", sa.String(32)),
        sa.Column("source_id", sa.String(128)),
        sa.Column("part", sa.Integer, nullable=False),  # the entry's place in its row: a food row writes several
        sa.Column("occurrence", sa.Integer, nullable=False),  # the row's place among the same rows of its call
        sa.Column("content", sa.String(64), nullable=False),  # SHA-256 of the row's content as imported
        sa.Column("outcome", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("entry_id", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),  # the entry's revision once the batch committed
        sa.Column("prior_revision", sa.Integer),  # an updated entry's revision before: its kept version puts it back
        sa.CheckConstraint(_one_of("outcome", OUTCOMES), name="outcome"),
        sa.CheckConstraint(_one_of("kind", KINDS), name="kind"),
        sa.CheckConstraint("part >= 0 AND occurrence > 0 AND revision > 0", name="numbers"),
        sa.CheckConstraint("entry_id > 0", name="entry"),
        sa.CheckConstraint("(outcome = 'written' AND prior_revision IS NULL) OR (outcome = 'updated' AND "
                           "prior_revision IS NOT NULL AND prior_revision > 0 AND prior_revision < revision)",
                           name="prior"),
        sa.CheckConstraint("(source_id IS NULL) OR (namespace IS NOT NULL)", name="source"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"),
        sa.Index("ix_import_item_batch", "user_id", "batch_id"),
        sa.Index("ix_import_item_entry", "user_id", "kind", "entry_id"),
        # One item a source's part in a batch: a later batch may record the same source again (an updated item).
        # Its first three columns serve the look-up by source (imports._by_source).
        sa.Index("ix_import_item_source", "user_id", "namespace", "source_id", "part", "batch_id", unique=True,
                 sqlite_where=sa.text("source_id IS NOT NULL"), postgresql_where=sa.text("source_id IS NOT NULL")))
    stage = sa.Table("import_stage", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),  # the row's order in its file
        sa.Column("payload", sa.Text, nullable=False),  # the parsed row, as JSON
        sa.Column("expires_at", instant, nullable=False),
        sa.CheckConstraint("position > 0", name="position"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "batch_id", "position"),
        sa.Index("ix_import_stage_expiry", "expires_at"))  # the sweep's, across every account
    return batch, item, stage

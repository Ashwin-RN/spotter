"""Frozen Stage 9 tables, used by 0032: the shapes of files the import page did not recognise, and the record of each
batch undo.

import_shape_seen: one row per account and shape, a shape being the SHA-256 of the file kind and the normalised,
sorted column names. Only the hash, how many times the account brought it, and when first and last: never a column
name, a cell value, a file name or a row.
import_shape: a shape's column names and the mapping the person confirmed for it, in readable form, kept only while
SHAPE_ACCOUNTS different accounts or more hold a seen row for it. It has no owner: erasure deletes it when the
accounts left fall under SHAPE_ACCOUNTS.
import_undo: what one undo of a batch did, in counts, so the page can say it and a partly undone batch reads as one.
Account and parent go together in every key. No column of an older table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner
from migrations.import_v1 import _one_of

SHAPE_ACCOUNTS = 3  # different accounts that must bring a shape before its column names are kept readable
FILE_KINDS = ("csv", "json")  # what the page read the file as: delimited text, or JSON
SHAPE_CHARACTERS = 16_384  # the most a readable shape's column names, or its mapping, hold as JSON
UNDO_COUNTS = ("reverted", "kept", "expired", "gone")  # import_undo.confirm's four lists, counted


def tables(metadata, instant):
    seen = sa.Table("import_shape_seen", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("fingerprint", sa.String(64), nullable=False),  # SHA-256 of the file kind and the sorted names
        sa.Column("times", sa.Integer, nullable=False),  # previews this account asked of a file of this shape
        sa.Column("first_seen", instant, nullable=False),
        sa.Column("last_seen", instant, nullable=False),
        sa.CheckConstraint("length(fingerprint) = 64", name="fingerprint"),
        sa.CheckConstraint("times > 0", name="times"),
        sa.CheckConstraint("first_seen <= last_seen", name="seen"),
        sa.UniqueConstraint("user_id", "fingerprint"),
        sa.Index("ix_import_shape_seen_fingerprint", "fingerprint"))  # the accounts of one shape, across accounts
    shape = sa.Table("import_shape", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("file_kind", sa.String(8), nullable=False),
        sa.Column("columns", sa.Text, nullable=False),  # the normalised names, sorted, as JSON
        sa.Column("mapping", sa.Text, nullable=False),  # the last mapping confirmed for it, as JSON: names and fields
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.CheckConstraint("length(fingerprint) = 64", name="fingerprint"),
        sa.CheckConstraint(_one_of("file_kind", FILE_KINDS), name="file_kind"),
        sa.CheckConstraint(f"length(columns) <= {SHAPE_CHARACTERS} AND length(mapping) <= {SHAPE_CHARACTERS}",
                           name="size"),
        sa.UniqueConstraint("fingerprint"))
    undo = sa.Table("import_undo", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        *(sa.Column(name, sa.Integer, nullable=False) for name in UNDO_COUNTS),
        sa.Column("created_at", instant, nullable=False),
        sa.CheckConstraint(" AND ".join(f"{name} >= 0" for name in UNDO_COUNTS) + " AND reverted > 0", name="counts"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "batch_id"))  # a batch is undone once
    return seen, shape, undo

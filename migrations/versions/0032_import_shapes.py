"""Tenth: the shapes of files the import page did not recognise (a hash and counts per account, and the readable
names only once 3 accounts bring the same shape), and the record of each batch undo. No column of an older table
changes. A schema upgrade never switches a writer, and nothing writes these tables until every store has switched.

The downgrade refuses while an account's row is held: a shape counted against an account (import_shape_seen) or an
undo recorded (import_undo), each a person's record. It never refuses for import_shape, the readable names, and drops
them with the table, deliberately: they belong to no account, they are kept only while 3 accounts hold the shape, and
once no import_shape_seen row is left no shape meets that rule. Dropping readable names is the safe direction for
privacy, so a downgrade never waits on them."""
from alembic import op
import sqlalchemy as sa
from migrations.import_v3 import tables

revision = "0032"
down_revision = "0031"


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("import_batch", metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("user_id", sa.Integer))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    for table in definitions():
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a shape or an undo was ever recorded
        raise RuntimeError("Downgrade the import shapes and undo record on a connection, never as offline SQL.")
    bind = op.get_bind()
    # The account rows refuse; import_shape's readable names never do, and go with the table (the module notes)
    if bind.scalar(sa.text("SELECT count(*) FROM import_shape_seen")) or \
            bind.scalar(sa.text("SELECT count(*) FROM import_undo")):
        raise RuntimeError("Cannot downgrade while a file shape or an undo is recorded.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

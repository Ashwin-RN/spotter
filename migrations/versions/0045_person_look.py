"""Twenty-second: a person's open look (person_look): migrations/looks_v1.py. One new table and nothing else: no older table, user
among them, is altered, up or down, and no row that is there is read or changed. Old code refuses this revision
(weight_store.REVISION).

The downgrade refuses, before any change, with a count and no look, while a person has a row: the older code has no place for it.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.looks_v1 import tables

revision = "0045"
down_revision = "0044"


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    for table in definitions():
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a look would be lost
        raise RuntimeError("Downgrade the looks on a connection, never as offline SQL.")
    (looks,) = definitions()
    if held := op.get_bind().scalar(sa.select(sa.func.count()).select_from(looks)):
        raise RuntimeError(f"Cannot downgrade: the older code has no place for it. Found {held} rows of {looks.name}. Nothing was changed.")
    op.drop_table(looks.name)

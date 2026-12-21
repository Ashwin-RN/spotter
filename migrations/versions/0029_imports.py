"""Seventh: the record of imports, their items and a file's staged rows. No column of an older table changes. A schema
upgrade never switches a writer, and nothing writes these tables until every store has switched."""
from alembic import op
import sqlalchemy as sa
from migrations.import_v1 import tables

revision = "0029"
down_revision = "0028"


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
    if op.get_context().as_sql:  # offline SQL cannot ask whether a batch was ever published
        raise RuntimeError("Downgrade the import record on a connection, never as offline SQL.")
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM import_batch")):
        raise RuntimeError("Cannot downgrade while an import is recorded.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

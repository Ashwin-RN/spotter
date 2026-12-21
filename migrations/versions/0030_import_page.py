"""Eighth: the import page's saved mappings and the choices made for a staged import's held days. No column of an
older table changes. A schema upgrade never switches a writer, and nothing writes these tables until every store has
switched."""
from alembic import op
import sqlalchemy as sa
from migrations.import_v2 import tables

revision = "0030"
down_revision = "0029"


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
    if op.get_context().as_sql:  # offline SQL cannot ask whether a mapping was ever saved
        raise RuntimeError("Downgrade the import page's tables on a connection, never as offline SQL.")
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM import_mapping")):
        raise RuntimeError("Cannot downgrade while a mapping is saved.")
    if bind.scalar(sa.text("SELECT count(*) FROM import_choice")):
        raise RuntimeError("Cannot downgrade while a choice for a held day is saved.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

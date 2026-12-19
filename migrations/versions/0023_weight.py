"""First switched fitness domain. A schema upgrade never switches a writer."""
from alembic import op
import sqlalchemy as sa
from migrations.weight_v1 import tables

revision = "0023"
down_revision = "0022"


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    objects = definitions()
    for table in objects:
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if not op.get_context().as_sql:
        if op.get_bind().scalar(sa.text("SELECT generation FROM fitness_writer WHERE kind='bodyweight'")) is not None:
            raise RuntimeError("Cannot downgrade switched weight storage.")
    for table in reversed(definitions()):
        op.drop_table(table.name)


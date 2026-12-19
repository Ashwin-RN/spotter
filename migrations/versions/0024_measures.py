"""Second switched fitness domain: measurements, sleep, resting heart rate, water and steps as events.
A schema upgrade never switches a writer."""
from alembic import op
import sqlalchemy as sa
from migrations.measure_v1 import tables

revision = "0024"
down_revision = "0023"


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
    if op.get_context().as_sql:  # offline SQL cannot ask whether the store has switched
        raise RuntimeError("Downgrade the measurement storage on a connection, never as offline SQL.")
    if True:
        if op.get_bind().scalar(sa.text("SELECT generation FROM fitness_writer WHERE kind='measurement'")) is not None:
            raise RuntimeError("Cannot downgrade switched measurement storage.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

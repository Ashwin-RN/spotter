"""Third: sessions with ordered sets, cardio and climbs on the switched store. A schema upgrade never switches a writer."""
from alembic import op
import sqlalchemy as sa
from migrations.activity_v1 import tables

revision = "0025"
down_revision = "0024"


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("exercise", metadata, sa.Column("id", sa.Integer, primary_key=True))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    for table in definitions():
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether the store has switched
        raise RuntimeError("Downgrade the activity storage on a connection, never as offline SQL.")
    if True:
        if op.get_bind().scalar(sa.text("SELECT generation FROM fitness_writer WHERE kind='lift_session'")) is not None:
            raise RuntimeError("Cannot downgrade switched storage.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

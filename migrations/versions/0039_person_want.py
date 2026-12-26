"""Seventeenth: what a person answered to the questions of the first-time set-up (person_want), and the AI apps they got an
answer through (person_app): migrations/wants_v1.py. Two new tables and nothing else: no older table, user among them, is
altered, up or down, and no row that is there is read or changed. Old code refuses this revision (weight_store.REVISION).

The downgrade drops both with what they hold, as 0036's drops the other settings: an older build has no reader of them
and answers everybody as one who was not asked. They can be given again on one page.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.wants_v1 import tables

revision = "0039"
down_revision = "0038"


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
    for table in reversed(definitions()):
        op.drop_table(table.name)

"""Fourteenth: what a person says of a day (day_fact), the targets they had before (target_change), the questions
Spotter offered to ask (question_asked), and whether it may suggest one (question_choice, one row a person at most, and
no row while they have not said): migrations/shapes_v1.py. Four new tables and nothing else: no older table, user among
them, is altered, up or down, and no row that is there is read or changed. A schema upgrade never switches a writer, and
nothing writes these until every store has switched. Old code refuses this revision (its REVISIONS lack 0036).

The downgrade drops target_change, question_asked and question_choice: an older build has no reader of any and suggests
no question, and the account keeps the targets it has now. It refuses, before any change, with counts and no text, while
a day fact is held, live or deleted, or a kept version of one: those are what the person said, and no other place holds
them. It refuses too while a lift waits for the person's yes: it is kept in a table there was before, where an older build
would never ask it again and never end it.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.shapes_v1 import SHAPES, tables

revision = "0036"
down_revision = "0035"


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
    if op.get_context().as_sql:  # offline SQL cannot ask whether a day fact would be lost
        raise RuntimeError("Downgrade the day facts on a connection, never as offline SQL.")
    bind = op.get_bind()
    facts = bind.scalar(sa.select(sa.func.count()).select_from(sa.table("day_fact")))
    kept = bind.scalar(sa.select(sa.func.count()).select_from(sa.table("fitness_revision")).where(
        sa.column("kind").in_(SHAPES)))  # a version's kind is its entry's shape
    waits = bind.scalar(sa.select(sa.func.count()).select_from(sa.table("weight_proposal")).where(
        sa.column("payload").like('{"operation":"lifts",%')))  # as services/slips.py writes one
    if facts or kept or waits:
        raise RuntimeError(f"Cannot downgrade: what a person said of a day would be lost, or a lift left waiting. Found "
                           f"{facts} rows of day_fact, {kept} kept versions of one and {waits} lifts that wait for a yes. "
                           "Nothing was changed.")
    for table in reversed(definitions()):
        op.drop_table(table.name)

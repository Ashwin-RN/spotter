"""Fourteenth: what a person says of a day (day_fact), the targets they had before (target_change), and the questions
Spotter offered to ask (question_asked): migrations/shapes_v1.py. Three new tables, and two columns on user:
suggest_questions, whether Spotter may suggest a question, NOT NULL with the database default true, so every account
that exists has it on as a new one does, and questions_since, when the person last said it may (null: never said). No
row that is there is read or written. A schema upgrade never switches a writer, and nothing writes these until every
store has switched. Old code refuses this revision (its REVISIONS lack 0036).

The downgrade drops target_change, question_asked and the two columns, with no table rebuild (SQLite drops a column in
place): an older build has no reader of any, and suggests no question. The account keeps the targets it has now. It
refuses, before any change, with counts and no text, while a day fact is held, live or deleted, or a kept version of
one: those are what the person said, and no other place holds them.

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
    op.add_column("user", sa.Column("suggest_questions", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("user", sa.Column("questions_since", sa.DateTime(timezone=True)))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a day fact would be lost
        raise RuntimeError("Downgrade the day facts on a connection, never as offline SQL.")
    bind = op.get_bind()
    facts = bind.scalar(sa.select(sa.func.count()).select_from(sa.table("day_fact")))
    kept = bind.scalar(sa.select(sa.func.count()).select_from(sa.table("fitness_revision")).where(
        sa.column("kind").in_(SHAPES)))  # a version's kind is its entry's shape
    if facts or kept:
        raise RuntimeError(f"Cannot downgrade: what a person said of a day would be lost. Found {facts} rows of "
                           f"day_fact and {kept} kept versions of one. Nothing was changed.")
    for column in ("questions_since", "suggest_questions"):
        op.drop_column("user", column)
    for table in reversed(definitions()):
        op.drop_table(table.name)

"""Twelfth: an import written in parts (P6). Four tables (import_run, import_rows, import_part, import_run_exercise),
import_batch.page, and on import_item the columns position, ordinal, grp, undo and undo_why with three rules and three
partial indexes (migrations/import_v4.py). A schema upgrade never switches a writer, and nothing writes these until
every store has switched.

import_batch.page is a plain added column: its status rule is untouched, so SQLite rebuilds nothing. import_item's
rules need a rebuild on SQLite (by batch, with foreign keys off: migrations/env.py); nothing points at import_item. On
PostgreSQL, ALTER TABLE makes each change. Old code refuses this revision (its REVISIONS lack 0034); stop the old
process before it is applied, as a connection it admitted before skips that check.

The downgrade refuses while any run is checking, ready, queued, writing, waiting, paused or undoing, or any part is
left for the person (review): each is an import the person said yes to, or is about to. Then it drops the indexes,
the columns and the tables. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.import_v4 import ITEM_INDEXES, ITEM_RULES, batch_columns, item_columns, tables

revision = "0034"
down_revision = "0033"

OPEN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")  # a run the downgrade refuses


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("exercise", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("import_batch", metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("user_id", sa.Integer))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    for column in batch_columns():
        op.add_column("import_batch", column)
    with op.batch_alter_table("import_item") as batch:
        for column in item_columns():
            batch.add_column(column)
        for name, condition in ITEM_RULES.items():
            batch.create_check_constraint(op.f(f"ck_import_item_{name}"), condition)
    for name, cols, unique, where in ITEM_INDEXES:
        op.create_index(op.f(name), "import_item", list(cols), unique=unique, sqlite_where=sa.text(where),
                        postgresql_where=sa.text(where))
    for table in definitions():
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether an import is still being written
        raise RuntimeError("Downgrade the import parts on a connection, never as offline SQL.")
    bind = op.get_bind()
    states = ", ".join(f"'{state}'" for state in OPEN)
    if bind.scalar(sa.text(f"SELECT count(*) FROM import_run WHERE state IN ({states})")):
        raise RuntimeError("Cannot downgrade while an import is being checked, previewed, written or undone.")
    if bind.scalar(sa.text("SELECT count(*) FROM import_part WHERE state = 'review'")):
        raise RuntimeError("Cannot downgrade while a day of an import is left for the person to look at.")
    for table in reversed(definitions()):
        op.drop_table(table.name)
    for name, _, _, _ in reversed(ITEM_INDEXES):
        op.drop_index(op.f(name), table_name="import_item")
    with op.batch_alter_table("import_item") as batch:
        for name in reversed(ITEM_RULES):
            batch.drop_constraint(op.f(f"ck_import_item_{name}"), type_="check")
        for column in reversed(item_columns()):
            batch.drop_column(column.name)
    for column in reversed(batch_columns()):
        op.drop_column("import_batch", column.name)

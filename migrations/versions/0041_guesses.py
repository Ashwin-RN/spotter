"""Eighteenth: a saved food says which of its numbers are an estimate. food_saved gains estimated and macros_estimated
(migrations/guess_v1.py), both false for every food there is: nothing says today which of those were guessed.

Plain added columns with a server default: SQLite and PostgreSQL both add them with no table rebuilt, no row is read, and it
can be written out as SQL. Old code refuses this revision (its REVISION is 0040).

The downgrade refuses, before any change, with counts and no text, while a saved food or a kept version of one is marked: a
guess would read as the person's own number from then on.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
import json

from alembic import op
import sqlalchemy as sa
from migrations.guess_v1 import MARKS, TABLE, mark_columns

revision = "0041"
down_revision = "0040"

BATCH = 1000  # the versions read at a time


def upgrade():
    for column in mark_columns():
        op.add_column(TABLE, column)


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a mark would be lost
        raise RuntimeError("Downgrade the marks on a connection, never as offline SQL.")
    held = [f"{count} {what}" for count, what in _in_the_way(op.get_bind()) if count]
    if held:
        raise RuntimeError("Cannot downgrade: an estimate would read as a stated number. Found "
                           + "; ".join(held) + ". Nothing was changed.")
    for name in reversed(MARKS):
        op.drop_column(TABLE, name)


def _in_the_way(bind):
    """(how many, what) of each thing whose mark the older code would drop."""
    marked = sa.or_(*(sa.column(name, sa.Boolean).is_(sa.true()) for name in MARKS))
    yield bind.scalar(sa.select(sa.func.count()).select_from(sa.table(TABLE)).where(marked)), f"rows of {TABLE} marked"
    kept = bind.execute(sa.select(sa.column("before")).select_from(sa.table("fitness_revision")).where(
        sa.column("kind") == "saved_food").execution_options(yield_per=BATCH))
    yield (sum(1 for text in kept.scalars() if any(json.loads(text).get(name) for name in MARKS)),
           "rows of fitness_revision, of a saved food, marked")

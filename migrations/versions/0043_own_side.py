"""Twentieth: a target may be one to reach or one to stay under because the person said so. target_change gains direction
(migrations/sides_v1.py), null for every row there is: nobody was asked, so nothing is known of what they meant.

A plain added column that may be null: SQLite and PostgreSQL both add it with no table rebuilt, no row is read, and it can be
written out as SQL. Steps, sleep and water need none: their plan_goal row has had a direction from the start.

The downgrade refuses, before any change, with counts and no text, while anybody's word is held: the older code would read a limit
as a number to reach.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.sides_v1 import NAME, TABLE, side_column

revision = "0043"
down_revision = "0041"  # there is no 0042: the backups it was held for take the next free number


def upgrade():
    op.add_column(TABLE, side_column())


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a word would be lost
        raise RuntimeError("Downgrade the side of a target on a connection, never as offline SQL.")
    held = [f"{count} {what}" for count, what in _in_the_way(op.get_bind()) if count]
    if held:
        raise RuntimeError("Cannot downgrade: a limit would read as a number to reach. Found " + "; ".join(held) + ". Nothing was changed.")
    op.drop_column(TABLE, NAME)  # with its own check: a batch would copy the check without the column


def _in_the_way(bind):
    """(how many, what) of each thing whose side the older code would not read."""
    count = lambda table, *where: bind.scalar(sa.select(sa.func.count()).select_from(sa.table(table)).where(*where))  # noqa: E731
    yield count(TABLE, sa.column(NAME).is_not(None)), f"rows of {TABLE} with a direction"
    yield count("plan_goal", sa.column("kind") == "amount", sa.column("direction") == "down"), "rows of plan_goal, an amount to stay under"
    yield count("plan_change", sa.column("field") == "direction"), "rows of plan_change, of a direction"

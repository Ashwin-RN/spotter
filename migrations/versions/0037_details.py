"""Fifteenth: what a person said of a set, a workout, a cardio entry, a climb or a goal beside its numbers. Its table
gains details: a short JSON text of 2 to 4,000 characters, null for none (migrations/details_v1.py). With it, three
things of no person's words: weight_revision and measurement_revision gain request_id, null for every version there is;
import_item gains moment, zone and said, when an imported row was, the time zone it was read in and a digest of what it
said beside its numbers, null for every item there is; and food_log an index of the entries that name a USDA food, by
which the hourly clean-up of the food cache looks for them.

Plain added columns and one index: SQLite and PostgreSQL both add them with no table rebuilt, no row that is there is
read or changed by the upgrade, and it can be written out as SQL. Nothing writes details at 0037 until the code that
does is there. Old code refuses this revision (its REVISIONS lack 0037).

The downgrade refuses, before any change, with counts and no text, while a row or a kept version of one holds details, a
lift waits for the person's yes, or an import is unfinished, since either may still write one. It asks what is held: a
name with nothing under it is no detail. A staged import that has ended does not count. The index, the ids of requests
and the moments, zones and digests of imported rows go without a question: they hold nothing a person said, and older
code matches an imported row by its entry's own.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
import json
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa
from migrations.details_v1 import (HISTORIES, ITEMS, TABLES, details_column, imported_columns, named_foods,
                                   request_column)

revision = "0037"
down_revision = "0036"

KEPT = ("lift_session", "cardio_entry", "climb", "goal")  # the kinds whose versions may hold details
SET_ITEMS = 6  # a set in a version, before its details
OPEN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")  # an unfinished run, as in 0035
NOTHING = (None, "", "{}", {})  # details with nothing said
BATCH = 1000  # the versions read at a time


def upgrade():
    for table in TABLES:
        op.add_column(table, details_column())
    for table in HISTORIES:
        op.add_column(table, request_column())
    for column in imported_columns():
        op.add_column(ITEMS, column)
    food_log = sa.Table("food_log", sa.MetaData(), sa.Column("usda_fdc_id", sa.Integer))
    op.execute(sa.schema.CreateIndex(named_foods(food_log)))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a detail would be lost
        raise RuntimeError("Downgrade the details on a connection, never as offline SQL.")
    held = [f"{count} {what}" for count, what in _in_the_way(op.get_bind()) if count]
    if held:
        raise RuntimeError("Cannot downgrade: details would be lost, or could still be written. Found "
                           + "; ".join(held) + ". Nothing was changed.")
    op.drop_index("ix_food_log_usda", "food_log")
    for column in reversed(imported_columns()):
        op.drop_column(ITEMS, column.name)
    for table in reversed(HISTORIES):
        op.drop_column(table, "request_id")
    for table in reversed(TABLES):
        op.drop_column(table, "details")


def _in_the_way(bind):
    """(how many, what) of each thing the older code would drop or could not read."""
    def count(name, *where):
        return bind.scalar(sa.select(sa.func.count()).select_from(sa.table(name)).where(*where))

    def has_details(version):
        # A set has no names: one of more items holds details, and the older code cannot read it.
        return version.get("details") not in NOTHING or any(len(row) > SET_ITEMS for row in version.get("sets") or ())

    ahead = sa.column("expires_at", sa.DateTime(timezone=True)) > datetime.now(timezone.utc)
    state = sa.column("state", sa.String)
    for table in TABLES:
        yield count(table, sa.column("details") != "{}"), f"rows of {table} with details"  # null is neither
    kept = bind.execute(sa.select(sa.column("before")).select_from(sa.table("fitness_revision")).where(
        sa.column("kind").in_(KEPT)).execution_options(yield_per=BATCH))  # on the query, never on bind (0035)
    yield sum(1 for text in kept.scalars() if has_details(json.loads(text))), "rows of fitness_revision with details"
    yield (count("weight_proposal", sa.column("payload").like('{"operation":"lifts",%')),  # as services/slips.py writes one
           "lifts that wait for a yes")
    yield count("import_batch", sa.column("status") == "staged", ahead), "staged imports that have not ended"
    yield count("import_run", state.in_(OPEN)), "imports being checked, previewed, written or undone"
    yield count("import_part", state == "review"), "days of an import left for the person to look at"

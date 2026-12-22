"""Thirteenth: a note on every entry, and a private note with no kind or subject. weight_reading, measurement_event,
food_log and activity_climb gain notes (Text, not null, "" for none: migrations/notes_v1.py), and memory_note's kind and
subject may be null. A schema upgrade never switches a writer, and nothing writes a note there until every store has
switched.

The four columns are plain added ones with a server default: SQLite and PostgreSQL both add them with no rebuild, and
read "" for every old row. The upgrade reads no row, so it can be written out as SQL. Dropping NOT NULL rebuilds
memory_note on SQLite (by batch, with foreign keys off: migrations/env.py; with them on, the rebuild would delete every
kept version of every note), and keeps its named rules and its three indexes. On PostgreSQL, ALTER TABLE makes each
change. No rule changes. Old code refuses this revision (its REVISIONS lack 0035).

The downgrade removes no text a person wrote. It refuses, before any change, with counts and no text, while an entry of
the four holds a note, a private note or a kept version of one has no kind or no subject, a kept version of an entry
holds a note its row may no longer show, or a held weigh-in or an unfinished import may still write one. A held weigh-in
lasts at most 24 hours: wait for it. An answer kept for a retry is given again as text, so it does not count.

Stop every process first, the import's workers included, for the upgrade and for the downgrade: a connection admitted
before skips the check of the revision. Never edit this file once it has run on the host."""
import json
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa
from migrations.notes_v1 import TABLES, notes_column

revision = "0035"
down_revision = "0034"

OPEN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")  # an unfinished run, as in 0034
BATCH = 1000  # the versions read at a time


def upgrade():
    for table in TABLES:
        op.add_column(table, notes_column())
    _need_kind_and_subject(False)


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a note would be lost
        raise RuntimeError("Downgrade the notes on a connection, never as offline SQL.")
    held = [f"{count} {what}" for count, what in _in_the_way(op.get_bind()) if count]
    if held:
        raise RuntimeError("Cannot downgrade: notes would be lost, or could not be read. Found "
                           + "; ".join(held) + ". Nothing was changed.")
    _need_kind_and_subject(True)
    for table in reversed(TABLES):
        op.drop_column(table, "notes")


def _need_kind_and_subject(needed: bool) -> None:
    with op.batch_alter_table("memory_note") as batch:
        batch.alter_column("kind", existing_type=sa.String(12), nullable=not needed)
        batch.alter_column("subject", existing_type=sa.String(8), nullable=not needed)


def _in_the_way(bind):
    """(how many, what) of each thing the older code would drop or could not read."""
    def count(name, *where):
        return bind.scalar(sa.select(sa.func.count()).select_from(sa.table(name)).where(*where))

    def versions(name, column, spoils, *where):
        """The kept versions whose values, as JSON, spoils says yes to: read a batch at a time and parsed here, so both
        databases read them alike."""
        found = bind.execute(sa.select(sa.column(column)).select_from(sa.table(name)).where(*where).execution_options(
            yield_per=BATCH))  # on the query, never on bind: there it stays, and PostgreSQL runs each ALTER as a cursor
        return sum(1 for text in found.scalars() if spoils(json.loads(text)))

    def has_note(values):
        return "notes" in values  # only a version of an entry that had text holds the key

    def has_no_kind(values):
        return values.get("kind") is None or values.get("subject") is None

    now = datetime.now(timezone.utc)
    ahead = sa.column("expires_at", sa.DateTime(timezone=True)) > now
    state = sa.column("state", sa.String)
    for table in TABLES:
        yield count(table, sa.column("notes", sa.Text) != ""), f"rows of {table} with a note"
    yield (count("memory_note", sa.or_(sa.column("kind").is_(None), sa.column("subject").is_(None))),
           "rows of memory_note with no kind or no subject")
    yield versions("memory_revision", "snapshot", has_no_kind), "rows of memory_revision with no kind or no subject"
    yield versions("weight_revision", "snapshot", has_note), "rows of weight_revision with a note"
    yield versions("measurement_revision", "snapshot", has_note), "rows of measurement_revision with a note"
    # A lift session's and a cardio entry's version always holds the key: they had notes before.
    yield (versions("fitness_revision", "before", has_note, sa.column("kind").in_(("food_entry", "climb"))),
           "rows of fitness_revision, of a food entry or a climb, with a note")
    yield count("weight_proposal", ahead), "rows of weight_proposal that have not ended"
    yield count("import_batch", sa.column("status") == "staged", ahead), "staged imports that have not ended"
    yield count("import_run", state.in_(OPEN)), "imports being checked, previewed, written or undone"
    yield count("import_part", state == "review"), "days of an import left for the person to look at"

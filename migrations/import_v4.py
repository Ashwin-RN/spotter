"""Frozen Stage 9 tables, used by 0034: an import written in parts (P6). A file the person said yes to is accepted
whole and written by a runner, a part at a time, after the request that accepted it.

import_run: one row per batch written in parts, its state (checking, ready, queued, writing, waiting, paused, undoing,
done, stopped), the plan version the yes accepted, the runner's claim and the counts the page shows. Its key is the
batch's (user_id, batch_id).
import_rows: a large send's rows until its yes, in chunks of up to 1,000 rows, each the base64 of the zlib of the JSON
list (Text, not a binary column).
import_part: one part of a plan: its entries and sets, its dates, its state (todo, done, review, kept, skipped) and
the frozen payload the runner writes.
import_run_exercise: the exercises a candidate or accepted plan names, each with the revision the plan read. Its key
to exercise has no ON DELETE action, so a reserved exercise cannot be deleted while the reservation stands.

import_batch gains page (the import page's details, as JSON) and import_item gains position, ordinal, grp, undo and
undo_why. Every CHECK is named here (ck_<table>_<name> by the naming convention): 17 in all. Account and parent go
together in every key. No column of an older table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner
from migrations.import_v1 import _one_of

RUN_STATES = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing", "done", "stopped")
RUN_REASONS = ("stuck", "account")  # why a run is paused
RUN_BY = ("web", "claude")  # who accepted it: the page or the assistant
RUN_COUNTS = ("rows_total", "entries_total", "sets_total", "entries_written", "parts_total", "parts_done",
              "review_parts")
PART_STATES = ("todo", "done", "review", "kept", "skipped")
PART_REASONS = ("changed", "earlier_import", "exercise_gone")  # why a part is left for the person
ITEM_UNDO = ("reverted", "kept", "expired", "gone")  # what an undo in parts decided for one item

# The rules on each table, by name (each ck_<table>_<name>).
RUN_RULES = {
    "state": _one_of("state", RUN_STATES),
    "reason": "reason IS NULL OR " + _one_of("reason", RUN_REASONS),
    "paused": "(state = 'paused') = (reason IS NOT NULL)",
    "by": _one_of('"by"', RUN_BY),
    "version": "plan_version >= 0 AND (accepted_version IS NULL OR accepted_version = plan_version)",
    "accepted": "(state IN ('checking', 'ready')) = (accepted_at IS NULL)",
    "counts": " AND ".join(f"{name} >= 0" for name in RUN_COUNTS),
}
ROWS_RULES = {"numbers": 'chunk > 0 AND "rows" > 0'}
PART_RULES = {
    "number": "number > 0",
    "state": _one_of("state", PART_STATES),
    "reason": "reason IS NULL OR " + _one_of("reason", PART_REASONS),
    "review": "(state IN ('review', 'kept')) = (reason IS NOT NULL)",
    "sizes": "entries >= 0 AND sets >= 0",
    "dates": "from_date <= to_date",
}
ITEM_RULES = {
    "place": "(position IS NULL AND ordinal IS NULL) OR "
             "(position IS NOT NULL AND ordinal IS NOT NULL AND position > 0 AND ordinal >= 0)",
    "grp": "grp IS NULL OR grp > 0",
    "undo": "undo IS NULL OR " + _one_of("undo", ITEM_UNDO),
}
# The indexes 0034 adds to import_item: (name, columns, unique, where).
ITEM_INDEXES = (
    ("uq_import_item_place", ("user_id", "batch_id", "position", "ordinal"), True, "position IS NOT NULL"),
    ("uq_import_item_updated", ("user_id", "batch_id", "kind", "entry_id"), True, "outcome = 'updated'"),
    ("ix_import_item_group", ("user_id", "batch_id", "grp"), False, "grp IS NOT NULL"),
)


def batch_columns() -> list:
    """The column 0034 adds to import_batch: the page's details as JSON, null for a chat batch."""
    return [sa.Column("page", sa.Text)]


def item_columns() -> list:
    """The columns 0034 adds to import_item, each nullable: the row's place in its send (position, the row's n, and
    ordinal, the food entry's place in its row from 1, 0 for any other kind), the plan group, and what an undo in
    parts decided for it and why."""
    return [sa.Column("position", sa.Integer),
            sa.Column("ordinal", sa.Integer),
            sa.Column("grp", sa.Integer),
            sa.Column("undo", sa.String(8)),
            sa.Column("undo_why", sa.String(16))]


def item_indexes(table) -> list:
    """The three partial indexes of ITEM_INDEXES on a table holding import_item's columns, SQLite and PostgreSQL
    both."""
    return [sa.Index(name, *(table.c[c] for c in cols), unique=unique, sqlite_where=sa.text(where),
                     postgresql_where=sa.text(where)) for name, cols, unique, where in ITEM_INDEXES]


def extend(batch, item) -> None:
    """The models' import_batch and import_item given what 0034 adds: columns, rules and indexes (app/import_store)."""
    for column in batch_columns():
        batch.append_column(column)
    for column in item_columns():
        item.append_column(column)
    for name, condition in ITEM_RULES.items():
        item.append_constraint(sa.CheckConstraint(condition, name=name))
    item_indexes(item)  # an index built on a table's columns joins that table


def _rules(rules: dict) -> list:
    return [sa.CheckConstraint(condition, name=name) for name, condition in rules.items()]


def _number(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer, nullable=False, server_default="0")


def tables(metadata, instant):
    """import_run, import_rows, import_part and import_run_exercise, in the order they are built."""
    run = sa.Table("import_run", metadata,
        owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(8)),
        sa.Column("by", sa.String(6), nullable=False, quote=True),
        _number("plan_version"),
        sa.Column("accepted_version", sa.Integer),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("accepted_at", instant),
        sa.Column("done_at", instant),
        sa.Column("stopped_at", instant),  # set by stop: the undo's "old" counts from it
        sa.Column("next_attempt_at", instant),
        sa.Column("claim_until", instant),
        sa.Column("claimed_by", sa.String(32)),
        _number("generation"),
        _number("attempts"),
        sa.Column("last_error", sa.String(64)),  # an exception's type name only
        *(_number(name) for name in RUN_COUNTS),
        sa.Column("undo_group", sa.Integer),
        sa.Column("undo_cursor", sa.Integer),
        sa.Column("today", sa.Date),  # the person's date, frozen at plan
        sa.Column("zone", sa.String(64)),  # the person's time zone, frozen at plan
        sa.Column("preview", sa.Text),  # the bound preview, as JSON
        *_rules(RUN_RULES),
        sa.PrimaryKeyConstraint("user_id", "batch_id"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"),
        sa.Index("ix_import_run_due", "state", "next_attempt_at"),  # the runner's, across every account
        sa.Index("ix_import_run_account", "user_id", "accepted_at"))
    rows = sa.Table("import_rows", metadata,
        owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("chunk", sa.Integer, nullable=False),
        sa.Column("rows", sa.Integer, nullable=False, quote=True),
        sa.Column("payload", sa.Text, nullable=False),  # base64 of the zlib of the JSON list of rows, file order
        *_rules(ROWS_RULES),
        sa.PrimaryKeyConstraint("user_id", "batch_id", "chunk"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_batch.user_id", "import_batch.id"],
                                ondelete="CASCADE"))
    part = sa.Table("import_part", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(16)),
        sa.Column("entries", sa.Integer, nullable=False),
        sa.Column("sets", sa.Integer, nullable=False),
        sa.Column("from_date", sa.Date, nullable=False),
        sa.Column("to_date", sa.Date, nullable=False),
        sa.Column("payload", sa.Text, nullable=False),  # the part's frozen units, as JSON
        _number("attempts"),
        sa.Column("done_at", instant),
        sa.Column("settles_at", instant),  # a review part's end: kept as the person's entries then
        *_rules(PART_RULES),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_run.user_id", "import_run.batch_id"],
                                ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "batch_id", "number"),
        sa.Index("ix_import_part_batch", "user_id", "batch_id", "state"),
        sa.Index("ix_import_part_settles", "state", "settles_at"))  # the settle step's, across every account
    reserved = sa.Table("import_run_exercise", metadata,
        owner(),
        sa.Column("batch_id", sa.Integer, nullable=False),
        sa.Column("exercise_id", sa.Integer, sa.ForeignKey("exercise.id"), nullable=False),  # no ON DELETE action
        sa.Column("revision", sa.Integer, nullable=False),  # the exercise's revision the plan read
        sa.PrimaryKeyConstraint("user_id", "batch_id", "exercise_id"),
        sa.ForeignKeyConstraint(["user_id", "batch_id"], ["import_run.user_id", "import_run.batch_id"],
                                ondelete="CASCADE"),
        sa.Index("ix_import_run_exercise_exercise", "user_id", "exercise_id"))
    return run, rows, part, reserved

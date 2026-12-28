"""Eighteenth: the notebook (migrations/notebook_v1.py). memory_note says what a note is about in about, a list of names,
and how long it holds in lasts; kind takes limit, aim, trying, fact or none; and exercise, family, body_region and subject go
with their three indexes. person_order is new and empty. activity_climb's attempts may be null.
call_log gains app, the name of the app that made a call: null on every row before it, and gone with the way down.

The upgrade reads every note and writes it in the new form (notebook_v1.fold), a note taken off among them. A kept version
is left as it was kept: memory.py folds it when it is read. A preference becomes a fact, and so stays one on the way back.

The downgrade writes each note, and each version kept since, as it was held before (notebook_v1.unfold). It refuses, before
any change, with counts and no text, while a note or a version is something that form cannot hold, person_order has a row, or
a climb or a version of one has no tries. A passing note on something had a last day then, so it comes back with its
fourteenth.

On SQLite memory_note is rebuilt by batch and activity_climb from its own words (_need_attempts), with foreign keys off
(migrations/env.py); with them on, the rebuild would delete every kept version of every note. On PostgreSQL, ALTER TABLE
makes each change. Never as offline SQL: that cannot read
a note. Old code refuses this revision (weight_store.REVISION).

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
import json
from collections import Counter
from datetime import date

from alembic import op
import sqlalchemy as sa
from migrations import memory_v1, notebook_v1

revision = "0040"
down_revision = "0039"

BATCH = 1000  # the rows read at a time
OLD_RULES = {"kind": memory_v1._one_of("kind", memory_v1.KINDS), "subject": memory_v1._one_of("subject", memory_v1.SUBJECTS)}
OLD_TYPES = {"exercise": sa.String(64), "family": sa.String(64), "body_region": sa.String(16), "subject": sa.String(8)}
DAYS = ("effective_on", "until")
SHARED = ("kind", *DAYS)  # what of a note both forms hold and fold or unfold reads


def _note(*names):
    return sa.table("memory_note", sa.column("id", sa.Integer), *(
        sa.column(name, sa.Date if name in DAYS else sa.String) for name in names))


versions = sa.table("memory_revision", sa.column("id", sa.Integer), sa.column("snapshot", sa.Text))


def _order():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    return notebook_v1.order(metadata)


def upgrade():
    if op.get_context().as_sql:  # offline SQL cannot read a note
        raise RuntimeError("Upgrade the notes on a connection, never as offline SQL.")
    for name in notebook_v1.OLD_INDEXES:
        op.drop_index(op.f(name), table_name="memory_note")
    with op.batch_alter_table("memory_note") as batch:
        for name in OLD_RULES:
            batch.drop_constraint(op.f(f"ck_memory_note_{name}"), type_="check")
        batch.add_column(sa.Column("about", sa.Text))
        batch.add_column(sa.Column("lasts", sa.String(16)))
    _rewrite(_note(*SHARED, *notebook_v1.OLD_COLUMNS), _note("kind", "until", "about", "lasts"), notebook_v1.fold)
    with op.batch_alter_table("memory_note") as batch:
        for name in notebook_v1.OLD_COLUMNS:
            batch.drop_column(name)
        batch.alter_column("about", existing_type=sa.Text, nullable=False)
        batch.alter_column("lasts", existing_type=sa.String(16), nullable=False)
        for name, condition in notebook_v1.note_rules().items():
            batch.create_check_constraint(op.f(f"ck_memory_note_{name}"), condition)
    table = _order()
    op.execute(sa.schema.CreateTable(table))
    for index in table.indexes:
        op.execute(sa.schema.CreateIndex(index))
    _need_attempts(False)
    op.add_column("call_log", sa.Column("app", sa.String(notebook_v1.APP_MOST)))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a note would be lost
        raise RuntimeError("Downgrade the notes on a connection, never as offline SQL.")
    bind = op.get_bind()
    held = [f"{count} {what}" for what, count in _in_the_way(bind) if count]
    if held:
        raise RuntimeError("Cannot downgrade: something would be lost. Found " + "; ".join(held) + ". Nothing was changed.")
    op.drop_column("call_log", "app")
    _need_attempts(True)
    op.drop_table("person_order")
    with op.batch_alter_table("memory_note") as batch:
        for name in notebook_v1.note_rules():
            batch.drop_constraint(op.f(f"ck_memory_note_{name}"), type_="check")
        for name, kind in OLD_TYPES.items():
            batch.add_column(sa.Column(name, kind))
    _rewrite(_note(*SHARED, "about", "lasts"), _note("kind", "until", *notebook_v1.OLD_COLUMNS), notebook_v1.unfold)
    for row in _batches(bind, versions):
        before = json.loads(row.snapshot)
        if "about" in before:
            bind.execute(sa.update(versions).where(versions.c.id == row.id).values(
                snapshot=json.dumps(notebook_v1.unfold(before), ensure_ascii=False)))
    with op.batch_alter_table("memory_note") as batch:
        for name in ("about", "lasts"):
            batch.drop_column(name)
        for name, condition in OLD_RULES.items():
            batch.create_check_constraint(op.f(f"ck_memory_note_{name}"), condition)
    for name, columns in notebook_v1.OLD_INDEXES.items():
        op.create_index(op.f(name), "memory_note", list(columns))


def _need_attempts(needed: bool) -> None:
    """activity_climb's attempts, with or without NOT NULL. SQLite cannot alter it: the table is made again from the words it
    was made with, those of attempts alone changed, so that every rule stays where it was written. A batch would move the
    rule of details to the end of the table, and then 0037 could not drop details on its way down."""
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column("activity_climb", "attempts", existing_type=sa.Integer, nullable=not needed)
        return
    [made] = bind.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'activity_climb'").scalars()
    others = bind.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type <> 'table' AND tbl_name = 'activity_climb' "
                                  "AND sql IS NOT NULL ORDER BY name").scalars().all()
    words = ("attempts INTEGER,", "attempts INTEGER NOT NULL,")
    before, after = words if needed else reversed(words)
    if made.count(before) != 1:
        raise RuntimeError("activity_climb is not as 0025 and the steps since made it. Nothing was changed.")
    bind.exec_driver_sql("CREATE TABLE activity_climb_new " + made[made.index("("):].replace(before, after))
    bind.exec_driver_sql("INSERT INTO activity_climb_new SELECT * FROM activity_climb")
    bind.exec_driver_sql("DROP TABLE activity_climb")
    bind.exec_driver_sql("ALTER TABLE activity_climb_new RENAME TO activity_climb")
    for other in others:
        bind.exec_driver_sql(other)


def _batches(bind, table, *where):
    """Every row of a table by its id, BATCH at a time, each batch read whole before a row of it is changed."""
    last = 0
    while rows := bind.execute(sa.select(table).where(table.c.id > last, *where).order_by(table.c.id).limit(BATCH)).all():
        yield from rows
        last = rows[-1].id


def _held(row) -> dict:
    """A row's fields as a kept version holds them: a day as its text."""
    return {name: value.isoformat() if name in DAYS and value is not None else value for name, value in row._mapping.items()}


def _rewrite(read, write, form) -> None:
    """Every note's fields by form(its fields as held), into the columns of write."""
    bind = op.get_bind()
    for row in _batches(bind, read):
        new = form(_held(row))
        values = {c.name: new[c.name] for c in write.c if c.name != "id"}
        if values["until"] is not None:
            values["until"] = date.fromisoformat(values["until"])
        bind.execute(sa.update(write).where(write.c.id == row.id).values(values))


def _in_the_way(bind):
    """(what, how many) of each thing the older form cannot hold."""
    def climb_untried(text):
        return "attempts" in (before := json.loads(text)) and before["attempts"] is None

    found = Counter()
    for row in _batches(bind, _note(*SHARED, "about", "lasts")):
        found.update(f"rows of memory_note {why}" for why in notebook_v1.barred(_held(row)))
    for row in _batches(bind, versions):
        found.update(f"rows of memory_revision {why}" for why in notebook_v1.barred(json.loads(row.snapshot)))
    kept = sa.table("fitness_revision", sa.column("id", sa.Integer), sa.column("kind", sa.String), sa.column("before", sa.Text))
    found["rows of fitness_revision, of a climb, with no tries"] = sum(
        climb_untried(row.before) for row in _batches(bind, kept, kept.c.kind == "climb"))
    for table, what, *where in (("person_order", "rows of person_order"),
                                ("activity_climb", "rows of activity_climb with no tries", sa.column("attempts").is_(None))):
        found[what] = bind.scalar(sa.select(sa.func.count()).select_from(sa.table(table)).where(*where))
    return found.items()

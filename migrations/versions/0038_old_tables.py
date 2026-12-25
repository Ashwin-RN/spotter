"""Sixteenth: the 16 tables of before the move go (migrations/old_v1.py), with the locks the move put on 15 of them. The site
moved to the new stores on 2026-12-24 and nothing writes them since.

It counts before it drops. A row of an old table has its row in the new store when the two have the same number and the same
owner: a kind's numbers go on from its old table's (fitness_writer.last_id), so a new entry never has an old one's. A set goes by
its session, its exercise and its number, a version by its entry and the moment it was kept, a permission by its owner; the
pilot's records had no number the new store could keep, so any row of theirs is without one (SAME). A row of an account whose
delete has begun does not count: it goes with the account. One row without its own stops the upgrade with each table and its
count, and no text, and nothing is changed. So does a table that stays and points at one that goes, asked of the
database's own catalogue. A copy of a database that has such rows is what holds them: take it, or leave the database at 0037.

A database that never moved and holds no entry, a new one above all, needs no move: each kind with no counter in fitness_writer
gets one, under the name OWN, after the highest number its old table is known to have given.

PostgreSQL takes user, exercise, fitness_writer and the 16 with ACCESS EXCLUSIVE at once, before the count (a dropped foreign key
needs that lock on the table it points at), waits for them no longer than any lock (app/db.py) and holds them to the commit.
SQLite does all of it in one transaction. Never as offline SQL: that cannot count.

The downgrade makes the 16 tables again, EMPTY, as they stood at 0037, and locks those of every kind that has a counter. The
rows come back from a backup alone. From a database with no account in it, a new one, each counter this revision made goes too
unless it has given a number, so that it comes down as it came.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision, and code before this revision reads the old tables. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.old_v1 import LOCKS, tables

revision = "0038"
down_revision = "0037"

OWN = "0038"  # the writer's name on a counter this revision made
ID = {"id": "id", "user_id": "user_id"}
MOMENT = {"user_id": "user_id", "entry_id": "entry_id"}
# {old table: ((the new table, {its column: the old table's that is the same}, the kind of the old rows it is asked for), ...)}
SAME = {
    "bodyweight": (("weight_reading", ID, None),),
    "measurement": (("measurement_event", ID, None),),
    "lift_session": (("activity_session", ID, None),),
    "lift_set": (("activity_set", {name: name for name in ("session_id", "exercise_id", "set_number")}, None),),
    "cardio_entry": (("activity_cardio", ID, None),),
    "context_climb": (("activity_climb", ID, None),),
    "saved_food": (("food_saved", ID, None),),
    "food_entry": (("food_log", ID, None),),
    "goal": (("plan_goal", ID, None),),
    "routine": (("plan_routine", ID, None),),
    "program": (("plan_program", ID, None),),
    "athlete_context_record": (),
    "athlete_context_version": (),
    "athlete_context_receipt": (),
    "athlete_context_permission": (("memory_choice", {"user_id": "user_id"}, None),),
    "entry_version": (("weight_revision", {**MOMENT, "at": "created_at"}, "bodyweight"),
                      ("measurement_revision", {**MOMENT, "at": "created_at"}, "measurement"),
                      ("fitness_revision", {**MOMENT, "kind": "kind", "created_at": "created_at"}, None)),
}
counters = sa.table("fitness_writer", *(sa.column(name) for name in ("kind", "generation", "writer", "last_id")))


def definitions():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    for name in ("user", "exercise"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    return tables(metadata, sa.DateTime(timezone=True))


def upgrade():
    if op.get_context().as_sql:  # offline SQL cannot count what it is about to drop
        raise RuntimeError("Drop the old tables on a connection, never as offline SQL.")
    bind, old = op.get_bind(), definitions()
    _alone(bind, *(table.name for table in old))
    found = [(table.name, _without(bind, table)) for table in old]
    if any(count for _, count in found):
        said = "; ".join(f"{count} of {name}, not in {_where(name)}" for name, count in found if count)
        raise RuntimeError(f"Cannot drop the old tables: rows of them are not in the new stores. Found {said}. "
                           "Nothing was changed.")
    pointing = _pointing(bind, {table.name for table in old})
    if pointing:
        raise RuntimeError(f"Cannot drop the old tables: {', '.join(pointing)} would point at nothing. Nothing was changed.")
    _count_on(bind, {table.name: table for table in old})
    for table in reversed(old):
        op.drop_table(table.name)  # its triggers, indexes and its own sequence go with it
    if _server(bind):
        for name in _locks():
            op.execute(f"DROP FUNCTION IF EXISTS retired_{name}()")


def downgrade():
    """The 16 tables again, empty and locked as the move left them. The rows come back from a backup alone."""
    if op.get_context().as_sql:  # offline SQL cannot ask which kinds have moved
        raise RuntimeError("Make the old tables again on a connection, never as offline SQL.")
    bind = op.get_bind()
    _alone(bind)
    for table in definitions():
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))
    new = not bind.scalar(sa.select(sa.func.count()).select_from(sa.table("user")))
    for row in bind.execute(sa.select(counters)).all():
        if new and row.writer == OWN and not max(row.last_id, _reached(bind, f"fitness_id_{row.kind}")):
            bind.execute(sa.delete(counters).where(counters.c.kind == row.kind))
        else:
            for table, called in LOCKS[row.kind].items():
                _lock(table, called)


# ---------------------------------------------------------------- the count

def _alone(bind, *names) -> None:
    """Nothing else reads or writes these from here to the end of the transaction."""
    if _server(bind):
        op.execute(f"LOCK TABLE {', '.join(('"user"', 'exercise', 'fitness_writer', *names))} IN ACCESS EXCLUSIVE MODE")
    else:
        op.execute("BEGIN IMMEDIATE")  # the driver begins none for a change of the schema


def _without(bind, table) -> int:
    """How many rows of an old table have no row in the new stores (SAME), but for those of an account being deleted."""
    owners = sa.table("user", sa.column("id"), sa.column("delete_started_at"))
    asked = sa.select(sa.func.count()).select_from(table)
    owner = table.c.get("user_id")
    if owner is None:  # a set is its session's
        [key] = [key for key in table.foreign_keys if key.column.table.name == "lift_session"]
        asked, owner = asked.join(key.column.table, key.column == key.parent), key.column.table.c.user_id
    asked = asked.join(owners, owners.c.id == owner).where(owners.c.delete_started_at.is_(None))
    for name, same, kind in SAME[table.name]:
        new = sa.table(name, *(sa.column(column) for column in same))
        asked = asked.where(~sa.exists().where(*(new.c[column] == table.c[was] for column, was in same.items()),
                                               *([table.c.kind == kind] if kind else [])))
    return bind.scalar(asked)


def _where(name) -> str:
    return " or ".join(new for new, _, _ in SAME[name]) or "any table"


def _pointing(bind, going) -> list[str]:
    """The tables that stay and have a foreign key to one that goes, from the database's own catalogue."""
    keys = sa.inspect(bind).get_multi_foreign_keys()
    return sorted({f"{table} to {key['referred_table']}" for (_, table), found in keys.items() for key in found
                   if table not in going and key["referred_table"] in going})


# ---------------------------------------------------------------- the counters

def _count_on(bind, old) -> None:
    """A counter for each kind that has none, after every number its old table is known to have given."""
    held = set(bind.scalars(sa.select(counters.c.kind)))
    for kind, (name, *_) in LOCKS.items():
        if kind in held:
            continue
        ids = old[name].c.id
        given = 0  # the pilot's notes had no numbers
        if isinstance(ids.type, sa.Integer):
            given = max(bind.scalar(sa.select(sa.func.max(ids))) or 0, _reached(bind, f"{name}_id_seq"))
        given = max(given, _reached(bind, f"fitness_id_{kind}"))
        bind.execute(sa.insert(counters).values(kind=kind, generation=1, writer=OWN, last_id=given))
        if given and _server(bind):
            op.execute(f"ALTER SEQUENCE fitness_id_{kind} RESTART WITH {given + 1}")


def _reached(bind, sequence) -> int:
    """PostgreSQL: the last number a sequence gave, 0 for none. SQLite has no sequences."""
    if not _server(bind):
        return 0
    last, called = bind.exec_driver_sql(f"SELECT last_value, is_called FROM {sequence}").one()
    return last if called else last - 1


# ---------------------------------------------------------------- the locks of the move

def _server(bind) -> bool:
    return bind.dialect.name == "postgresql"


def _locks() -> list[str]:
    return [called for locked in LOCKS.values() for called in locked.values()]


def _lock(table, called) -> None:
    """The table takes no insert and no update, as the move left it."""
    if not _server(op.get_bind()):
        for operation in ("INSERT", "UPDATE"):
            op.execute(f"CREATE TRIGGER retired_{called}_{operation} BEFORE {operation} ON {table} "
                       f"BEGIN SELECT RAISE(ABORT, 'retired {called} writer'); END")
        return
    op.execute(f"""CREATE FUNCTION retired_{called}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'retired {called} writer'; END $$""")
    op.execute(f"CREATE TRIGGER retired_{called} BEFORE INSERT OR UPDATE ON {table} "
               f"FOR EACH ROW EXECUTE FUNCTION retired_{called}()")

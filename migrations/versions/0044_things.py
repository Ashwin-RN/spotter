"""Twenty-first: a place for what a person takes and for what a food or a pill holds (migrations/things_v1.py). thing, thing_name and
amount are new and empty. day_fact takes the shape tally and gains thing_id, plan_goal gains thing_id, and exercise what a person's
own exercise works: each empty for every row there is. Nothing a person logged is read or changed.

exercise takes 3 plain added columns on both databases. plan_goal and day_fact take a column, one rule in the place of another, and
new ones: on PostgreSQL by ALTER TABLE, with no row rewritten, and on SQLite the table is made again from its own words
(_made_again).

The downgrade refuses, before any change, with counts and no names, while anything of this step is held, live or deleted, or in a
kept version: the older code has no place for it.

Stop every process first, for the upgrade and for the downgrade: a connection admitted before skips the check of the
revision. Never edit this file once it has run on the host."""
import json

from alembic import op
import sqlalchemy as sa
from migrations.things_v1 import MUSCLES, OPEN_INDEX, RULES, TALLY, amount_table, muscle_columns, open_index, thing_column, thing_tables

revision = "0044"
down_revision = "0043"

BATCH = 1000  # the versions read at a time
NEW_KINDS = (TALLY, "thing")  # a version's kind is its entry's
NEW_KEYS = ("amounts", "thing_id", *MUSCLES)  # what a version of an older kind may hold since
KEY = "fk_{}_user_id_thing"
OWNED = "uq_day_fact_user_id_id"  # an amount points at a tally and its owner


def _metadata():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    for name in ("user", "food_log", "food_saved", "day_fact"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("user_id", sa.Integer))
    return metadata


def _create(*tables):
    for table in tables:
        op.execute(sa.schema.CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name):
            op.execute(sa.schema.CreateIndex(index))


def _on_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade():
    metadata, instant = _metadata(), sa.DateTime(timezone=True)
    _create(*thing_tables(metadata, instant))
    for table in RULES:
        op.add_column(table, thing_column())
        _rules(table)
    goals = sa.Table("plan_goal", metadata, *(sa.Column(name, sa.Integer) for name in ("user_id", "thing_id", "direction")))
    op.execute(sa.schema.CreateIndex(open_index(goals)))
    _create(amount_table(metadata, instant))
    for column in muscle_columns():
        op.add_column("exercise", column)


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a thing would be lost
        raise RuntimeError("Downgrade what a person takes on a connection, never as offline SQL.")
    held = [f"{count} {what}" for count, what in _in_the_way(op.get_bind()) if count]
    if held:
        raise RuntimeError("Cannot downgrade: the older code has no place for it. Found " + "; ".join(held) + ". Nothing was changed.")
    for name in reversed(MUSCLES):
        op.drop_column("exercise", name)
    op.drop_table("amount")
    op.drop_index(OPEN_INDEX, "plan_goal")
    for table in reversed(RULES):
        _rules(table, back=True)
        op.drop_column(table, "thing_id")
    op.drop_table("thing_name")
    op.drop_table("thing")


def _rules(table: str, back: bool = False) -> None:
    """The rules and the keys of plan_goal or day_fact as this step has them, or as they were before it."""
    changed, new = RULES[table]
    keyed = table == "day_fact"
    if _on_sqlite():
        named = lambda name, words: f"CONSTRAINT ck_{table}_{name} CHECK ({words})"  # noqa: E731
        beside = [named(name, words) for name, words in new.items()]
        beside += [f"CONSTRAINT {OWNED} UNIQUE (user_id, id)"] if keyed else []
        beside += [f"CONSTRAINT {KEY.format(table)} FOREIGN KEY(user_id, thing_id) REFERENCES thing (user_id, id) "
                   "DEFERRABLE INITIALLY DEFERRED"]
        [(name, (was, now))] = changed.items()
        pair = named(name, was), ", ".join((named(name, now), *beside))
        return _made_again(table, *(reversed(pair) if back else pair))
    for name, (was, now) in changed.items():
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, was if back else now)
    if back:
        op.drop_constraint(op.f(KEY.format(table)), table, type_="foreignkey")
        for name in new:
            op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        if keyed:
            op.drop_constraint(op.f(OWNED), table, type_="unique")
        return None
    for name, words in new.items():
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, words)
    if keyed:
        op.create_unique_constraint(op.f(OWNED), table, ["user_id", "id"])
    op.create_foreign_key(op.f(KEY.format(table)), table, "thing", ["user_id", "thing_id"], ["user_id", "id"],
                          deferrable=True, initially="DEFERRED")
    return None


def _made_again(table: str, before: str, after: str) -> None:
    """SQLite cannot alter a rule: the table is made again from the words it was made with, before alone changed to after, so that
    every other rule stays where it was written. A batch would move the rule of details to the end of plan_goal, and then 0037 could
    not drop details on its way down (0040)."""
    bind = op.get_bind()
    [made] = bind.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).scalars()
    others = bind.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type <> 'table' AND tbl_name = ? AND sql IS NOT NULL "
                                  "ORDER BY name", (table,)).scalars().all()
    if made.count(before) != 1:
        raise RuntimeError(f"{table} is not as the steps before made it. Nothing was changed.")
    bind.exec_driver_sql(f"CREATE TABLE {table}_new " + made[made.index("("):].replace(before, after))
    bind.exec_driver_sql(f"INSERT INTO {table}_new SELECT * FROM {table}")
    bind.exec_driver_sql(f"DROP TABLE {table}")
    bind.exec_driver_sql(f"ALTER TABLE {table}_new RENAME TO {table}")
    for other in others:
        bind.exec_driver_sql(other)


def _in_the_way(bind):
    """(how many, what) of each thing the older code has no place for."""
    count = lambda table, *where: bind.scalar(sa.select(sa.func.count()).select_from(sa.table(table)).where(*where))  # noqa: E731
    for table in ("thing", "thing_name", "amount"):
        yield count(table), f"rows of {table}"
    yield count("day_fact", sa.column("shape") == TALLY), "rows of day_fact, a thing taken"
    yield count("plan_goal", sa.column("thing_id").is_not(None)), "rows of plan_goal, a target on a thing"
    yield count("exercise", sa.column("muscle_source").is_not(None)), "rows of exercise with muscles"
    kept = bind.execute(sa.select(sa.column("kind"), sa.column("before")).select_from(sa.table("fitness_revision"))
                        .execution_options(yield_per=BATCH))  # on the query, never on bind (0035)
    yield sum(1 for kind, before in kept if kind in NEW_KINDS or any(map(json.loads(before).get, NEW_KEYS))), (
        "kept versions with any of these")

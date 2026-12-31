"""Frozen tables and columns, used by 0044 and the mappings of the stores: what a person takes or follows (thing), the names it goes
by (thing_name), and how much of one a food or a thing that is taken holds (amount). day_fact gains the shape tally, one time a
thing was taken, and thing_id, which thing. plan_goal gains thing_id, for a target on a thing, and exercise what a person's own
exercise works.

Every link holds the owner beside the id, so no row points at another person's. Each function gives one definition to the migration
and the mapping. Never edit this file once 0044 has run on the host."""
import sqlalchemy as sa

from migrations.activity_v1 import owner

SORTS = ("substance", "own")  # what a food or a pill holds, or a thing the person takes or does
FOLLOWED = ("no", "taken", "all")  # not added up unasked, added up from what is taken, or from food too
SOURCES = ("said", "label", "web", "estimate", "none")  # none: how much is not known, and value is empty
MOST = 1_000_000_000_000_000  # of an amount, and of a target on a thing
TALLY = "tally"
WORDS = 200
# What can hold an amount: its table, and the column of amount that names its row.
HOLDERS = {"food_log": "food_log_id", "food_saved": "food_saved_id", "day_fact": "day_fact_id", "thing": "holder_id"}
MUSCLES = ("primary_muscles", "secondary_muscles", "muscle_source")

OPEN = "status = 'open' AND thing_id IS NOT NULL"
OPEN_INDEX = "uq_plan_goal_thing_open"
# The rules of the two older tables that point at a thing: {table: ({the rule that changes: (as it was, as it is)}, {a new rule: its
# words})}.
RULES = {
    "plan_goal": (
        {"target_value": ("target_value >= 0 AND target_value <= 1000000",
                          f"target_value >= 0 AND target_value <= CASE WHEN thing_id IS NULL THEN 1000000 ELSE {MOST} END")},
        {"thing": "thing_id IS NULL OR kind = 'amount'"}),
    "day_fact": (
        {"shape": ("shape IN ('day', 'event', 'number')", "shape IN ('day', 'event', 'number', 'tally')")},
        {"thing": "(shape = 'tally') = (thing_id IS NOT NULL) AND (shape <> 'tally' OR (value IS NOT NULL AND value >= 0))"}),
}
MUSCLE_RULE = ("(primary_muscles IS NULL AND secondary_muscles IS NULL AND muscle_source IS NULL) OR (user_id IS NOT NULL AND "
               "primary_muscles IS NOT NULL AND muscle_source IS NOT NULL AND muscle_source IN ('said', 'estimate'))")


def _in(column: str, words) -> str:
    return f"{column} IN ({', '.join(repr(word) for word in words)})"


def _own(column: str, table: str) -> sa.ForeignKeyConstraint:
    """A link to a row of the same person's."""
    return sa.ForeignKeyConstraint(["user_id", column], [f"{table}.user_id", f"{table}.id"], deferrable=True, initially="DEFERRED")


def _number(column: str, low: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(f"{column} {low} 0 AND {column} <= {MOST}", name=column)


def thing_tables(metadata, instant):
    """(thing, thing_name)."""
    thing = sa.Table("thing", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("sort", sa.String(16), nullable=False),
        sa.Column("name", sa.String(WORDS), nullable=False),
        sa.Column("unit", sa.String(WORDS)),  # the person's own word for one, or what an amount of a substance is in
        sa.Column("followed", sa.String(8), nullable=False),
        sa.Column("same_as", sa.Integer),  # the thing it was joined to
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.UniqueConstraint("user_id", "id"),
        _own("same_as", "thing"),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint(_in("sort", SORTS), name="sort"),
        sa.CheckConstraint(_in("followed", FOLLOWED), name="followed"),
        sa.CheckConstraint("same_as <> id", name="same_as"))
    # The thing's own name is a row here too, so there is one place to look a name up.
    name = sa.Table("thing_name", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("thing_id", sa.Integer, nullable=False),
        sa.Column("sort", sa.String(16), nullable=False),
        sa.Column("name", sa.String(WORDS), nullable=False),
        sa.Column("name_key", sa.String(3 * WORDS), nullable=False),  # a letter folds to 3 at most
        sa.Column("created_at", instant, nullable=False),
        sa.UniqueConstraint("user_id", "sort", "name_key"),
        _own("thing_id", "thing"),
        sa.CheckConstraint(_in("sort", SORTS), name="sort"),
        sa.Index("ix_thing_name_thing", "user_id", "thing_id"))
    return thing, name


def amount_table(metadata, instant):
    """One row a thing on each holder. value is for the whole of an entry, for 1 serving of a saved food and for 1 of a thing; the
    said ones are the figure as it was given."""
    links = tuple(HOLDERS.values())
    return sa.Table("amount", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("thing_id", sa.Integer, nullable=False),
        *(sa.Column(link, sa.Integer) for link in links),
        sa.Column("value", sa.Float),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("said_value", sa.Float),
        sa.Column("said_unit", sa.String(WORDS)),
        sa.Column("said_per", sa.Float),
        sa.Column("created_at", instant, nullable=False),
        _own("thing_id", "thing"),
        *(sa.ForeignKeyConstraint(["user_id", link], [f"{table}.user_id", f"{table}.id"], name=f"fk_amount_{link}",
                                  deferrable=True, initially="DEFERRED") for table, link in HOLDERS.items()),
        sa.CheckConstraint(" + ".join(f"CASE WHEN {link} IS NULL THEN 0 ELSE 1 END" for link in links) + " = 1", name="holder"),
        sa.CheckConstraint("holder_id <> thing_id", name="itself"),
        sa.CheckConstraint(_in("source", SOURCES), name="source"),
        sa.CheckConstraint("(source = 'none') = (value IS NULL)", name="known"),
        _number("value", ">="), _number("said_value", ">="), _number("said_per", ">"),
        *(sa.Index(f"uq_amount_{link}", "user_id", link, "thing_id", unique=True) for link in links),
        sa.Index("ix_amount_thing", "user_id", "thing_id"))


def thing_column() -> sa.Column:
    return sa.Column("thing_id", sa.Integer)


def open_index(goals) -> sa.Index:
    """1 open target a thing and side."""
    return sa.Index(OPEN_INDEX, goals.c.user_id, goals.c.thing_id, goals.c.direction, unique=True, sqlite_where=sa.text(OPEN),
                    postgresql_where=sa.text(OPEN))


def _extend(table) -> None:
    """A mapped table as 0044 leaves it: thing_id last, its rules, and the key to the thing. Before its class is made, so that the
    class has the column."""
    changed, new = RULES[table.name]
    table.append_column(thing_column())
    for rule in [c for c in table.constraints if c.name in {f"ck_{table.name}_{name}" for name in changed}]:
        table.constraints.remove(rule)
    for name, words in {**{name: now for name, (_, now) in changed.items()}, **new}.items():
        table.append_constraint(sa.CheckConstraint(words, name=name))
    table.append_constraint(_own("thing_id", "thing"))


def with_targets(goals) -> None:
    """The mapped plan_goal, whose row may be a target on a thing."""
    _extend(goals)
    open_index(goals)


def with_tallies(facts) -> None:
    """The mapped day_fact, whose row may be one time a thing was taken."""
    _extend(facts)
    facts.append_constraint(sa.UniqueConstraint("user_id", "id"))


def muscle_columns() -> list[sa.Column]:
    """What a person's own exercise works: two lists of names as JSON, and who said so. The rule is the last column's own, so both
    databases add the three as they stand."""
    first, second, source = MUSCLES
    return [sa.Column(first, sa.Text), sa.Column(second, sa.Text),
            sa.Column(source, sa.String(8), sa.CheckConstraint(MUSCLE_RULE, name="muscles"))]

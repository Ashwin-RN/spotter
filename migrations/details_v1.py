"""Frozen Phase 2 columns of the figures rebuild, used by 0037 and the mappings of the stores: the details a person gave
of a set, a workout, a cardio entry, a climb or a goal, as one short JSON text (app/details.py), null for none; the
request that kept a version of a weigh-in or a measurement, as entry_version and fitness_revision hold it; the moment and
the time zone an imported row was read in, and a digest of what it said beside its numbers, on its import_item, null for
an item from before; and an index of the entries
that name a USDA food, for the clean-up of the food cache.

Each function gives one definition to the migration and the mapping. Never edit this file once 0037 has run on the
host."""
import sqlalchemy as sa

TABLES = ("activity_session", "activity_set", "activity_cardio", "activity_climb", "plan_goal")  # those with details
HISTORIES = ("weight_revision", "measurement_revision")  # those that gain the request's id
ITEMS = "import_item"  # the one that gains the moment, the zone and the digest as imported


def details_column() -> sa.Column:
    # The rule is the column's own, so both databases add the two in one statement and drop them in one.
    return sa.Column("details", sa.Text, sa.CheckConstraint("length(details) BETWEEN 2 AND 4000", name="details"))


def request_column() -> sa.Column:
    return sa.Column("request_id", sa.String(16))


def imported_columns(instant=None) -> list:
    """What the file said of when a row was: its moment, null for a date alone, and the zone its date was read in. What an
    import wrote is known by these, whatever a person changes of the entry since. said: a SHA-256 of what its row said
    beside its numbers, null for nothing: the same offered again brings nothing, so what the person took out stays out once
    no kept version shows it. instant: the mapping's own type."""
    return [sa.Column("moment", instant or sa.DateTime(timezone=True)), sa.Column("zone", sa.String(64)),
            sa.Column("said", sa.String(64))]


def extend(*tables, instant=None) -> None:
    """Each mapped table with its new columns, last, as ALTER TABLE adds them."""
    for table in tables:
        for column in ([details_column()] if table.name in TABLES else [request_column()] if table.name in HISTORIES
                       else imported_columns(instant)):
            table.append_column(column)


def named_foods(food_log) -> sa.Index:
    """The entries of a USDA food by its id, whoever's they are. The others are not in it."""
    named = sa.text("usda_fdc_id IS NOT NULL")
    return sa.Index("ix_food_log_usda", food_log.c.usda_fdc_id, sqlite_where=named, postgresql_where=named)

"""Frozen Phase 2 columns of the figures rebuild, used by 0037 and the mappings of the stores: the details a person gave
of a set, a workout, a cardio entry, a climb or a goal, as one short JSON text (app/details.py), null for none; the
request that kept a version of a weigh-in or a measurement, as entry_version and fitness_revision hold it; and an index
of the entries that name a USDA food, for the clean-up of the food cache.

Each function gives one definition to the migration and the mapping. Never edit this file once 0037 has run on the
host."""
import sqlalchemy as sa

TABLES = ("activity_session", "activity_set", "activity_cardio", "activity_climb", "plan_goal")  # those with details
HISTORIES = ("weight_revision", "measurement_revision")  # those that gain the request's id


def details_column() -> sa.Column:
    # The rule is the column's own, so both databases add the two in one statement and drop them in one.
    return sa.Column("details", sa.Text, sa.CheckConstraint("length(details) BETWEEN 2 AND 4000", name="details"))


def request_column() -> sa.Column:
    return sa.Column("request_id", sa.String(16))


def extend(*tables) -> None:
    """Each mapped table with its new column, last, as ALTER TABLE adds it."""
    for table in tables:
        table.append_column(details_column() if table.name in TABLES else request_column())


def named_foods(food_log) -> sa.Index:
    """The entries of a USDA food by its id, whoever's they are. The others are not in it."""
    named = sa.text("usda_fdc_id IS NOT NULL")
    return sa.Index("ix_food_log_usda", food_log.c.usda_fdc_id, sqlite_where=named, postgresql_where=named)

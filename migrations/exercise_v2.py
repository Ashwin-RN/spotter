"""Frozen Stage 9 shapes, used by 0031: a person's own exercises on the exercise table, and the person's own names for
exercises.

An exercise row with no owner (user_id null) is on the shared list, as every row was before. A row with an owner is
that person's own exercise: what a set of it records, the one shared exercise it is a kind of (optional), whether the
person has hidden it (retired, the same flag a shared row leaves the list by), a revision and its two times. scope is
the owner's id, or 0 for a shared row, so an alias's key can hold account and exercise together: an alias reaches a
shared row or a row of its own account, never another person's. Shared names and keys are unique among shared rows,
a person's names and keys within the person. No other table changes."""
import sqlalchemy as sa
from migrations.activity_v1 import owner

RECORDS = ("reps", "time", "distance and time")  # what a set of a person's own lift records: weight and reps, time, or
# distance and time, in list_exercises' words
SHARED = "user_id IS NULL"
OWNED = "user_id IS NOT NULL"
NAME_LENGTH = 64  # the exercise table's name and key columns
WORDS_LENGTH = 80  # an alias as written: rules.NAME_MAX
WORDS_KEY_LENGTH = 255  # an alias as the matcher keys it


def _one_of(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def columns(instant) -> list:
    """The columns 0031 adds to exercise, each nullable but scope, whose default 0 marks every row there before as
    shared."""
    return [sa.Column("user_id", sa.Integer,
                      sa.ForeignKey("user.id", ondelete="CASCADE", name="fk_exercise_user_id_user")),
            sa.Column("scope", sa.Integer, nullable=False, server_default="0"),
            sa.Column("records", sa.String(24)),
            sa.Column("linked_id", sa.Integer, sa.ForeignKey("exercise.id", name="fk_exercise_linked_id_exercise")),
            sa.Column("revision", sa.Integer),
            sa.Column("created_at", instant),
            sa.Column("updated_at", instant)]


# The rules 0031 adds to exercise, by name (each ck_exercise_<name>).
RULES = {
    "owner": f"({SHARED} AND scope = 0) OR ({OWNED} AND scope = user_id)",
    "records": f"({SHARED} AND records IS NULL) OR ({OWNED} AND ((kind = 'lift' AND {_one_of('records', RECORDS)}) "
               "OR (kind = 'cardio' AND records IS NULL)))",
    "link": f"linked_id IS NULL OR ({OWNED} AND linked_id <> id)",
    "revision": f"({SHARED} AND revision IS NULL) OR ({OWNED} AND revision > 0 AND created_at IS NOT NULL "
                "AND updated_at IS NOT NULL)",
}
UQ_SCOPE = "uq_exercise_id_scope"  # (id, scope): what an alias's key points at
# The partial uniques that stand in for 0013's uq_exercise_name and uq_exercise_key: (name, columns, where).
UNIQUES = (("uq_exercise_shared_name", ("name",), SHARED),
           ("uq_exercise_shared_key", ("key",), SHARED),
           ("uq_exercise_own_name", ("user_id", "name"), OWNED),
           ("uq_exercise_own_key", ("user_id", "key"), OWNED))


def unique_indexes(table) -> list:
    """The four partial uniques on a table holding exercise's columns, for SQLite and Postgres both."""
    return [sa.Index(name, *(table.c[c] for c in cols), unique=True, sqlite_where=sa.text(where),
                     postgresql_where=sa.text(where)) for name, cols, where in UNIQUES]


def alias_table(metadata, instant):
    """exercise_alias: the person's own words for an exercise, matched before anything else (rules.find_exercise).
    words as the person wrote them; words_key as the matcher keys them (rules.name_key), one exercise a key a person.
    The exercise is shared (scope 0) or the person's own (scope the person's id): the key holds both."""
    return sa.Table("exercise_alias", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("words", sa.String(WORDS_LENGTH), nullable=False),
        sa.Column("words_key", sa.String(WORDS_KEY_LENGTH), nullable=False),
        sa.Column("exercise_id", sa.Integer, nullable=False),
        sa.Column("scope", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.CheckConstraint("scope = 0 OR scope = user_id", name="scope"),
        sa.CheckConstraint("length(words_key) >= 1 AND length(words) >= 1", name="words"),
        sa.CheckConstraint("revision > 0", name="revision"),
        sa.ForeignKeyConstraint(["exercise_id", "scope"], ["exercise.id", "exercise.scope"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "words_key"),
        sa.Index("ix_exercise_alias_exercise", "exercise_id"))

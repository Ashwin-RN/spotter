"""Ninth: a person's own exercises. exercise gains an owner (user_id, null for the shared list), scope (the owner's id,
or 0), what an owned lift records, its optional link to a shared exercise, a revision and two times, and four rules.
0013's uniques on name and key become partial ones: shared names and keys unique among shared rows, a person's within
the person. exercise_alias holds a person's own names for exercises. Every row there before is shared, as it was. A
schema upgrade never switches a writer, and nothing writes an owned row or an alias until every store has switched.

On SQLite, exercise is rebuilt by batch, with foreign keys off (migrations/env.py). On Postgres, ALTER TABLE makes each
change. Never edit this file once it has run on the host."""
from alembic import op
import sqlalchemy as sa
from migrations.exercise_v2 import RULES, UNIQUES, UQ_SCOPE, alias_table, columns

revision = "0031"
down_revision = "0030"

OLD_UNIQUES = {"uq_exercise_name": "name", "uq_exercise_key": "key"}  # 0001's and 0013's


def _alias():
    metadata = sa.MetaData(naming_convention=op.get_context().opts["target_metadata"].naming_convention)
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("exercise", metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("scope", sa.Integer))
    return alias_table(metadata, sa.DateTime(timezone=True))


def upgrade():
    with op.batch_alter_table("exercise") as batch:
        for name in OLD_UNIQUES:
            batch.drop_constraint(op.f(name), type_="unique")
        for column in columns(sa.DateTime(timezone=True)):
            batch.add_column(column)
        for name, condition in RULES.items():
            batch.create_check_constraint(op.f(f"ck_exercise_{name}"), condition)
        batch.create_unique_constraint(op.f(UQ_SCOPE), ["id", "scope"])
    for name, cols, where in UNIQUES:
        op.create_index(op.f(name), "exercise", list(cols), unique=True, sqlite_where=sa.text(where),
                        postgresql_where=sa.text(where))
    table = _alias()
    op.execute(sa.schema.CreateTable(table))
    for index in sorted(table.indexes, key=lambda item: item.name):
        op.execute(sa.schema.CreateIndex(index))


def downgrade():
    if op.get_context().as_sql:  # offline SQL cannot ask whether a person made an exercise
        raise RuntimeError("Downgrade a person's own exercises on a connection, never as offline SQL.")
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM exercise WHERE user_id IS NOT NULL")) or \
            bind.scalar(sa.text("SELECT count(*) FROM exercise_alias")):
        raise RuntimeError("Cannot downgrade while a person's own exercise or name is saved.")
    op.drop_table("exercise_alias")
    for name, _, _ in UNIQUES:
        op.drop_index(op.f(name), table_name="exercise")
    with op.batch_alter_table("exercise") as batch:
        batch.drop_constraint(op.f(UQ_SCOPE), type_="unique")
        for name in RULES:
            batch.drop_constraint(op.f(f"ck_exercise_{name}"), type_="check")
        for column in reversed(columns(sa.DateTime(timezone=True))):
            if column.foreign_keys:
                batch.drop_constraint(op.f(next(iter(column.foreign_keys)).name), type_="foreignkey")
            batch.drop_column(column.name)
        for name, column in OLD_UNIQUES.items():
            batch.create_unique_constraint(op.f(name), [column])

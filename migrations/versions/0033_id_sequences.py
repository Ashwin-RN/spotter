"""Eleventh: on PostgreSQL, one id sequence per switched kind, so a new entry no longer takes its id by updating its
kind's fitness_writer row in the writing transaction (an import held that row until it committed, and every other
account's write of that kind waited on it). No table or column changes; SQLite keeps fitness_writer.last_id as its
counter, and this revision does nothing there.

Each sequence is AS integer, 1 to 2147483647, NO CYCLE, CACHE 1, and starts at 1 + the highest of the kind's
fitness_writer.last_id and every id its table holds, read under an ACCESS EXCLUSIVE lock on fitness_writer: a writer
of the code before this revision allocates by updating that table, so none can take an id between the read and the
commit. A kind whose range is spent is refused. A kind that switches later is seeded by its activation
(app/weight_store.seed). Old code refuses this revision (its REVISIONS lack 0033), and new code on PostgreSQL refuses
the revisions before it (weight_store.verify): old and new code must never write at once.

The downgrade, under the same lock, sets each kind's last_id to the highest of its old value, every id its table holds
and the last value its sequence gave, then drops the sequences."""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"

LIMIT = 2_147_483_647
# Each kind and the table its ids name: app/weight_store.TABLES, frozen here.
KINDS = (("bodyweight", "weight_reading"), ("measurement", "measurement_event"), ("lift_session", "activity_session"),
         ("cardio_entry", "activity_cardio"), ("climb", "activity_climb"), ("saved_food", "food_saved"),
         ("food_entry", "food_log"), ("goal", "plan_goal"), ("routine", "plan_routine"), ("program", "plan_program"),
         ("note", "memory_note"))


def _top(kind: str, table: str) -> str:
    """The highest id of a kind given out so far, as SQL: its counter and its table, 0 with neither."""
    return (f"GREATEST(COALESCE((SELECT last_id FROM fitness_writer WHERE kind = '{kind}'), 0), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 0))")


def upgrade():
    context = op.get_context()
    if context.dialect.name != "postgresql":
        return
    op.execute("LOCK TABLE fitness_writer IN ACCESS EXCLUSIVE MODE")
    if not context.as_sql:
        bind = op.get_bind()
        spent = [kind for kind, table in KINDS if bind.scalar(sa.text(f"SELECT {_top(kind, table)}")) >= LIMIT]
        if spent:
            raise RuntimeError(f"The id range is spent for {', '.join(spent)}.")
    for kind, table in KINDS:
        op.execute(f"CREATE SEQUENCE fitness_id_{kind} AS integer MINVALUE 1 MAXVALUE {LIMIT} NO CYCLE CACHE 1")
        # Not called, so its first nextval gives this value; past the range setval itself refuses
        op.execute(f"SELECT setval('fitness_id_{kind}', {_top(kind, table)} + 1, false)")


def downgrade():
    context = op.get_context()
    if context.dialect.name != "postgresql":
        return
    if context.as_sql:  # offline SQL cannot read where each sequence stands
        raise RuntimeError("Downgrade the id sequences on a connection, never as offline SQL.")
    bind = op.get_bind()
    op.execute("LOCK TABLE fitness_writer IN ACCESS EXCLUSIVE MODE")
    for kind, table in KINDS:
        last, called = bind.execute(sa.text(f"SELECT last_value, is_called FROM fitness_id_{kind}")).one()
        given = last if called else last - 1
        bind.execute(sa.text(f"UPDATE fitness_writer SET last_id = GREATEST(last_id, :given, "
                             f"COALESCE((SELECT MAX(id) FROM {table}), 0)) WHERE kind = :kind"),
                     {"given": given, "kind": kind})
    for kind, _ in KINDS:
        op.execute(f"DROP SEQUENCE fitness_id_{kind}")

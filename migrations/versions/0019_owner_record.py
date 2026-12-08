"""The owner's record: a close and a note deleted beside a suspend and a lift, and a close with no owner on it.

Revision: 0019
Follows: 0018

Contract security-part-2.md, D35:
- owner_action: the rule ck_owner_action_action takes close (the close command) and del_note (the owner's delete of a
  feedback note) beside suspend and lift (models.OWNER_RECORDS); by_account_id may be empty, as the close command runs
  on the host with no signed-in owner.

No row changes on the way up. The downgrade first deletes the rows the old rule or the old column would refuse (a
close, a del_note, a row with no by_account_id), then puts the old rule and NOT NULL back: those rows are lost, and
every suspend and lift row stays as it was.

On SQLite owner_action is rebuilt by batch, carrying its key, rule and index. On Postgres, ALTER TABLE makes each
change.

Runs on SQLite and on Postgres. Never edit this file once it has run on the host.
"""

from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

OLD_RULE = "action IN ('suspend', 'lift')"  # models.OWNER_ACTIONS, the rule of 0017
NEW_RULE = "action IN ('suspend', 'lift', 'close', 'del_note')"  # models.OWNER_RECORDS


def upgrade() -> None:
    with op.batch_alter_table("owner_action") as batch:
        batch.drop_constraint(op.f("ck_owner_action_action"), type_="check")
        batch.create_check_constraint(op.f("ck_owner_action_action"), NEW_RULE)
        batch.alter_column("by_account_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """The rows 0018 could not hold go first; then the old rule and NOT NULL, the reverse of upgrade."""
    op.execute("DELETE FROM owner_action WHERE action NOT IN ('suspend', 'lift') OR by_account_id IS NULL")
    with op.batch_alter_table("owner_action") as batch:
        batch.alter_column("by_account_id", existing_type=sa.Integer(), nullable=False)
        batch.drop_constraint(op.f("ck_owner_action_action"), type_="check")
        batch.create_check_constraint(op.f("ck_owner_action_action"), OLD_RULE)

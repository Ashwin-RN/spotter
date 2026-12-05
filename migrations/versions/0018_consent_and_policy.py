"""Consent and policy: the record of each yes and take-back, and two times on user.

Revision: 0018
Follows: 0017

Contract consent-and-policy.md, K1:
- consent_event: one row a box a change: id, user_id (ON DELETE CASCADE), box (terms, health or assistant, the rule
  ck_consent_event_box), action (yes or take_back, the rule ck_consent_event_action), policy_version (the date of the
  pages the yes was given against), at (UTC), and an index on user_id. No IP address, no browser name.
- user: signed_out_at (the last Sign out) and delete_started_at (a delete begun and not yet finished), both nullable
  UTC times.

No yes is inserted for any account: every existing account starts with none (decision 7). The downgrade drops the
table, the index and the two columns, and every yes recorded since with them.

On SQLite the two columns are added in place; the downgrade rebuilds user by batch, with foreign keys off
(migrations/env.py), carrying every rule, key, unique and index it holds, ck_user_status among them. On Postgres, ALTER
TABLE makes each change.

Runs on SQLite and on Postgres. Never edit this file once it has run on the host.
"""

from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

WORD_LENGTH = 16  # box and action: "assistant" and "take_back" are 9 characters
BOX_RULE = "box IN ('terms', 'health', 'assistant')"  # models.CONSENT_BOXES
ACTION_RULE = "action IN ('yes', 'take_back')"  # models.CONSENT_ACTIONS
USER_COLUMNS = ("signed_out_at", "delete_started_at")


def upgrade() -> None:
    # The columns first: adding them takes the stronger lock on user, so the table's key to user, which takes a weaker
    # one, never holds user while the stronger is waited for behind a live write.
    with op.batch_alter_table("user") as batch:
        for column in USER_COLUMNS:
            batch.add_column(sa.Column(column, sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "consent_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("box", sa.String(WORD_LENGTH), nullable=False),
        sa.Column("action", sa.String(WORD_LENGTH), nullable=False),
        sa.Column("policy_version", sa.Date(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_consent_event"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], name="fk_consent_event_user_id_user", ondelete="CASCADE"),
        sa.CheckConstraint(BOX_RULE, name=op.f("ck_consent_event_box")),
        sa.CheckConstraint(ACTION_RULE, name=op.f("ck_consent_event_action")),
    )
    op.create_index(op.f("ix_consent_event_user_id"), "consent_event", ["user_id"])


def downgrade() -> None:
    """The exact reverse of upgrade: the index, the table, then the columns."""
    op.drop_index(op.f("ix_consent_event_user_id"), table_name="consent_event")
    op.drop_table("consent_event")
    with op.batch_alter_table("user") as batch:
        for column in reversed(USER_COLUMNS):
            batch.drop_column(column)

"""Where a delete is confirmed: one new column on user, delete_in_chat.

Revision: 0020
Follows: 0019

BACKLOG DELETE-LINK (the owner's go, 2026-12-15): a delete through the assistant is confirmed on a Spotter page by
default, and a Settings switch lets the person confirm in the chat instead. delete_in_chat is a Boolean, NOT NULL,
with the database default false, so every account that exists gets the page, as a new one does. No row is written.

The downgrade drops the column, with no table rebuild (SQLite drops a column in place). No other table changes.

Runs on SQLite and on Postgres. Never edit this file once it has run on the host.
"""

from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user", sa.Column("delete_in_chat", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("user", "delete_in_chat")

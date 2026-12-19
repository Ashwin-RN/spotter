"""Add athlete context, permissions, versions and write receipts."""
import sqlalchemy as sa
from alembic import op


revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def owner():
    return sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)


def upgrade():
    op.create_table("athlete_context_permission", owner(), sa.Column("retain", sa.Boolean(), nullable=False),
                    sa.Column("share", sa.Boolean(), nullable=False))
    op.create_table("athlete_context_record", owner(), sa.Column("id", sa.String(32), primary_key=True),
                    sa.Column("kind", sa.String(32)), sa.Column("scope", sa.String(160)), sa.Column("text", sa.Text()),
                    sa.Column("source_domain", sa.String(80)), sa.Column("expires_at", sa.DateTime(timezone=True)),
                    sa.Column("confirmed_at", sa.DateTime(timezone=True)),
                    sa.Column("revision", sa.Integer(), nullable=False))
    op.create_table("athlete_context_version", owner(), sa.Column("record_id", sa.String(32), primary_key=True),
                    sa.Column("revision", sa.Integer(), primary_key=True),
                    sa.Column("payload", sa.JSON(), nullable=False))
    op.create_table("athlete_context_receipt", owner(), sa.Column("operation", sa.String(12), primary_key=True),
                    sa.Column("key_hash", sa.String(64), primary_key=True), sa.Column("fingerprint", sa.String(64)),
                    sa.Column("record_id", sa.String(32), nullable=False),
                    sa.Column("revision", sa.Integer(), nullable=False))


def downgrade():
    for table in ("receipt", "version", "record", "permission"):
        op.drop_table(f"athlete_context_{table}")

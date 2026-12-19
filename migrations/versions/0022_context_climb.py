from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "context_climb",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("on_date", sa.Date(), nullable=False),
        sa.Column("scale", sa.String(32), nullable=False),
        sa.Column("grade", sa.String(24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.UniqueConstraint("user_id", "request_key"),
        sa.CheckConstraint("attempts BETWEEN 1 AND 1000", name="attempts_range"),
    )
    op.create_index("ix_context_climb_user_date", "context_climb", ["user_id", "on_date"])


def downgrade() -> None:
    op.drop_table("context_climb")

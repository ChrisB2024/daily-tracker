"""Add bounded authentication rate windows."""

import sqlalchemy as sa
from alembic import op

revision = "821a60c7217e"
down_revision = "79bd48c32a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_rate_windows",
        sa.Column("operation", sa.String(8), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("operation IN ('login', 'callback')", name="ck_auth_rate_operation"),
        sa.CheckConstraint("hits > 0", name="ck_auth_rate_hits"),
    )


def downgrade() -> None:
    op.drop_table("auth_rate_windows")

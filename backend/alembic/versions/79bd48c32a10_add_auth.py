"""Add OAuth attempts and revocable authentication sessions."""

import sqlalchemy as sa
from alembic import op

revision = "79bd48c32a10"
down_revision = "7e91a98edff9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_oauth_attempts",
        sa.Column("state_hash", sa.String(64), primary_key=True),
        sa.Column("browser_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(64), nullable=False),
        sa.Column("return_path", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_auth_oauth_attempts_expires_at", "auth_oauth_attempts", ["expires_at"])
    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("issuer", sa.String(128), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_table("auth_sessions")
    op.drop_table("auth_oauth_attempts")

"""add per-agent model provider credentials

Revision ID: 20261216_008
Revises: 20261216_007
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_008"
down_revision = "20261216_007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("model_provider", sa.String(length=30), nullable=False, server_default="platform"),
    )
    op.add_column("agents", sa.Column("model_api_key_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("agents", "model_api_key_encrypted")
    op.drop_column("agents", "model_provider")

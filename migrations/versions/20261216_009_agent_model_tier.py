"""add per-agent model reasoning tier

Revision ID: 20261216_009
Revises: 20261216_008
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_009"
down_revision = "20261216_008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("model_tier", sa.String(length=20), nullable=False, server_default="auto"),
    )


def downgrade() -> None:
    op.drop_column("agents", "model_tier")

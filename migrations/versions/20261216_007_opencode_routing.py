"""add per-agent OpenCode runtime configuration

Revision ID: 20261216_007
Revises: 20261216_006
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_007"
down_revision = "20261216_006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("coding_workspace", sa.String(length=1024), nullable=True))
    op.add_column("agents", sa.Column("opencode_base_url", sa.String(length=2048), nullable=True))
    op.create_index("ix_agents_opencode_base_url", "agents", ["opencode_base_url"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_agents_opencode_base_url", table_name="agents")
    op.drop_column("agents", "opencode_base_url")
    op.drop_column("agents", "coding_workspace")

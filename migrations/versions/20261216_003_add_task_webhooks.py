"""add task webhooks

Revision ID: 20261216_003
Revises: 20261216_002
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_003"
down_revision = "20261216_002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("webhook_url", sa.String(length=2048), nullable=True))
    op.add_column("tasks", sa.Column("webhook_secret", sa.String(length=128), nullable=True))


def downgrade() -> None:
    op.drop_column("tasks", "webhook_secret")
    op.drop_column("tasks", "webhook_url")

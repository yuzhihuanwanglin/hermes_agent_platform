"""add file assets

Revision ID: 20261216_004
Revises: 20261216_003
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_004"
down_revision = "20261216_003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "file_assets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_path", sa.String(length=1024), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_file_assets_tenant_id", "file_assets", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_file_assets_tenant_id", table_name="file_assets")
    op.drop_table("file_assets")

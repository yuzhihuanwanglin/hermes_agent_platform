"""charge a ledger row to the product the admission gate judged

Revision ID: 20261219_017
Revises: 20261219_016
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_017"
down_revision = "20261219_016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Same shape as ``product_id``: no foreign key, because the ledger is append-only and the
    # product a call was charged to may be deleted later without rewriting the accounting.
    op.add_column(
        "usage_events",
        sa.Column("charged_product_id", sa.String(length=36), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("usage_events", "charged_product_id")

"""create the usage_events ledger for marketplace metering

Revision ID: 20261219_013
Revises: 20261218_012
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_013"
down_revision = "20261218_012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "usage_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("product_id", sa.String(length=36), nullable=True),
        sa.Column("provider_name", sa.String(length=60), nullable=False, server_default=sa.text("''")),
        sa.Column("model_ref", sa.String(length=200), nullable=False, server_default=sa.text("''")),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("vendor_reported_usage", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("cost_minor_units", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_events")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_usage_events_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_usage_events_task_id_tasks"),
            ondelete="SET NULL",
        ),
    )
    op.create_index(op.f("ix_usage_events_task_id"), "usage_events", ["task_id"], unique=False)
    op.create_index(op.f("ix_usage_events_product_id"), "usage_events", ["product_id"], unique=False)
    op.create_index(
        "ix_usage_events_tenant_created",
        "usage_events",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_usage_events_product_created",
        "usage_events",
        ["product_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_usage_events_product_created", table_name="usage_events")
    op.drop_index("ix_usage_events_tenant_created", table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_product_id"), table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_task_id"), table_name="usage_events")
    op.drop_table("usage_events")

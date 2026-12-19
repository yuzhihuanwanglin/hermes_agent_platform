"""create the quota policy table: one ceiling per (tenant, product, period)

Revision ID: 20261219_016
Revises: 20261219_015
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_016"
down_revision = "20261219_015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quota_policies",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("period", sa.String(length=10), nullable=False, server_default=sa.text("'day'")),
        sa.Column("max_requests", sa.Integer(), nullable=True),
        sa.Column("max_total_tokens", sa.Integer(), nullable=True),
        sa.Column("max_cost_minor_units", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quota_policies")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_quota_policies_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["model_products.id"],
            name=op.f("fk_quota_policies_product_id_model_products"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "product_id",
            "period",
            name=op.f("uq_quota_policies_tenant_product_period"),
        ),
        sa.CheckConstraint("period in ('day', 'month')", name=op.f("ck_quota_policies_period")),
        # A null dimension means "unlimited"; a zero is a real ceiling that blocks everything,
        # so the check only forbids the negative.
        sa.CheckConstraint(
            "max_requests is null or max_requests >= 0",
            name=op.f("ck_quota_policies_requests_non_negative"),
        ),
        sa.CheckConstraint(
            "max_total_tokens is null or max_total_tokens >= 0",
            name=op.f("ck_quota_policies_tokens_non_negative"),
        ),
        sa.CheckConstraint(
            "max_cost_minor_units is null or max_cost_minor_units >= 0",
            name=op.f("ck_quota_policies_cost_non_negative"),
        ),
    )
    op.create_index(
        op.f("ix_quota_policies_tenant_id"), "quota_policies", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_quota_policies_product_id"), "quota_policies", ["product_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_quota_policies_product_id"), table_name="quota_policies")
    op.drop_index(op.f("ix_quota_policies_tenant_id"), table_name="quota_policies")
    op.drop_table("quota_policies")

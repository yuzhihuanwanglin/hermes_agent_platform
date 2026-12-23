"""create the marketplace subscription table: one application per (tenant, product)

Revision ID: 20261219_015
Revises: 20261219_014
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_015"
down_revision = "20261219_014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketplace_subscriptions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("requested_reason", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("decided_by", sa.String(length=60), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketplace_subscriptions")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_marketplace_subscriptions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["model_products.id"],
            name=op.f("fk_marketplace_subscriptions_product_id_model_products"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "tenant_id", "product_id", name=op.f("uq_marketplace_subscriptions_tenant_product")
        ),
        sa.CheckConstraint(
            "status in ('pending', 'approved', 'rejected')",
            name=op.f("ck_marketplace_subscriptions_status"),
        ),
        # A pending application has no decision recorded yet; a decided one must name who decided.
        sa.CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL AND decided_by IS NULL) "
            "OR (status in ('approved', 'rejected') "
            "AND decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name=op.f("ck_marketplace_subscriptions_decision_shape"),
        ),
    )
    op.create_index(
        op.f("ix_marketplace_subscriptions_tenant_id"), "marketplace_subscriptions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_marketplace_subscriptions_product_id"), "marketplace_subscriptions", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_marketplace_subscriptions_status"), "marketplace_subscriptions", ["status"], unique=False
    )
    op.create_index(
        "ix_marketplace_subscriptions_product_created",
        "marketplace_subscriptions",
        ["product_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_marketplace_subscriptions_product_created", table_name="marketplace_subscriptions")
    op.drop_index(op.f("ix_marketplace_subscriptions_status"), table_name="marketplace_subscriptions")
    op.drop_index(op.f("ix_marketplace_subscriptions_product_id"), table_name="marketplace_subscriptions")
    op.drop_index(op.f("ix_marketplace_subscriptions_tenant_id"), table_name="marketplace_subscriptions")
    op.drop_table("marketplace_subscriptions")

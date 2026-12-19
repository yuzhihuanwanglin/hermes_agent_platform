"""create the marketplace product registry and its publication targets

Revision ID: 20261219_014
Revises: 20261219_013
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_014"
down_revision = "20261219_013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_products",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider_id", sa.String(length=60), nullable=False),
        sa.Column("model_ref", sa.String(length=200), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("category", sa.String(length=60), nullable=False, server_default=sa.text("''")),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("input_unit_price", sa.Integer(), nullable=True),
        sa.Column("output_unit_price", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default=sa.text("'USD'")),
        sa.Column("price_unit", sa.Integer(), nullable=False, server_default=sa.text("1000000")),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_products")),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["model_providers.id"],
            name=op.f("fk_model_products_provider_id_model_providers"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "provider_id", "model_ref", name=op.f("uq_model_products_provider_model")
        ),
    )
    op.create_index(op.f("ix_model_products_provider_id"), "model_products", ["provider_id"], unique=False)
    op.create_index(op.f("ix_model_products_category"), "model_products", ["category"], unique=False)

    op.create_table(
        "product_publications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("product_id", sa.String(length=36), nullable=False),
        sa.Column("audience", sa.String(length=20), nullable=False, server_default=sa.text("'all_tenants'")),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_publications")),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["model_products.id"],
            name=op.f("fk_product_publications_product_id_model_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_product_publications_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "(audience = 'all_tenants' AND tenant_id IS NULL) "
            "OR (audience = 'tenant' AND tenant_id IS NOT NULL)",
            name=op.f("ck_product_publications_audience_shape"),
        ),
    )
    op.create_index(op.f("ix_product_publications_product_id"), "product_publications", ["product_id"], unique=False)
    op.create_index(op.f("ix_product_publications_tenant_id"), "product_publications", ["tenant_id"], unique=False)
    # One "all tenants" listing per product and one per (product, tenant); the other audience
    # may coexist, which is why these are partial rather than a plain composite unique.
    op.create_index(
        "uq_product_publications_all_tenants",
        "product_publications",
        ["product_id"],
        unique=True,
        postgresql_where=sa.text("audience = 'all_tenants'"),
        sqlite_where=sa.text("audience = 'all_tenants'"),
    )
    op.create_index(
        "uq_product_publications_tenant",
        "product_publications",
        ["product_id", "tenant_id"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
        sqlite_where=sa.text("tenant_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_product_publications_tenant", table_name="product_publications")
    op.drop_index("uq_product_publications_all_tenants", table_name="product_publications")
    op.drop_index(op.f("ix_product_publications_tenant_id"), table_name="product_publications")
    op.drop_index(op.f("ix_product_publications_product_id"), table_name="product_publications")
    op.drop_table("product_publications")
    op.drop_index(op.f("ix_model_products_category"), table_name="model_products")
    op.drop_index(op.f("ix_model_products_provider_id"), table_name="model_products")
    op.drop_table("model_products")

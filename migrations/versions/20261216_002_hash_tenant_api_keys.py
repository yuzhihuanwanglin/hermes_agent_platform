"""hash tenant API keys

Revision ID: 20261216_002
Revises: 20261216_001
"""
from hashlib import sha256

from alembic import op
import sqlalchemy as sa


revision = "20261216_002"
down_revision = "20261216_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tenant = sa.table(
        "tenants",
        sa.column("id", sa.String()),
        sa.column("api_key", sa.String()),
    )
    bind = op.get_bind()
    rows = bind.execute(sa.select(tenant.c.id, tenant.c.api_key)).all()
    for tenant_id, api_key in rows:
        if api_key and len(api_key) != 64:
            bind.execute(
                tenant.update()
                .where(tenant.c.id == tenant_id)
                .values(api_key=sha256(api_key.encode("utf-8")).hexdigest())
            )


def downgrade() -> None:
    pass

"""enforce unique idempotency key per tenant

Revision ID: 20261217_010
Revises: 20261216_009
"""
from alembic import op
import sqlalchemy as sa


revision = "20261217_010"
down_revision = "20261216_009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Requests that raced before the guard existed can already share a key. Keeping the
    # earliest task per (tenant, key) and clearing the key on later ones preserves every
    # task row and its result while making the unique index creatable.
    op.execute(
        """
        UPDATE tasks AS t
           SET idempotency_key = NULL
         WHERE t.idempotency_key IS NOT NULL
           AND EXISTS (
                 SELECT 1
                   FROM tasks AS earlier
                  WHERE earlier.tenant_id = t.tenant_id
                    AND earlier.idempotency_key = t.idempotency_key
                    AND (earlier.created_at, earlier.id) < (t.created_at, t.id)
               )
        """
    )
    op.create_index(
        "uq_tasks_tenant_idempotency",
        "tasks",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_tasks_tenant_idempotency", table_name="tasks")

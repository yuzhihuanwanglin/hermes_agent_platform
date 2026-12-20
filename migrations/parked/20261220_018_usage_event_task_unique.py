"""one ledger row per billed task

PARKED 2026-12-20 01:2x by the owner's ruling, not deleted, and out of ``migrations/versions`` so no
``alembic upgrade head`` can run it -- not on a deployment, and not on the CI PostgreSQL leg. Two
reasons are the owner's, recorded verbatim in intent: the dedupe rule "keep the earliest row and null
the task link on later ones" was NOT approved as a permanent rule for historical ledger data, and the
database-level unique constraint is not to be enabled in this batch.

The code-layer protection stays in force without this file: the task row lock taken when execution
begins, and the pre-write check that a task already owns a ledger row. Restoring this migration needs
a separate owner authorisation for both the dedupe rule and the index.

Revision ID: 20261220_018
Revises: 20261219_017
"""
from alembic import op
import sqlalchemy as sa


revision = "20261220_018"
down_revision = "20261219_017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A call that was redelivered before the guard existed may already have booked twice. Keeping
    # the earliest row per task and clearing the task link on the later ones preserves every booked
    # token and cost figure while making the unique index creatable; a row with no task stays in the
    # ledger, which is what the quota aggregate reads.
    op.execute(
        """
        UPDATE usage_events AS u
           SET task_id = NULL
         WHERE u.task_id IS NOT NULL
           AND EXISTS (
                 SELECT 1
                   FROM usage_events AS earlier
                  WHERE earlier.tenant_id = u.tenant_id
                    AND earlier.task_id = u.task_id
                    AND (earlier.created_at, earlier.id) < (u.created_at, u.id)
               )
        """
    )
    op.create_index(
        "uq_usage_events_task",
        "usage_events",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("task_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_usage_events_task", table_name="usage_events")

"""add memory sessions and entries

Revision ID: 20261216_005
Revises: 20261216_004
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_005"
down_revision = "20261216_004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("external_session_id", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_memory_sessions_tenant_id", "memory_sessions", ["tenant_id"])
    op.create_index("ix_memory_sessions_agent_id", "memory_sessions", ["agent_id"])
    op.create_index("ix_memory_sessions_external_session_id", "memory_sessions", ["external_session_id"])

    op.create_table(
        "memory_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("memory_session_id", sa.String(length=36), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_memory_entries_tenant_id", "memory_entries", ["tenant_id"])
    op.create_index("ix_memory_entries_agent_id", "memory_entries", ["agent_id"])
    op.create_index("ix_memory_entries_memory_session_id", "memory_entries", ["memory_session_id"])


def downgrade() -> None:
    op.drop_index("ix_memory_entries_memory_session_id", table_name="memory_entries")
    op.drop_index("ix_memory_entries_agent_id", table_name="memory_entries")
    op.drop_index("ix_memory_entries_tenant_id", table_name="memory_entries")
    op.drop_table("memory_entries")
    op.drop_index("ix_memory_sessions_external_session_id", table_name="memory_sessions")
    op.drop_index("ix_memory_sessions_agent_id", table_name="memory_sessions")
    op.drop_index("ix_memory_sessions_tenant_id", table_name="memory_sessions")
    op.drop_table("memory_sessions")

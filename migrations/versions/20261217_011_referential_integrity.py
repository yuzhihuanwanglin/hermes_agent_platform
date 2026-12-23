"""add tenant/agent/session foreign keys with cascade

Revision ID: 20261217_011
Revises: 20261217_010
"""
from alembic import op
import sqlalchemy as sa


revision = "20261217_011"
down_revision = "20261217_010"
branch_labels = None
depends_on = None


_CONSTRAINTS = [
    ("fk_agents_tenant_id", "agents", "tenant_id", "tenants", "id"),
    ("fk_tasks_tenant_id", "tasks", "tenant_id", "tenants", "id"),
    ("fk_tasks_agent_id", "tasks", "agent_id", "agents", "id"),
    ("fk_file_assets_tenant_id", "file_assets", "tenant_id", "tenants", "id"),
    ("fk_memory_sessions_tenant_id", "memory_sessions", "tenant_id", "tenants", "id"),
    ("fk_memory_sessions_agent_id", "memory_sessions", "agent_id", "agents", "id"),
    ("fk_memory_entries_tenant_id", "memory_entries", "tenant_id", "tenants", "id"),
    ("fk_memory_entries_agent_id", "memory_entries", "agent_id", "agents", "id"),
    ("fk_memory_entries_session_id", "memory_entries", "memory_session_id", "memory_sessions", "id"),
]


def upgrade() -> None:
    for name, table, column, referenced_table, referenced_column in _CONSTRAINTS:
        op.create_foreign_key(
            name,
            source_table=table,
            referent_table=referenced_table,
            local_cols=[column],
            remote_cols=[referenced_column],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    for name, table, _column, _referenced_table, _referenced_column in reversed(_CONSTRAINTS):
        op.drop_constraint(name, table, type_="foreignkey")

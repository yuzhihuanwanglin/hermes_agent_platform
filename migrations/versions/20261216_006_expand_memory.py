"""add vector search and memory lifecycle metadata

Revision ID: 20261216_006
Revises: 20261216_005
"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision = "20261216_006"
down_revision = "20261216_005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("memory_sessions", sa.Column("summary", sa.Text(), nullable=True))
    op.add_column("memory_entries", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.add_column("memory_entries", sa.Column("embedding", Vector(1536), nullable=True))
    op.add_column("memory_entries", sa.Column("expires_at", sa.DateTime(), nullable=True))
    op.add_column(
        "memory_entries",
        sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute(
        "UPDATE memory_entries "
        "SET expires_at = created_at + INTERVAL '90 days' "
        "WHERE scope = 'long_term' AND expires_at IS NULL"
    )
    op.create_index("ix_memory_entries_content_hash", "memory_entries", ["content_hash"])
    op.create_index("ix_memory_entries_expires_at", "memory_entries", ["expires_at"])
    op.create_index(
        "ix_memory_entries_agent_scope_created",
        "memory_entries",
        ["agent_id", "scope", "created_at"],
    )
    op.execute(
        "CREATE INDEX ix_memory_entries_embedding_hnsw "
        "ON memory_entries USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_memory_entries_embedding_hnsw")
    op.drop_index("ix_memory_entries_agent_scope_created", table_name="memory_entries")
    op.drop_index("ix_memory_entries_expires_at", table_name="memory_entries")
    op.drop_index("ix_memory_entries_content_hash", table_name="memory_entries")
    op.drop_column("memory_entries", "access_count")
    op.drop_column("memory_entries", "expires_at")
    op.drop_column("memory_entries", "embedding")
    op.drop_column("memory_entries", "content_hash")
    op.drop_column("memory_sessions", "summary")

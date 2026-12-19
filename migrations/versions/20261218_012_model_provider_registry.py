"""create the model_providers registry and widen the Agent provider reference

Revision ID: 20261218_012
Revises: 20261217_011
"""
from alembic import op
import sqlalchemy as sa


revision = "20261218_012"
down_revision = "20261217_011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_providers",
        sa.Column("id", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False, server_default=sa.text("''")),
        sa.Column("base_url", sa.String(length=2048), nullable=True),
        sa.Column(
            "protocol",
            sa.String(length=60),
            nullable=False,
            server_default=sa.text("'openai-chat-completions'"),
        ),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("models", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("capabilities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("reasoning_model_pattern", sa.String(length=500), nullable=True),
        sa.Column("default_model", sa.String(length=200), nullable=True),
        sa.Column("fallback_providers", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("runtime_provider_ref", sa.String(length=120), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_providers")),
    )
    # Provider ids are 1-60 characters (app.providers.PROVIDER_ID_PATTERN), so the reference
    # column has to hold the same width or a long id fails only at insert time.
    with op.batch_alter_table("agents") as batch:
        batch.alter_column(
            "model_provider",
            existing_type=sa.String(length=30),
            type_=sa.String(length=60),
            existing_nullable=False,
            existing_server_default=sa.text("'platform'"),
        )


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.alter_column(
            "model_provider",
            existing_type=sa.String(length=60),
            type_=sa.String(length=30),
            existing_nullable=False,
            existing_server_default=sa.text("'platform'"),
        )
    op.drop_table("model_providers")

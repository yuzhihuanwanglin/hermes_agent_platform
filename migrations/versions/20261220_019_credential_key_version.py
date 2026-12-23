"""record which encryption key version each stored credential uses

Revision ID: 20261220_019
Revises: 20261219_017
"""
from alembic import op
import sqlalchemy as sa


revision = "20261220_019"
down_revision = "20261219_017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable with no server default: every existing row was written under the key that is
    # configured today, and ``decrypt_credential`` treats a null version as "the active one".
    # Backfilling a literal here would freeze this file's setting value into rows that a later
    # rotation may have already re-encrypted.
    for table, column in (("model_providers", "api_key_version"), ("agents", "model_api_key_version")):
        op.add_column(table, sa.Column(column, sa.String(length=16), nullable=True))


def downgrade() -> None:
    for table, column in (("model_providers", "api_key_version"), ("agents", "model_api_key_version")):
        op.drop_column(table, column)

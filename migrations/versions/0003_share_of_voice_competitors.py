"""add competitors column to share_of_voice

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-02

The 0001 baseline builds tables from the CURRENT models, so on an empty database `share_of_voice` already has
`competitors` by the time this runs. Like 0002, this is a no-op when the column is already there and only brings an
existing (pre-0003) database level.
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLE = "share_of_voice"
COLUMN = "competitors"


def _has_column() -> bool:
    return COLUMN in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade():
    if _has_column():
        return
    op.add_column(TABLE, sa.Column(COLUMN, sa.JSON(), nullable=True, server_default=sa.text("'[]'")))


def downgrade():
    if _has_column():
        op.drop_column(TABLE, COLUMN)

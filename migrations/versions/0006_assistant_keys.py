"""outside assistants: keys, apps, sign-in tokens and work for the engine

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-25

Four additive tables for the assistant server (mcp_server/editor.py): `assistant_keys`, `assistant_clients`,
`assistant_tokens` and `engine_jobs`. Existing tables are not touched. Safe to re-run: a table that exists is left
alone. Downgrade drops the four tables, which disconnects every assistant and changes nothing else.
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("assistant_keys"):
        op.create_table(
            "assistant_keys",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id"), nullable=True),
            sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("prefix", sa.String(24), nullable=False, server_default=""),
            sa.Column("label", sa.String(120), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
        )
    if not _has_table("assistant_clients"):
        op.create_table(
            "assistant_clients",
            sa.Column("client_id", sa.String(80), primary_key=True),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    if not _has_table("assistant_tokens"):
        op.create_table(
            "assistant_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("kind", sa.String(12), nullable=False),
            sa.Column("key_id", sa.Integer(), sa.ForeignKey("assistant_keys.id"), nullable=True),
            sa.Column("client_id", sa.String(80), nullable=False, server_default=""),
            sa.Column("family", sa.String(40), nullable=False, server_default=""),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_assistant_tokens_key", "assistant_tokens", ["key_id"])
        op.create_index("ix_assistant_tokens_family", "assistant_tokens", ["family"])
    if not _has_table("engine_jobs"):
        op.create_table(
            "engine_jobs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("ref", sa.String(120), nullable=False),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("claimed_at", sa.DateTime(), nullable=True),
            sa.Column("done_at", sa.DateTime(), nullable=True),
            sa.Column("error", sa.String(300), nullable=False, server_default=""),
        )
        op.create_index("ix_engine_jobs_open", "engine_jobs", ["claimed_at", "created_at"])


def downgrade() -> None:
    for name in ("engine_jobs", "assistant_tokens", "assistant_clients", "assistant_keys"):
        if _has_table(name):
            op.drop_table(name)

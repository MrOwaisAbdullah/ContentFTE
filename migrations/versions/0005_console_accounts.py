"""console accounts, auth tokens and login events

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-21

Three additive tables for database-owned console accounts (docs/auth-improvements-plan.md):
`console_users`, `auth_tokens` and `login_events`. Safe to re-run by hand: each table is only created
when missing, so a database that already has them (fresh `create_all`, or a second `upgrade`) is a
no-op. Downgrade drops the three tables; it is deliberately not automatic on a live database.
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("console_users"):
        op.create_table(
            "console_users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(40), nullable=False, unique=True),
            sa.Column("email", sa.String(254), nullable=True, unique=True),
            sa.Column("role", sa.String(20), nullable=False, server_default="client"),
            sa.Column("password_hash", sa.Text(), nullable=False, server_default=""),
            sa.Column("disabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("session_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("last_login_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    if not _has_table("auth_tokens"):
        op.create_table(
            "auth_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("console_users.id"), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_auth_tokens_user_kind", "auth_tokens", ["user_id", "kind"])
    if not _has_table("login_events"):
        op.create_table(
            "login_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(40), nullable=False, server_default=""),
            sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("ip", sa.String(64), nullable=False, server_default=""),
            sa.Column("user_agent", sa.String(300), nullable=False, server_default=""),
            sa.Column("reason", sa.String(60), nullable=False, server_default=""),
            sa.Column("at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_login_events_name_at", "login_events", ["name", "at"])
        op.create_index("ix_login_events_at", "login_events", ["at"])


def downgrade() -> None:
    for name in ("login_events", "auth_tokens", "console_users"):
        if _has_table(name):
            op.drop_table(name)

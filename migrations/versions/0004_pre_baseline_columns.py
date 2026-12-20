"""add the columns a pre-baseline database never received

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20

0001 says to `alembic stamp 0001` a database the engine already created. That is only right when the database was
created from the models AS OF the baseline. A database created earlier (by `create_all`, which never adds a column
to an existing table) lacks the columns added since, and stamping hid that: every query that selects the model's
columns then fails ("column articles.scores does not exist"), so the console shows the engine as unreachable.

This revision adds every one of those columns that is missing, and nothing else. Each is nullable with a server
default, so existing rows read as empty values. No data is changed or removed; on a database that already has
them (any database built from current models) it is a no-op.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# (table, column, type, server default) - the columns the models gained before the Alembic baseline.
COLUMNS = [
    ("articles", "scores", sa.JSON(), sa.text("'{}'")),
    ("articles", "cost_usd", sa.Float(), sa.text("0")),
    ("articles", "content_html", sa.Text(), sa.text("''")),
    ("keyword_ledger", "cluster_id", sa.String(120), sa.text("''")),
    ("keyword_ledger", "target_url", sa.String(500), sa.text("''")),
]


def _columns(table: str) -> set:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    for table, column, type_, default in COLUMNS:
        have = _columns(table)
        if have and column not in have:
            op.add_column(table, sa.Column(column, type_, nullable=True, server_default=default))


def downgrade() -> None:
    # Deliberately a no-op: on a database built from the models these columns belong to the baseline, and
    # dropping them would destroy data the engine writes.
    pass

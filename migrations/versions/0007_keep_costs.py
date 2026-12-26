"""costs outlive the article they were spent on

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25

`cost_ledger.article_id` may be empty. Deleting an article used to delete its cost rows as well, so the month's budget
grew back with every delete; now the rows stay and only lose the link. No row is changed. Downgrade restores the old
rule only while every row still has an article: a cost record is never thrown away to go back.
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _set_nullable(value: bool) -> None:
    cols = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("cost_ledger")}
    if "article_id" not in cols or bool(cols["article_id"]["nullable"]) == value:
        return
    with op.batch_alter_table("cost_ledger") as batch:
        batch.alter_column("article_id", existing_type=sa.Integer(), nullable=value)


def upgrade() -> None:
    _set_nullable(True)


def downgrade() -> None:
    orphans = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM cost_ledger WHERE article_id IS NULL")).scalar()
    if not orphans:
        _set_nullable(False)

"""http_cache: open-data replies cached in Postgres (survive the free instance sleeping)

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "http_cache",
        sa.Column("k", sa.String(length=64), nullable=False),
        sa.Column("v", sa.LargeBinary(), nullable=False),
        sa.Column("exp", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("k"),
    )
    op.create_index(op.f("ix_http_cache_exp"), "http_cache", ["exp"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_http_cache_exp"), table_name="http_cache")
    op.drop_table("http_cache")

"""Rooms: lock flag and code age (30-day expiry). Exported PDFs move from Postgres to object storage.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("exports")
    op.add_column("trips", sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("trips", sa.Column("code_set_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("trips", "code_set_at")
    op.drop_column("trips", "locked")
    op.create_table(
        "exports",
        sa.Column("itinerary_id", sa.VARCHAR(length=32), autoincrement=False, nullable=False),
        sa.Column("version", sa.INTEGER(), autoincrement=False, nullable=False),
        sa.Column("pdf", postgresql.BYTEA(), autoincrement=False, nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=False),
        sa.ForeignKeyConstraint(
            ["itinerary_id"], ["itineraries.id"], name=op.f("exports_itinerary_id_fkey"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("itinerary_id", "version", name=op.f("exports_pkey")),
    )

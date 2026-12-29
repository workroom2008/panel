"""hb: external nodes table

Revision ID: c9e1a4f72b08
Revises: b8d2e5f07a31
Create Date: 2026-12-29

Third-party nodes merged into every subscription (Clash + links).
Only adds a table; rollback to hb10 requires stamping alembic back
to b8d2e5f07a31 first (table itself is harmless if left behind).
"""

from alembic import op
import sqlalchemy as sa

revision = "c9e1a4f72b08"
down_revision = "b8d2e5f07a31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_nodes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_external_nodes_enabled_sort", "external_nodes", ["enabled", "sort"])


def downgrade() -> None:
    op.drop_index("ix_external_nodes_enabled_sort", table_name="external_nodes")
    op.drop_table("external_nodes")

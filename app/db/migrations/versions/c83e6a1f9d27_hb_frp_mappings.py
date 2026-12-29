"""hb: frps tunnel mapping ledger

Revision ID: c83e6a1f9d27
Revises: b72d5f8a1c04
Create Date: 2026-12-29

Adds only the frp_mappings ledger table used by the tunnel management page.
Existing tables are untouched.
"""

from alembic import op
import sqlalchemy as sa
import app.db.compiles_types

revision = "c83e6a1f9d27"
down_revision = "b72d5f8a1c04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "frp_mappings",
        sa.Column("id", app.db.compiles_types.SqliteCompatibleBigInteger(), autoincrement=True, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_frp_mappings")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("proxy_type", sa.String(16), nullable=False, server_default="tcp"),
        sa.Column("local_ip", sa.String(64), nullable=False, server_default="127.0.0.1"),
        sa.Column("local_port", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remote_port", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("domain", sa.String(256), nullable=False, server_default=""),
        sa.Column("note", sa.String(512), nullable=False, server_default=""),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("remote_port"),
    )
    op.create_index("ix_frp_mappings_remote_port", "frp_mappings", ["remote_port"])


def downgrade() -> None:
    op.drop_index("ix_frp_mappings_remote_port", table_name="frp_mappings")
    op.drop_table("frp_mappings")

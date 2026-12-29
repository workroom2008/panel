"""hb custom: applications, portal_users, device_slots

Revision ID: a91c4e7b2d03
Revises: 1a2b3c4d5e6f
Create Date: 2026-12-29 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
import app.db.compiles_types


revision = "a91c4e7b2d03"
down_revision = "1a2b3c4d5e6f"
branch_labels = None
depends_on = None


def _id_type():
    # Match the actual type of admins.id (INT or BIGINT depending on history).
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    admins_id_type = inspector.get_columns("admins")[0]["type"]
    is_bigint = "BIGINT" in str(admins_id_type).upper()
    return app.db.compiles_types.SqliteCompatibleBigInteger() if is_bigint else sa.Integer()


def upgrade() -> None:
    col_type = _id_type()

    op.create_table(
        "portal_users",
        sa.Column("id", col_type, autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("contact", sa.String(length=256), nullable=False),
        sa.Column("access_token_hash", sa.String(length=64), nullable=False),
        sa.Column("device_limit", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("expire", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data_limit", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "status",
            sa.Enum("active", "disabled", name="portaluserstatus"),
            nullable=False,
            server_default="active",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_portal_users")),
        sa.UniqueConstraint("access_token_hash", name=op.f("uq_portal_users_access_token_hash")),
    )
    op.create_index(op.f("ix_portal_users_access_token_hash"), "portal_users", ["access_token_hash"])

    op.create_table(
        "applications",
        sa.Column("id", col_type, autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("contact", sa.String(length=256), nullable=False),
        sa.Column("note", sa.String(length=1000), nullable=False),
        sa.Column("query_code", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "approved", "rejected", name="applicationstatus"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("apply_ip", sa.String(length=64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_admin_id", col_type, nullable=True),
        sa.Column("portal_user_id", col_type, nullable=True),
        sa.ForeignKeyConstraint(
            ["reviewer_admin_id"], ["admins.id"],
            name=op.f("fk_applications_reviewer_admin_id_admins"), ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["portal_user_id"], ["portal_users.id"],
            name=op.f("fk_applications_portal_user_id_portal_users"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        sa.UniqueConstraint("query_code", name=op.f("uq_applications_query_code")),
    )
    op.create_index(op.f("ix_applications_query_code"), "applications", ["query_code"])
    op.create_index(op.f("ix_applications_status_created"), "applications", ["status", "created_at"])

    op.create_table(
        "device_slots",
        sa.Column("id", col_type, autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("portal_user_id", col_type, nullable=False),
        sa.Column("user_id", col_type, nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "disabled", name="deviceslotstatus"),
            nullable=False,
            server_default="active",
        ),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["portal_user_id"], ["portal_users.id"],
            name=op.f("fk_device_slots_portal_user_id_portal_users"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_device_slots_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_slots")),
        sa.UniqueConstraint("user_id", name=op.f("uq_device_slots_user_id")),
    )
    op.create_index(op.f("ix_device_slots_portal_user_id"), "device_slots", ["portal_user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_device_slots_portal_user_id"), table_name="device_slots")
    op.drop_table("device_slots")
    op.drop_index(op.f("ix_applications_status_created"), table_name="applications")
    op.drop_index(op.f("ix_applications_query_code"), table_name="applications")
    op.drop_table("applications")
    op.drop_index(op.f("ix_portal_users_access_token_hash"), table_name="portal_users")
    op.drop_table("portal_users")
    # PostgreSQL keeps the enum types after drop_table; remove them there.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for enum_name in ("applicationstatus", "portaluserstatus", "deviceslotstatus"):
            sa.Enum(name=enum_name).drop(bind, checkfirst=True)

"""hb: ensure xray online-stats policy on all core configs

Revision ID: b8d2e5f07a31
Revises: a7f3c9d21b64
Create Date: 2026-12-29

The official "IP addresses" dialog stayed empty while users were
connected: xray only tracks online IPs when the core config carries
policy.levels."0".statsUserOnline (plus an empty "stats" object).
Make sure every stored core config has the user stats switches on so
online IP / traffic visibility cannot silently disappear when a core
config is created or edited by hand. Existing policy values other
than these switches are preserved.
"""

import json

from alembic import op
import sqlalchemy as sa

revision = "b8d2e5f07a31"
down_revision = "a7f3c9d21b64"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, config FROM core_configs")).fetchall()
    for core_id, raw in rows:
        try:
            config = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        if not isinstance(config, dict):
            continue
        config.setdefault("stats", {})
        policy = config.setdefault("policy", {})
        if not isinstance(policy, dict):
            continue
        levels = policy.setdefault("levels", {})
        if not isinstance(levels, dict):
            continue
        level0 = levels.setdefault("0", {})
        if not isinstance(level0, dict):
            continue
        level0["statsUserUplink"] = True
        level0["statsUserDownlink"] = True
        level0["statsUserOnline"] = True
        conn.execute(
            sa.text("UPDATE core_configs SET config = :config WHERE id = :id"),
            {"config": json.dumps(config), "id": core_id},
        )


def downgrade() -> None:
    # Leaving the stats switches on is harmless; nothing to undo.
    pass

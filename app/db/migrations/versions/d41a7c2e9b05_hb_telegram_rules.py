"""hb: telegram explicit rules in clash split-routing template

Revision ID: d41a7c2e9b05
Revises: c83e6a1f9d27
Create Date: 2026-12-29

Telegram apps mostly connect to DC IPs directly (no domain), so the
GFWList domain ruleset never matches and traffic falls through to the
MATCH fallback (DIRECT by default), which is blocked in mainland China.
Insert explicit Telegram domain + DC CIDR rules (official ranges from
https://core.telegram.org/resources/cidr.txt) before the domestic-direct
rules. Only patches the default template when it is the hb split-routing
template (contains GFWList) and has no Telegram DC rules yet; admin
customized templates without GFWList are left untouched.
"""

from alembic import op
import sqlalchemy as sa

revision = "d41a7c2e9b05"
down_revision = "c83e6a1f9d27"
branch_labels = None
depends_on = None

TELEGRAM_RULES = """  - DOMAIN-SUFFIX,telegram.org,选择节点
  - DOMAIN-SUFFIX,t.me,选择节点
  - DOMAIN-SUFFIX,telegram.me,选择节点
  - DOMAIN-SUFFIX,tdesktop.com,选择节点
  - DOMAIN-SUFFIX,telegra.ph,选择节点
  - IP-CIDR,149.154.160.0/20,选择节点,no-resolve
  - IP-CIDR,91.108.4.0/22,选择节点,no-resolve
  - IP-CIDR,91.108.8.0/22,选择节点,no-resolve
  - IP-CIDR,91.108.12.0/22,选择节点,no-resolve
  - IP-CIDR,91.108.16.0/22,选择节点,no-resolve
  - IP-CIDR,91.108.20.0/22,选择节点,no-resolve
  - IP-CIDR,91.108.56.0/22,选择节点,no-resolve
  - IP-CIDR,91.105.192.0/23,选择节点,no-resolve
  - IP-CIDR,185.76.151.0/24,选择节点,no-resolve
  - IP-CIDR6,2001:67c:4e8::/48,选择节点,no-resolve
  - IP-CIDR6,2001:b28:f23c::/48,选择节点,no-resolve
  - IP-CIDR6,2001:b28:f23d::/48,选择节点,no-resolve
  - IP-CIDR6,2001:b28:f23f::/48,选择节点,no-resolve
  - IP-CIDR6,2a0a:f280::/32,选择节点,no-resolve
"""

ANCHOR = "  - RULE-SET,direct,"


def _patch(remove: bool) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "client_templates" not in inspector.get_table_names():
        return
    rows = bind.execute(
        sa.text(
            "SELECT id, content FROM client_templates "
            "WHERE template_type = 'clash_subscription' AND is_default"
        )
    ).fetchall()
    for row_id, current in rows:
        if not current or "GFWList" not in current:
            continue  # not the hb split-routing template: preserve
        if remove:
            if TELEGRAM_RULES not in current:
                continue
            new = current.replace(TELEGRAM_RULES, "")
        else:
            if "149.154.160.0/20" in current:
                continue  # already patched
            if ANCHOR not in current:
                continue  # unexpected shape: preserve
            new = current.replace(ANCHOR, TELEGRAM_RULES + ANCHOR, 1)
        bind.execute(
            sa.text("UPDATE client_templates SET content = :content WHERE id = :id"),
            {"content": new, "id": row_id},
        )


def upgrade() -> None:
    _patch(remove=False)


def downgrade() -> None:
    _patch(remove=True)

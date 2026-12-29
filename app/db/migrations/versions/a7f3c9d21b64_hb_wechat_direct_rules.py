"""hb: wechat/tencent CDN explicit direct rules in clash template

Revision ID: a7f3c9d21b64
Revises: d41a7c2e9b05
Create Date: 2026-12-29

The Loyalsoldier direct ruleset does not contain WeChat image/CDN
domains such as mmbiz.qpic.cn or vweixinthumb.tc.qq.com, so WeChat
images fall through to the MATCH fallback and go through the proxy
whenever the fallback is switched to a node (slow, wastes traffic).
Insert explicit WeChat/Tencent CDN DOMAIN-SUFFIX rules pointing at the
domestic-direct group before the direct ruleset (hence before the
gfw/proxy rulesets). Only the listed CDN suffixes are added; qq.com as
a whole is intentionally not blanket-matched. Only patches the default
template when it is the hb split-routing template (contains GFWList)
and has no WeChat CDN rules yet; admin customized templates without
GFWList are left untouched.
"""

from alembic import op
import sqlalchemy as sa

revision = "a7f3c9d21b64"
down_revision = "d41a7c2e9b05"
branch_labels = None
depends_on = None

WECHAT_RULES = """  - DOMAIN-SUFFIX,qpic.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,qlogo.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,tc.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,wx.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weixin.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weixinbridge.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,servicewechat.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,gtimg.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,gtimg.com,🇨🇳国内网站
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
            if WECHAT_RULES not in current:
                continue
            new = current.replace(WECHAT_RULES, "")
        else:
            if "DOMAIN-SUFFIX,qpic.cn" in current:
                continue  # already patched
            if ANCHOR not in current:
                continue  # unexpected shape: preserve
            new = current.replace(ANCHOR, WECHAT_RULES + ANCHOR, 1)
        bind.execute(
            sa.text("UPDATE client_templates SET content = :content WHERE id = :id"),
            {"content": new, "id": row_id},
        )


def upgrade() -> None:
    _patch(remove=False)


def downgrade() -> None:
    _patch(remove=True)

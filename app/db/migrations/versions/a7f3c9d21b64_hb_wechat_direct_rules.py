"""hb: domestic direct reinforcement in clash split-routing template

Revision ID: a7f3c9d21b64
Revises: d41a7c2e9b05
Create Date: 2026-12-29

Domestic services kept leaking into the proxy: the Loyalsoldier direct
ruleset lacks WeChat image/CDN domains (mmbiz.qpic.cn,
vweixinthumb.tc.qq.com, ...) and other big-vendor CDN suffixes, so they
fall through to the MATCH fallback and go through the node whenever the
fallback is switched to a node (slow, wastes traffic). Reinforce the
domestic-direct side with three complementary layers, all before the
gfw/proxy rulesets:

1. Explicit DOMAIN-SUFFIX rules for major domestic vendors' service/CDN
   domains (Tencent/WeChat, Alibaba, Baidu, ByteDance, Bilibili,
   NetEase, JD, Pinduoduo, Meituan, Didi, Xiaomi, Huawei, Kuaishou,
   Zhihu, Weibo, Xiaohongshu, Amap, 12306/gov.cn/edu.cn, Apple CN,
   major banks/UnionPay, Ctrip/Qunar). Only listed suffixes; qq.com as
   a whole is intentionally not blanket-matched, and no blocked-service
   domain is included.
2. GEOSITE,CN (MetaCubeX meta-rules-dat geosite.dat, already wired in
   geox-url; added here if missing) - the same geosite cn approach
   NAS v2rayA uses.
3. ACL4SSR ChinaDomain classical ruleset via jsDelivr, auto-updated.

Existing Loyalsoldier direct/cncidr and GEOIP,CN stay as further layers.
Only patches the default template when it is the hb split-routing
template (contains GFWList) and has no WeChat CDN rules yet; admin
customized templates without GFWList are left untouched.
"""

from alembic import op
import sqlalchemy as sa

revision = "a7f3c9d21b64"
down_revision = "d41a7c2e9b05"
branch_labels = None
depends_on = None

DOMESTIC_RULES = """  - DOMAIN-SUFFIX,qpic.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,qlogo.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,tc.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,wx.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weixin.qq.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weixinbridge.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,servicewechat.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,gtimg.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,gtimg.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,alicdn.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,taobao.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,tmall.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,alipay.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,aliyuncs.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,1688.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,cainiao.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,youku.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,ele.me,🇨🇳国内网站
  - DOMAIN-SUFFIX,amap.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,autonavi.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,baidu.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,bdstatic.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,bcebos.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,baidubce.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,douyin.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,toutiao.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,snssdk.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,pstatp.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,byteimg.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,ixigua.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,bilibili.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,hdslb.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,biliapi.net,🇨🇳国内网站
  - DOMAIN-SUFFIX,bilivideo.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,163.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,126.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,126.net,🇨🇳国内网站
  - DOMAIN-SUFFIX,netease.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,jd.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,jdcloud.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,360buyimg.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,pinduoduo.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,yangkeduo.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,meituan.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,dianping.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,sankuai.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,didiglobal.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,xiaojukeji.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,didistatic.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,mi.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,miui.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,xiaomi.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,huawei.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,hicloud.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,dbankcdn.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,vmall.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,kuaishou.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,gifshow.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,zhihu.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,zhimg.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weibo.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,weibo.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,sinaimg.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,sina.com.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,xiaohongshu.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,xhscdn.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,12306.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,gov.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,edu.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,apple.com.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,icloud.com.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,icbc.com.cn,🇨🇳国内网站
  - DOMAIN-SUFFIX,ccb.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,abchina.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,bankofchina.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,bankcomm.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,cmbchina.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,psbc.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,unionpay.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,ctrip.com,🇨🇳国内网站
  - DOMAIN-SUFFIX,qunar.com,🇨🇳国内网站
  - GEOSITE,CN,🇨🇳国内网站
  - RULE-SET,china-domain,🇨🇳国内网站
"""

CHINA_DOMAIN_PROVIDER = """  china-domain:
    type: http
    behavior: classical
    url: "https://cdn.jsdelivr.net/gh/ACL4SSR/ACL4SSR@master/Clash/ChinaDomain.list"
    path: ./ruleset/china-domain.yaml
    interval: 86400
"""

RULES_ANCHOR = "  - RULE-SET,direct,"
PROVIDER_ANCHOR = "  gfw:\n    type: http"
GEOIP_LINE = '  geoip: "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@release/geoip.metadb"\n'
GEOSITE_LINE = '  geosite: "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@release/geosite.dat"\n'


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
            new = current.replace(DOMESTIC_RULES, "").replace(
                CHINA_DOMAIN_PROVIDER, ""
            )
            if new == current:
                continue
        else:
            if "DOMAIN-SUFFIX,qpic.cn" in current:
                continue  # already patched
            if RULES_ANCHOR not in current:
                continue  # unexpected shape: preserve
            new = current.replace(RULES_ANCHOR, DOMESTIC_RULES + RULES_ANCHOR, 1)
            if "china-domain:" not in new and PROVIDER_ANCHOR in new:
                new = new.replace(
                    PROVIDER_ANCHOR, CHINA_DOMAIN_PROVIDER + PROVIDER_ANCHOR, 1
                )
            if "geosite:" not in new and GEOIP_LINE in new:
                new = new.replace(GEOIP_LINE, GEOIP_LINE + GEOSITE_LINE, 1)
        bind.execute(
            sa.text("UPDATE client_templates SET content = :content WHERE id = :id"),
            {"content": new, "id": row_id},
        )


def upgrade() -> None:
    _patch(remove=False)


def downgrade() -> None:
    _patch(remove=True)

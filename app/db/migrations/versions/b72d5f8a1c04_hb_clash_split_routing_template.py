"""hb: clash split-routing default template

Revision ID: b72d5f8a1c04
Revises: a91c4e7b2d03
Create Date: 2026-12-29

Replaces the stock default Clash subscription template with a split-routing
template (domestic direct / GFWList via proxy / ad reject / per-service
groups). Only touches the default template row when it still looks like the
upstream stock template, so admin-customized templates are preserved.
"""

from alembic import op
import sqlalchemy as sa

revision = "b72d5f8a1c04"
down_revision = "a91c4e7b2d03"
branch_labels = None
depends_on = None

HB_CLASH_TEMPLATE = """mode: rule
mixed-port: 7890
ipv6: true
geodata-mode: true
geox-url:
  geoip: "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@release/geoip.metadb"
  geosite: "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@release/geosite.dat"

tun:
  enable: true
  stack: mixed
  dns-hijack:
    - "any:53"
  auto-route: true
  auto-detect-interface: true
  strict-route: true

dns:
  enable: true
  listen: :1053
  ipv6: true
  nameserver:
    - 'https://1.1.1.1/dns-query#选择节点'
  proxy-server-nameserver:
    - '8.8.8.8'
    - '1.1.1.1'

sniffer:
  enable: true
  override-destination: true
  sniff:
    HTTP:
      ports: [80, 8080-8880]
    TLS:
      ports: [443, 8443]
    QUIC:
      ports: [443, 8443]

{{ conf | except("proxy-groups", "port", "mode", "rules") | yaml }}

proxy-groups:
- name: '选择节点'
  type: 'select'
  proxies:
  - 'Fastest'
  {{ proxy_remarks | yaml | indent(2) }}
  - 'DIRECT'

- name: 'Fastest'
  type: 'url-test'
  url: 'https://www.gstatic.com/generate_204'
  interval: 300
  proxies:
  {{ proxy_remarks | yaml | indent(2) }}

- name: '📺动画疯'
  type: 'select'
  proxies: ['选择节点', 'DIRECT']

- name: '🎮Steam 登录/下载'
  type: 'select'
  proxies: ['DIRECT', '选择节点']

- name: '🎮Steam 商店/社区'
  type: 'select'
  proxies: ['选择节点', 'DIRECT']

- name: 'Cloudflare'
  type: 'select'
  proxies: ['选择节点', 'DIRECT']

- name: 'OneDrive'
  type: 'select'
  proxies: ['选择节点', 'DIRECT']

- name: '🎓学术网站'
  type: 'select'
  proxies: ['DIRECT', '选择节点']

- name: '🇨🇳国内网站'
  type: 'select'
  proxies: ['DIRECT', '选择节点']

- name: '🛑拦截广告'
  type: 'select'
  proxies: ['REJECT', 'DIRECT', '选择节点']

- name: 'GFWList'
  type: 'select'
  proxies: ['选择节点', 'DIRECT']

- name: '兜底'
  type: 'select'
  proxies: ['DIRECT', '选择节点']

rule-providers:
  reject:
    type: http
    behavior: domain
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/reject.txt"
    path: ./ruleset/reject.yaml
    interval: 86400
  direct:
    type: http
    behavior: domain
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/direct.txt"
    path: ./ruleset/direct.yaml
    interval: 86400
  china-domain:
    type: http
    behavior: classical
    url: "https://cdn.jsdelivr.net/gh/ACL4SSR/ACL4SSR@master/Clash/ChinaDomain.list"
    path: ./ruleset/china-domain.yaml
    interval: 86400
  gfw:
    type: http
    behavior: domain
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/gfw.txt"
    path: ./ruleset/gfw.yaml
    interval: 86400
  proxy:
    type: http
    behavior: domain
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/proxy.txt"
    path: ./ruleset/proxy.yaml
    interval: 86400
  private:
    type: http
    behavior: domain
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/private.txt"
    path: ./ruleset/private.yaml
    interval: 86400
  cncidr:
    type: http
    behavior: ipcidr
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/cncidr.txt"
    path: ./ruleset/cncidr.yaml
    interval: 86400
  lancidr:
    type: http
    behavior: ipcidr
    url: "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/lancidr.txt"
    path: ./ruleset/lancidr.yaml
    interval: 86400

rules:
  - RULE-SET,private,DIRECT
  - RULE-SET,lancidr,DIRECT,no-resolve
  - RULE-SET,reject,🛑拦截广告
  - DOMAIN-SUFFIX,ani.gamer.com.tw,📺动画疯
  - DOMAIN-SUFFIX,gamer.com.tw,📺动画疯
  - DOMAIN-SUFFIX,bahamut.com.tw,📺动画疯
  - DOMAIN-SUFFIX,steamcontent.com,🎮Steam 登录/下载
  - DOMAIN-SUFFIX,steamstatic.com,🎮Steam 登录/下载
  - DOMAIN-SUFFIX,steamcdn-a.akamaihd.net,🎮Steam 登录/下载
  - DOMAIN-SUFFIX,steampowered.com,🎮Steam 商店/社区
  - DOMAIN-SUFFIX,steamcommunity.com,🎮Steam 商店/社区
  - DOMAIN-SUFFIX,steamgames.com,🎮Steam 商店/社区
  - DOMAIN-SUFFIX,cloudflare.com,Cloudflare
  - DOMAIN-SUFFIX,cloudflareinsights.com,Cloudflare
  - DOMAIN-SUFFIX,cloudflareresolve.com,Cloudflare
  - DOMAIN-SUFFIX,onedrive.live.com,OneDrive
  - DOMAIN-SUFFIX,onedrive.com,OneDrive
  - DOMAIN-SUFFIX,1drv.com,OneDrive
  - DOMAIN-SUFFIX,livefilestore.com,OneDrive
  - DOMAIN-SUFFIX,storage.live.com,OneDrive
  - DOMAIN-SUFFIX,sharepoint.com,OneDrive
  - DOMAIN-SUFFIX,cnki.net,🎓学术网站
  - DOMAIN-SUFFIX,wanfangdata.com.cn,🎓学术网站
  - DOMAIN-SUFFIX,cqvip.com,🎓学术网站
  - DOMAIN-SUFFIX,xueshu.baidu.com,🎓学术网站
  - DOMAIN-SUFFIX,semanticscholar.org,🎓学术网站
  - DOMAIN-SUFFIX,researchgate.net,🎓学术网站
  - DOMAIN-SUFFIX,telegram.org,选择节点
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
  - DOMAIN-SUFFIX,qpic.cn,🇨🇳国内网站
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
  - RULE-SET,direct,🇨🇳国内网站
  - RULE-SET,cncidr,🇨🇳国内网站,no-resolve
  - GEOIP,CN,🇨🇳国内网站,no-resolve
  - RULE-SET,gfw,GFWList
  - RULE-SET,proxy,选择节点
  - MATCH,兜底"""

# Stock upstream default (kept for downgrade / stock detection).
STOCK_CLASH_TEMPLATE = """mode: rule
mixed-port: 7890
ipv6: true

tun:
  enable: true
  stack: mixed
  dns-hijack:
    - "any:53"
  auto-route: true
  auto-detect-interface: true
  strict-route: true

dns:
  enable: true
  listen: :1053
  ipv6: true
  nameserver:
    - 'https://1.1.1.1/dns-query#PROXY'
  proxy-server-nameserver:
    - '8.8.8.8'
    - '1.1.1.1'

sniffer:
  enable: true
  override-destination: true
  sniff:
    HTTP:
      ports: [80, 8080-8880]
    TLS:
      ports: [443, 8443]
    QUIC:
      ports: [443, 8443]

{{ conf | except("proxy-groups", "port", "mode", "rules") | yaml }}

proxy-groups:
- name: 'PROXY'
  type: 'select'
  proxies:
  - 'Fastest'
  {{ proxy_remarks | yaml | indent(2) }}

- name: 'Fastest'
  type: 'url-test'
  proxies:
  {{ proxy_remarks | yaml | indent(2) }}

rules:
  - MATCH,PROXY"""


def _set_default_clash_template(content: str, only_if_stock: bool) -> None:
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
        if only_if_stock and current and "GFWList" in current:
            continue  # already split-routing (or admin customized with it)
        if only_if_stock and current and "MATCH,PROXY" not in current:
            continue  # admin customized template: preserve
        bind.execute(
            sa.text("UPDATE client_templates SET content = :content WHERE id = :id"),
            {"content": content, "id": row_id},
        )


def upgrade() -> None:
    _set_default_clash_template(HB_CLASH_TEMPLATE, only_if_stock=True)


def downgrade() -> None:
    _set_default_clash_template(STOCK_CLASH_TEMPLATE, only_if_stock=False)

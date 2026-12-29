# PasarGuard 申请审核版（独立 fork 项目）

> 基于开源项目 [PasarGuard/panel](https://github.com/PasarGuard/panel)（AGPL-3.0）魔改的独立项目：
> 把「用户自助申请 + 管理员审核 + 设备槽管理」与 PasarGuard 整合到一起，
> 适合朋友/小团队内部共享节点：把申请链接发到群里，朋友自己注册，管理员后台点通过即可。
> 感谢 PasarGuard 原项目与社区的贡献；本 fork 遵循 AGPL-3.0，源码公开。

## 与官方 PasarGuard 的区别

官方版用户只能由管理员手动创建，设备限制靠客户端上报 HWID（FlClash 等客户端不上报，限不住也看不见）。
本版新增：

- **自助申请审核**：公开申请页 `/apply`（验证码 + IP 限流防刷），朋友填名字/联系方式提交，
  管理员在后台「申请审核」页通过/拒绝（侧边栏待审核徽标，可接 Telegram 通知）；
  通过后朋友凭查询码即可自助拿到订阅链接，无需管理员逐个发放。
- **设备槽管理**：每人默认 3 台设备（后台可按人调整），每台设备是独立子用户、独立凭据、独立订阅链接；
  朋友在 portal 页自助添加/移除设备，管理员可一键禁用单台、续期、停用整组。
  链接被拷到超额设备上也无法新增槽位，禁用后凭据立即失效——真限制，不依赖客户端上报。
- **设备可见性**：后台「用户设备」页逐台显示已用流量、最后活跃、最近真实拉取 IP
  （经节点绕回的 127.0.0.1/服务器自身 IP 自动跳过）、最近 10 次拉取历史（IP/客户端/时间）、
  当前在线 IP 与硬件 ID。v2rayA、FlClash 等客户端不上报 HWID，该栏会显示「客户端未上报」，
  属正常现象。**疑似分享检测**：同一设备 24 小时内出现 ≥3 个不同真实 IP 拉订阅，
  或 ≥2 个 IP 同时在线时标红并列出 IP（绕回记录不计，避免误报）。
  注意：当前在线 IP 依赖 xray core 配置开启统计，自建 core 时须包含
  `"stats": {}` 与 `"policy": {"levels": {"0": {"statsUserOnline": true, "statsUserUplink": true, "statsUserDownlink": true}}}`，
  缺了在线 IP 永远为空（官方默认 core 已带，手工建的 core 容易漏）。
- 默认到期 30 天、流量不限，均可在审核时或事后调整；环境变量见 `.env.example` 的 HB_ 段。
- **Clash 分流规则模板**：默认 Clash Meta 订阅自带分流组（选择节点、📺动画疯、
  🎮Steam 登录/下载默认直连、🎮Steam 商店/社区、Cloudflare、OneDrive、
  🎓学术网站默认直连、🇨🇳国内网站默认直连、🛑拦截广告、GFWList 走节点、兜底默认直连），
  国内流量不进隧道，省流量。Telegram 域名/DC IP 显式走节点（App 直连 IP 不走域名，
  GFWList 匹配不到）。国内直连多层互补：大厂服务/CDN 域名后缀显式直连（腾讯/微信
  qpic.cn、qlogo.cn、tc.qq.com、wx.qq.com，阿里、百度、字节、B站、网易、京东、拼多多、
  美团、滴滴、小米、华为、快手、知乎、微博、小红书、高德、12306/gov.cn/edu.cn、
  Apple 中国、银行/银联、携程/去哪儿等，direct 规则集漏的靠这层兜底）、
  GEOSITE,CN（MetaCubeX meta-rules-dat）、ACL4SSR ChinaDomain 规则集，
  再加 Loyalsoldier direct/cncidr 与 GEOIP,CN，全部排在 GFWList 之前。规则集来自
  [Loyalsoldier/clash-rules](https://github.com/Loyalsoldier/clash-rules)
  （gfw/direct/reject/proxy/private/cncidr/lancidr，经 jsDelivr CDN 每日自动更新），
  GeoIP/GeoSite 数据来自 MetaCubeX/meta-rules-dat。
  升级时只替换未被管理员改过的默认模板；管理员在后台改过的模板不会被覆盖，
  也可随时在后台「客户端模板」里自行修改。sing-box 订阅暂为官方默认模板，不含此分流。

## 外部节点合并（Clash + v2 双格式）

第三方节点存 `external_nodes` 表（Clash proxy dict 的 JSON，凭据只存面板 DB），
订阅生成时同一数据源同时渲染进 Clash YAML 与标准链接（v2rayNG/v2rayA 的
base64 订阅），两种格式不会不一致。支持 vless（tcp/ws/grpc、tls/reality）、
trojan、shadowsocks。管理员 API：`GET/POST /api/external-nodes`、
`PUT/DELETE /api/external-nodes/{id}`（nodes 权限），增删后订阅缓存自动清理。
注意：合并的外部节点对所有订阅用户可见可用，流量走外部节点本身。

## frps 穿透管理（可选）

后台「穿透管理」页整合 frps 管理：看 frpc 客户端在线状态、映射列表（域名/公网入口、
本地目标、连接数/今日流量，可展开详情）、映射台账与实际生效对照、加映射、登记现有
映射、编辑台账、端口白名单（allowPorts）、踢连接、清理离线记录。映射域名由宿主机
助手只读解析 Caddyfile 的 reverse_proxy 上游端口匹配（只返回域名→端口，不回传整份
配置；Caddyfile 路径可用助手环境变量 `CADDYFILE` 改）；无域名时显示公网 IP:远程端口
直连入口。frps API 不返回本地目标，已生效但未登记的映射点「登记」补本地 IP:端口进
台账后完整显示。穿透管理完整 CRUD：后台添加映射（名称/域名/本地 IP/本地端口/
远程端口/类型/备注，生成 frpc 片段）、编辑已有映射全部字段、删除台账；编辑涉及
frpc 侧配置（名称/类型/本地目标/远程端口）时生成更新后的 frpc 片段，贴回客户端并
重载才生效，页面会明确提示。

- frps 需开启 webServer 管理接口且**只绑 127.0.0.1** 并设强密码：
  `webServer.addr = "127.0.0.1"`、`webServer.port = 17500`、`webServer.user/password` 自设；
  同时建议配置 `allowPorts` 限制 frpc 可申请的远程端口。
- frps 官方 API 只能读状态与清理离线代理，不能改 allowPorts、重启 frps、开防火墙端口或断开
  在线连接。这些动作由宿主机小助手完成：把 `deploy/frp-helper/frp_helper.py` 装到 frps 宿主机，
  按 `deploy/frp-helper/frp-helper.service` 建 systemd 服务，环境文件 `/etc/frp/helper.env`
  写 `HB_FRP_HELPER_TOKEN=<随机强令牌>`（权限 600）。助手只绑 127.0.0.1:17501。
- 面板 `.env` 填 `HB_FRP_USERNAME / HB_FRP_PASSWORD`（frps webServer 凭据）、
  `HB_FRP_HELPER_TOKEN`（与助手一致）、`HB_FRP_SERVER_ADDR`（frps 公网地址，生成配置片段用），
  其余见 `.env.example` 的 HB_FRP_ 段。不填则穿透管理页报错，其余功能不受影响。
- **加映射的边界**：服务端不能单方面建映射。后台加映射是登记台账 + 放行防火墙端口 +
  生成 frpc 配置片段，必须把片段贴到客户端（NAS 等）的 frpc 配置并重载，映射才真正生效；
  台账与 frps 实际代理对照显示「已生效 / 未生效」。
- **踢连接的边界**：只断开当前连接（代理用户连接或 frpc 控制连接），frpc 会自动重连、
  映射不下线；要彻底下线需移除 frpc 侧配置或把端口移出白名单。

## 订阅域名 + 节点 IP 约定（重要）

- **订阅链接走域名**：`https://你的域名/...`，由反代 Host 自动拼装，申请通过页与 portal 页给出的都是域名链接。
- **节点服务器地址填 IP**：在后台 Host 配置里填服务器公网 IP，不要填订阅域名。
- 这样订阅拉取（HTTPS 域名）与节点连接（IP 直连）互不干扰，避免域名解析、代理套娃导致的冲突。

## 部署教程（Docker）

前置：一台 Linux 服务器、一个解析到本机的域名、Docker 与 Docker Compose。

```bash
git clone https://github.com/workroom2008/panel.git
cd panel
cp docker-compose.example.yml docker-compose.yml
cp .env.example .env          # 按注释修改，至少改 node 的 API_KEY
docker compose up -d
```

然后用 Caddy/Nginx 把域名反代到 `127.0.0.1:8000` 并启用 HTTPS，例如 Caddy：

```
sub.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

首次使用：打开 `https://你的域名/dashboard/` 按官方流程创建管理员；
在后台添加节点（node 容器）与 Host（**地址填服务器 IP**）、建好用户组；
把 `https://你的域名/apply` 发给朋友即可。

镜像：`ghcr.io/workroom2008/panel:hb-latest`（双架构 amd64/arm64，GitHub Actions 自动构建）。
从官方版迁移：换镜像重启即可，启动自动跑数据库迁移（只加新表），现有用户/节点/订阅不受影响；
回滚换回官方镜像即可。

## 申请审核使用流程

1. 管理员把申请链接 `https://你的域名/apply` 发到朋友群。
2. 朋友打开填名字、联系方式、备注，过验证码提交，保存页面给的查询码。
3. 管理员后台「申请审核」看到待审核（徽标提醒），点通过（可调设备数/到期天数）或拒绝。
4. 朋友凭查询码在申请页查询，通过后直接看到订阅链接与 portal 设备页链接；
   在 portal 页可添加设备（默认最多 3 台），每台复制各自的订阅链接导入客户端。
5. 管理员在「用户设备」页查看每台流量/IP/活跃，异常设备一键禁用。

## 协议与致谢

本项目是 [PasarGuard/panel](https://github.com/PasarGuard/panel) 的 fork，遵循 AGPL-3.0；
原项目文档见 https://docs.pasarguard.org 。魔改代码集中在 `app/routers/apply.py`、
`app/operation/apply.py` 与 dashboard 的 applications/portal-users 页面，便于跟随上游更新。

---

<p align="center">
  <a href="https://github.com/PasarGuard/panel" target="_blank" rel="noopener noreferrer">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://github.com/PasarGuard/PasarGuard.github.io/raw/main/public/logos/PasarGuard-white-logo.png">
      <img width="160" height="160" src="https://github.com/PasarGuard/PasarGuard.github.io/raw/main/public/logos/PasarGuard-black-logo.png">
    </picture>
  </a>
</p>

<h1 align="center">🛡️ PasarGuard</h1>

<p align="center">
    <strong>Unified & Censorship-Resistant Proxy Management Solution</strong>
</p>

---

<br/>
<p align="center">
    <a href="https://github.com/PasarGuard/panel/actions/workflows/build.yml" target="_blank">
        <img src="https://img.shields.io/github/actions/workflow/status/PasarGuard/panel/build.yml?style=flat-square" />
    </a>
    <a href="https://hub.docker.com/r/PasarGuard/panel" target="_blank">
        <img src="https://img.shields.io/docker/pulls/pasarguard/panel?style=flat-square&logo=docker" />
    </a>
    <a href="https://github.com/PasarGuard/panel/blob/main/LICENSE" target="_blank">
        <img src="https://img.shields.io/github/license/PasarGuard/panel?style=flat-square" />
    </a>
    <a href="https://t.me/Pasar_Guard" target="_blank">
        <img src="https://img.shields.io/badge/telegram-group-blue?style=flat-square&logo=telegram" />
    </a>
    <a href="https://github.com/PasarGuard/panel" target="_blank">
        <img src="https://img.shields.io/github/stars/PasarGuard/panel?style=social" />
    </a>
</p>

<p align="center">
 <a href="./README-fa.md">
 🇮🇷 فارسی
 </a>
  /
  <a href="./README-zh-cn.md">
 🇨🇳 简体中文
 </a>
   /
  <a href="./README-ru.md">
 🇷🇺 Русский
 </a>
</p>

<p align="center">
  <a href="https://github.com/PasarGuard/panel" target="_blank" rel="noopener noreferrer" >
    <img src="https://github.com/PasarGuard/PasarGuard.github.io/raw/main/public/logos/screenshot.png" alt="PasarGuard screenshots" width="600" height="auto">
  </a>
</p>

## 📋 Table of Contents

> **Quick Navigation** - Jump to any section below

-   [📖 Overview](#-overview)
    -   [🤔 Why using PasarGuard?](#-why-using-pasarguard)
        -   [✨ Features](#-features)
-   [🚀 Installation guide](#-installation-guide)
-   [📚 Documentation](#-documentation)
-   [💖 Donation](#-donation)

---

# 📖 Overview

> **What is PasarGuard?**

PasarGuard is a powerful proxy management tool that offers an intuitive and efficient interface for handling hundreds of proxy accounts. Built with Python and React.js it combines performance, scalability, and ease of use to simplify large-scale proxy management. It supports both [Xray-core](https://github.com/XTLS/Xray-core) and [WireGuard](https://www.wireguard.com/) for maximum performance.

---

## 🤔 Why using PasarGuard?

> **Simple, Powerful, Reliable**

PasarGuard is a user-friendly, feature-rich, and reliable proxy management tool. It allows you to create and manage multiple proxies for your users without the need for complex configuration. With its built-in web interface, you can easily monitor activity, modify settings, and control user access limits — all from one convenient dashboard.

---

### ✨ Features

<div align="left">

**🌐 Web Interface & API**
- Built-in **Web UI** dashboard
- Fully **REST API** backend
- **Multi-Node** support for infrastructure distribution

**🔐 Protocols & Security**
- Supports **Vmess**, **VLESS**, **Trojan**, **Shadowsocks**, **WireGuard** and **Hysteria2**
- **TLS** and **REALITY** support
- **Multi-protocol** for a single user

**👥 User Management**
- **Multi-user** on a single inbound
- **Multi-inbound** on a **single port** (fallbacks support)
- **Traffic** and **expiry date** limitations
- **Periodic** traffic limit (daily, weekly, etc.)
- **HWID/device limits** for hardware-bound access control

**🔗 Subscriptions & Sharing**
- **Subscription link** compatible with **V2ray**, **Clash** and **ClashMeta**
- Automated **Share link** and **QRcode** generator
- System monitoring and **traffic statistics**

**🛠️ Tools & Customization**
- Customizable xray configuration
- Integrated **Telegram Bot**
- **Command Line Interface (CLI)**
- **Multi-language** support
- **Multi-admin** support with **RBAC** for granular permissions and scoped access

</div>

---

# 🚀 Installation guide

> **Quick Start** - Get PasarGuard running in minutes

### For a quick setup, use the following commands based on your preferred database.

---

**TimescaleDB (Recommended):**
```bash
sudo bash -c "$(curl -fsSL https://github.com/PasarGuard/scripts/raw/main/pasarguard.sh)" @ install --database timescaledb
```

**SQLite:**
```bash
sudo bash -c "$(curl -fsSL https://github.com/PasarGuard/scripts/raw/main/pasarguard.sh)" @ install
```

**MySQL:**
```bash
sudo bash -c "$(curl -fsSL https://github.com/PasarGuard/scripts/raw/main/pasarguard.sh)" @ install --database mysql
```

**MariaDB:**
```bash
sudo bash -c "$(curl -fsSL https://github.com/PasarGuard/scripts/raw/main/pasarguard.sh)" @ install --database mariadb
```

**PostgreSQL:**
```bash
sudo bash -c "$(curl -fsSL https://github.com/PasarGuard/scripts/raw/main/pasarguard.sh)" @ install --database postgresql
```

### 📋 After installation:

<div align="left">

**📋 Watch the logs** (press `Ctrl+C` to stop)

**📁 Files are located at** `/opt/pasarguard`

**⚙️ Config file:** `/opt/pasarguard/.env` (see [Configuration](#-configuration) for details)

**💾 Data files:** `/var/lib/pasarguard`

**🔒 Important:** Dashboard requires SSL certificate for security
- Get SSL certificate: [Guide](https://docs.pasarguard.org/en/examples/issue-ssl-certificate)
- Access: `https://YOUR_DOMAIN:8000/dashboard/`

**🔗 For testing without domain:** Use SSH port forwarding (see below)

</div>

---

```bash
ssh -L 8000:localhost:8000 user@serverip
```

Then access: `http://localhost:8000/dashboard/`

> ⚠️ **Testing only** - You'll lose access when you close the SSH terminal.

### 🔧 Next Steps:

```bash
# Generate a one-time setup key for owner account setup
pasarguard cli generate-temp-key

# Use the key on the dashboard login page to create the owner account

# Get help
pasarguard --help
```



# 📚 Documentation

<div align="left">

**📖 Official Documentation** - Complete guides available in:

🇺🇸 **[English](https://docs.pasarguard.org/en)**

🇮🇷 **[فارسی](https://docs.pasarguard.org/fa)**

🇷🇺 **[Русский](https://docs.pasarguard.org/ru)**

🇨🇳 **[简体中文](https://docs.pasarguard.org/zh-cn)**

</div>

> **Contributing:** Help improve documentation on [GitHub](https://github.com/PasarGuard/PasarGuard.github.io)

---

# 💖 Donation

<div align="left">

> **Support PasarGuard Development**

If PasarGuard helps you, consider supporting its development:

[![Donate](https://img.shields.io/badge/Donate-Support%20Us-green?style=for-the-badge)](https://donate.pasarguard.org)

**Thank you for your support!** 💖

</div>

---

<p align="center">
  Made with ❤️ for Internet freedom
</p>


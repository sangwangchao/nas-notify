# NAS-Notify —— NAS 单容器多用户统一消息通知中心

`nas-notify` 是专为 NAS（群晖 DSM、飞牛 fnOS、Unraid、威联通、PVE/Docker 主机等）设计的单容器消息通知网关。接收 NAS 中各类应用与脚本推送的事件，通过 Jinja2 / JSONPath 模板转换为统一消息，再经灵活路由与主备故障转移分发至钉钉、微信、飞书等 15 种互联网渠道。

## 核心特性

- **开箱即用 15 种出站渠道**：
  - **钉钉**：群机器人 Webhook（加签 / 关键词，支持文本、Markdown、ActionCard）
  - **微信**：企业微信群机器人、**企业微信自建应用（内置 Token 缓存 + 自定义反代地址解决 NAS 动态公网 IP 白名单问题）**、Server酱（Turbo / Server酱³）、PushPlus、WxPusher
  - **飞书**：群机器人 Webhook（加签 / 关键词，支持文本、富文本、交互卡片）
  - **扩展渠道**：通用自定义 HTTP Webhook、邮件（SMTP）、Bark、Telegram Bot、ntfy、Gotify、Discord、Slack
- **代理与反代支持**：支持全局 HTTP/SOCKS5 代理，以及单渠道级“继承 / 强制直连 / 独立代理 / 自定义 API 反代基地址”覆盖。
- **NAS 应用零代码兼容与模板调试**：
  - 内置 **8 种第三方推送协议兼容入站**（Gotify、Bark、Server酱、钉钉/企微/飞书/Discord/Slack Webhook），让 Sonarr/Radarr、MoviePilot、青龙面板、Watchtower 等应用免写脚本直接填地址对接；
  - 内置群晖 DSM、Emby/Jellyfin、Uptime Kuma、Prometheus Alertmanager、Watchtower、GitHub/Gitea、通用 JSON 等 7 套预设模板，并提供**左右分栏在线 Payload 调试器与「应用接入中心」**。
- **路由规则与高可靠分发**：按来源端点、告警级别、标签、关键字正则匹配；支持多路并发分发、主备故障转移、指数退避重试与日志一键补发。
- **两级权限与数据加密**：管理员 + 普通用户角色隔离（普通用户可引用公共渠道但不暴露密钥），关闭开放注册，所有渠道密钥与代理凭据均在 SQLite 中加密存储，内置定时清理过期日志。

## NAS Docker Compose 快速部署

### 群晖 NAS 一键部署压缩包（推荐）

已内置群晖 Container Manager 专用打包脚本，可一键产出**免 Node / 免 apt-get 预编译部署包**（默认端口 `8099:8080`、相对挂载 `./data:/data`、内置国内 PyPI 加速）：

```bash
# 生成 dist/nas-notify-synology-v0.1.0.zip 与 .tar.gz（加 --rebuild 可同步重新编译前端与 SDK）
python scripts/pack-synology.py
# Windows 快捷命令: scripts\pack-synology.bat
```

上传 `.zip` 到群晖 File Station 解压后在 Container Manager「项目」中直接构建启动，详细图文步骤见 **[docs/synology_deploy.md](docs/synology_deploy.md)**。

### 通用 Docker Compose 源码部署

1. 将本仓库复制到 NAS 目录，或参考 `docker-compose.yml`：

```bash
docker compose up -d --build
```

2. 浏览器访问 `http://<NAS-IP>:8080`：
   - 首次访问将自动跳转至 `/setup` 引导创建首个管理员账号（也可通过环境变量 `INITIAL_ADMIN_USER` / `INITIAL_ADMIN_PASSWORD` 无头预设）。
   - 所有数据（SQLite 数据库 `nas_notify.db` 与自动生成的 `.secret_key`）持久化在宿主机 `./data` 目录。

> **备份提示**：迁移 NAS 时请完整备份 `./data` 目录（或固定环境变量 `APP_SECRET_KEY`），否则历史加密渠道配置将无法解密。

## API 快速调用示例

在 Web 管理台「API 密钥」页面创建个人 Token 后即可调用：

```bash
# POST JSON 推送
curl -X POST "http://<NAS-IP>:8080/api/v1/push" \
  -H "Authorization: Bearer nn_your_api_token" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "NAS 备份完成",
    "content": "每日 ZFS 快照已同步至异地存储。",
    "level": "info",
    "tags": ["nas", "backup"]
  }'

# GET 极简推送（适合路由器/极简脚本）
curl "http://<NAS-IP>:8080/api/v1/push?token=nn_your_api_token&title=磁盘提醒&content=检查完成"
```

## 本地开发与测试

```bash
# 后端测试
cd backend
python -m venv .venv
.venv/Scripts/activate   # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest -v

# 启动后端开发服务
uvicorn app.main:app --reload --port 8080

# 前端开发服务
cd frontend
npm install
npm run dev
```

## NAS 其他应用对接指南

支持四种方式将 NAS 上的其他容器、系统服务与自研代码接入本系统：
1. **应用内官方 SDK（Python / TypeScript 零依赖）**：支持标准安装包或直接从运行中的容器内网单文件拉取（`/sdk/python/nas_notify_sdk.py`、`/sdk/js/nas-notify-sdk.mjs`），详见 **[docs/sdk_guide.md](docs/sdk_guide.md)**；
2. **第三方协议兼容入口（`/compat/*`，零代码）**：模拟 Gotify / Bark / Server酱 / 钉钉 / 企微 / 飞书 / Discord / Slack 入站协议；
3. **自定义 Webhook 端点（`/hook/{endpoint_key}`）**：配合内置预设或 Jinja2/JSONPath 解析任意 JSON/表单；
4. **标准 REST API（`POST/GET /api/v1/push`）**：适合极简 Shell / 跨语言 HTTP 调用。

- Web 管理台内置 **「应用接入中心」**（`/integrations`），可一键生成容器内网地址（`http://nas-notify:8080`）与各应用配置代码。
- 完整的 Docker 网络互通配置、全部协议规范及主流 NAS 应用实战教程请参阅 **[docs/integration_guide.md](docs/integration_guide.md)**。

详细架构与表结构设计请参阅 [docs/technical_design.md](docs/technical_design.md)。

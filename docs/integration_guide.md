# NAS 应用接入 `nas-notify` 完整对接指南

本文档面向 NAS 用户与自托管服务管理员，说明如何将 NAS 上运行的其他 Docker 容器、系统服务（群晖 DSM / 飞牛 fnOS / Unraid / PVE）及定时脚本产生的消息，可靠地发送到 `nas-notify`，再由 `nas-notify` 统一路由转发至钉钉、微信（企微机器人/企微应用/Server酱/PushPlus/WxPusher）、飞书等互联网推送渠道。

> **提示**：你也可以直接登录 `nas-notify` Web 管理台，进入左侧 **「应用接入中心」**（`/integrations`），选择目标入站端点和地址模式，系统会自动为你生成所有协议的可一键复制地址与配置片段。

---

## 1. 3 步快速完成对接

1. **配置至少一个出站渠道**：进入「推送渠道」新增钉钉、企业微信、飞书或其他推送渠道，并点击「测试推送」确认畅通。
2. **配置路由规则**：进入「路由规则」新建一条规则（例如：兜底规则留空匹配条件，或按来源端点 / 告警级别 / 关键字分流），指定主渠道与备用故障转移渠道。
3. **获取入站凭证并填入目标 NAS 应用**：
   - **推荐（按应用精准路由）**：在「入站端点与调试」为每个 NAS 应用新建独立端点，获得唯一 `endpoint_key`；该凭证既可用于 `/hook/{endpoint_key}`，也可直接作为 Gotify / Bark / Server酱 / 钉钉 / 企微 / 飞书 / Discord / Slack 兼容入口的密钥。
   - **快捷（通用路由）**：在「API 密钥」生成个人 Token（`nn_...`），可用于标准 REST API `/api/v1/push` 以及全部 8 种第三方兼容协议入口。

---

## 2. NAS Docker 网络互通方案

外部应用发送消息前，需确保它能通过 HTTP 访问到 `nas-notify`（默认端口 `8080`）：

### 方案 A：同一 Docker 自定义桥接网络直连（容器间最推荐）

将 `nas-notify` 与其他需要发通知的容器（如 Emby、Sonarr、MoviePilot、青龙面板、Uptime Kuma）加入同一个自定义 Docker 网络，即可直接使用容器名 **`http://nas-notify:8080`** 互访，不依赖宿主机局域网 IP 变化，也不走外网。

1. 在 NAS 终端创建一次共享网络：
   ```bash
   docker network create nas-notify-net
   ```
2. 在 `nas-notify` 的 `docker-compose.yml` 中加入该网络：
   ```yaml
   services:
     nas-notify:
       image: nas-notify:latest
       container_name: nas-notify
       networks:
         - nas-notify-net
       ports:
         - "8080:8080"
       volumes:
         - ./data:/data

   networks:
     nas-notify-net:
       external: true
   ```
3. 在其他 NAS 容器（如 Sonarr / MoviePilot / 青龙面板）的 Compose 文件中同样声明 `networks: [nas-notify-net]`，然后在其通知配置中填写 `http://nas-notify:8080/...`。

### 方案 B：宿主机局域网 IP 访问

适用于宿主机原生服务（群晖 DSM、飞牛 fnOS、Unraid、Proxmox PVE、路由器）或采用 `host` 网络模式的容器：
- 直接访问 `http://<NAS局域网IP>:8080`（例如 `http://192.168.1.10:8080`）。
- 若开启了 NAS 防火墙，请放行局域网段对 `8080` 端口的入站访问。

### 方案 C：反向代理 HTTPS 域名访问

若目标应用强制要求 HTTPS（或位于异地设备），可通过 Nginx Proxy Manager / Caddy / 群晖反向代理将 `https://notify.yourdomain.com` 反代到 `http://127.0.0.1:8080`。

---

## 3. 接入方式选型决策表

| 接入方式 | 适用场景 | 鉴权凭证 | 优势 |
| :--- | :--- | :--- | :--- |
| **应用内直连 SDK**（Python / Node.js，零依赖） | 自己编写的 Python / TypeScript / Node.js 应用、定时任务与服务端 | `API Token` 或 `endpoint_key` + 可选 HMAC | 支持环境变量自动初始化、重试/静默容错、Python `logging.Handler` 与任务监控，详见 [docs/sdk_guide.md](sdk_guide.md) |
| **第三方协议兼容入口** (`/compat/*`) | 应用本身**内置**了 Gotify、Bark、Server酱、钉钉、企微、飞书、Discord 或 Slack 通知选项 | `endpoint_key` 或 `API Token` | **零代码、免写模板**，改个 URL 和 Token 即可直接通过应用自带的“测试通知” |
| **自定义 Webhook 端点** (`/hook/{endpoint_key}`) | 应用推送私有格式 JSON（如群晖 DSM、Emby/Jellyfin、Uptime Kuma、Alertmanager、GitHub/Gitea） | URL `endpoint_key` + 可选 Header / Query / HMAC-SHA256 | 内置 **7 套 NAS 预设模板** 与 **Jinja2 / JSONPath 在线调试器**，支持按条件过滤无效事件 |
| **标准 REST API** (`/api/v1/push`) | 自己编写的 Shell / Python / Go 脚本、Cron 定时任务、自研服务 | `API Token` (`nn_...`) | 字段最完整（支持 `level`、`tags`、`url`、`image_url`、显式 `channel_ids`、`?sync=true`） |

---

## 4. 标准入站接口规范

### 4.1 标准推送 API：`POST /api/v1/push`

- **鉴权方式**（任选其一）：
  - `Authorization: Bearer <API_TOKEN>`
  - `X-API-Key: <API_TOKEN>`
  - Query 参数 `?token=<API_TOKEN>`
- **同步等待开关**：默认异步返回 `202 Accepted`；附加 `?sync=true` 时同步等待所有渠道投递与故障转移完成，返回 `200 OK` 及最终状态（`success` / `partial` / `failed` / `no_route`）。

```bash
curl -X POST "http://nas-notify:8080/api/v1/push?sync=true" \
  -H "Authorization: Bearer nn_your_api_token" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "NAS 存储池健康告警",
    "content": "**存储池 1** 使用率已达 92%，请尽快清理归档数据。",
    "level": "warning",
    "format": "markdown",
    "tags": ["nas", "disk"],
    "url": "http://192.168.1.10:5000",
    "image_url": null,
    "channel_ids": null
  }'
```

> 若填写 `"channel_ids": [1, 2]` 则跳过路由规则直接推送至指定渠道 ID；省略或为 `null` 时按当前用户的路由规则自动匹配。

### 4.2 极简 GET 推送：`GET /api/v1/push`

适合路由器、极简 BusyBox Shell 或不支持构造 JSON Body 的设备：

```bash
curl -G "http://nas-notify:8080/api/v1/push" \
  --data-urlencode "token=nn_your_api_token" \
  --data-urlencode "title=每日备份完成" \
  --data-urlencode "content=ZFS 快照已同步至异地节点" \
  --data-urlencode "level=info" \
  --data-urlencode "tags=nas,backup"
```

### 4.3 自定义 Webhook 入站：`POST / GET /hook/{endpoint_key}`

- 在 Web 管理台「入站端点与调试」创建端点并选择预设模板（或编写 Jinja2 / JSONPath 表达式）。
- 支持 4 种可选附加鉴权：
  - `none`：仅依赖 32 位随机 `endpoint_key`
  - `token_header`：校验 `X-Webhook-Token` 或 `Authorization: Bearer <secret>`
  - `token_query`：校验 `?token=<secret>`
  - `hmac_sha256`：校验 `X-Hub-Signature-256` 或 `X-Signature-256`（格式 `sha256=<hex_digest>`）

---

## 5. 第三方协议兼容入站规范（`/compat/*`）

以下 8 种协议入口的密钥位置（`<KEY>`）**均同时支持**填入：
- 某个入站端点的 **`endpoint_key`**（推荐：继承该端点的默认标签与级别，并按来源端点命中专属路由规则）；
- 或个人 **`API Token`**（`nn_...`，走用户通用路由规则）。

所有接口均支持附加 `?sync=true` 同步等待投递结果。

### 5.1 Gotify 兼容协议

- **Server URL**：`http://nas-notify:8080/compat/gotify`
- **推送端点**：`POST /compat/gotify/message`
- **健康/版本探活**：`GET /compat/gotify/health`、`GET /compat/gotify/version`
- **鉴权**：`?token=<KEY>`、`X-Gotify-Key: <KEY>` 或 `Authorization: Bearer <KEY>`
- **优先级映射**：`0-3 → debug`，`4-5 → info`，`6-7 → warning`，`8-9 → error`，`10+ → critical`

```bash
curl -X POST "http://nas-notify:8080/compat/gotify/message?token=<KEY>" \
  -H "Content-Type: application/json" \
  -d '{"title":"Sonarr 告警","message":"索引器连接超时","priority":8}'
```

### 5.2 Bark 兼容协议

- **Server URL**：`http://nas-notify:8080/compat/bark`
- **支持 3 种调用方式**：
  1. `POST /compat/bark/push`（JSON：`device_key`, `title`, `body`, `group`, `url`, `icon`, `level`）
  2. `GET / POST /compat/bark/<KEY>/<标题>/<正文>?group=nas&url=...`
  3. `GET / POST /compat/bark/<KEY>/<正文>?title=...&group=nas`
- **中断级别映射**：`critical → critical`，`timeSensitive → warning`，`passive → debug`，`active → info`

```bash
curl -X POST "http://nas-notify:8080/compat/bark/push" \
  -H "Content-Type: application/json" \
  -d '{"device_key":"<KEY>","title":"下载完成","body":"电影已入库","group":"media"}'
```

### 5.3 Server酱 兼容协议

- **推送端点**：`POST / GET /compat/serverchan/<KEY>.send`
- **参数**：`title`（或 `text`）、`desp`（Markdown 正文）、`short`

```bash
curl -X POST "http://nas-notify:8080/compat/serverchan/<KEY>.send" \
  -H "Content-Type: application/json" \
  -d '{"title":"签到完成","desp":"今日任务全部成功。"}'
```

### 5.4 钉钉群机器人 Webhook 兼容

- **推送端点**：`POST /compat/dingtalk/robot/send?access_token=<KEY>`
- **支持格式**：`text`、`markdown`、`link`、`actionCard`、`feedCard`；返回 `{"errcode": 0, "errmsg": "ok"}`。

### 5.5 企业微信群机器人 Webhook 兼容

- **推送端点**：`POST /compat/wecom/cgi-bin/webhook/send?key=<KEY>`
- **支持格式**：`text`、`markdown`、`news`、`template_card`；返回 `{"errcode": 0, "errmsg": "ok"}`。

### 5.6 飞书群机器人 Webhook 兼容

- **推送端点**：`POST /compat/feishu/open-apis/bot/v2/hook/<KEY>`
- **支持格式**：`text`、`post`、`interactive` 卡片；返回 `{"code": 0, "msg": "success", "StatusCode": 0, "StatusMessage": "success"}`。

### 5.7 Discord Webhook 兼容

- **推送端点**：
  - `POST /compat/discord/api/webhooks/<KEY>`
  - `POST /compat/discord/api/webhooks/100000/<KEY>`（适配校验两段路径格式的客户端）
- **支持格式**：`content`、`embeds[]`（自动提取标题、正文、字段、链接、图片，并根据红色/橙色颜色码推断 `error`/`warning`）；默认返回 `204 No Content`（带 `?wait=true` 时返回 `200` JSON）。

### 5.8 Slack Incoming Webhook 兼容

- **推送端点**：
  - `POST /compat/slack/services/<KEY>`
  - `POST /compat/slack/services/T00/B00/<KEY>`（适配校验三段路径格式的客户端）
- **支持格式**：`text`、`blocks`、`attachments`（及传统表单 `payload=` 编码）；返回 `200 OK` 纯文本 `ok`。

---

## 6. 主流 NAS 应用实战对接示例

以下示例中，容器同网段使用 `http://nas-notify:8080`，宿主机原生系统请替换为 `http://<NAS-IP>:8080`。

### 6.1 群晖 DSM 系统通知
1. 在 `nas-notify` 「入站端点与调试」新建端点，预设模板选择 **「群晖 DSM Webhook」**，复制生成的 `/hook/<endpoint_key>`。
2. 打开群晖 **控制面板 → 通知设置 → Webhook → 新增**：
   - 供应商：自定义
   - Webhook URL：`http://<NAS-IP>:8080/hook/<endpoint_key>`
   - HTTP 方法：`POST`，Content-Type：`application/json`
   - 请求正文：`{"title": "群晖 DSM 通知", "text": "@@TEXT@@"}`
3. 点击群晖界面的「发送测试消息」即可在 `nas-notify` 日志与目标微信/钉钉/飞书收到推送。

### 6.2 Emby / Jellyfin
1. 在 `nas-notify` 新建入站端点，预设模板选择 **「Emby / Jellyfin 媒体通知」**（已内置自动过滤高频 `playback.progress` 进度事件）。
2. 在 Emby / Jellyfin 后台安装并打开 **Webhook** 插件，添加目的地 URL 为 `http://nas-notify:8080/hook/<endpoint_key>`，勾选需要关注的事件（如新媒体入库、用户登录等）。

### 6.3 Sonarr / Radarr / Prowlarr（Gotify 零代码对接）
1. 打开应用 **Settings → Connect → `+` → Gotify**。
2. 填写参数：
   - **Gotify Server**：`http://nas-notify:8080/compat/gotify`
   - **App Token**：填入对应入站端点的 `<endpoint_key>`（或个人 API Token）
   - **Priority**：按需选择（例如 5 为常规，8 为告警）
3. 点击 **Test** 出现绿色对勾后保存。

### 6.4 qBittorrent / Transmission 下载完成通知
打开 qBittorrent **设置 → 下载 → 勾选「Torrent 完成时运行外部程序」**，填入以下一行命令（使用 Bark 兼容入口）：

```bash
curl -sS -X POST "http://nas-notify:8080/compat/bark/push" \
  -H "Content-Type: application/json" \
  -d "{\"device_key\":\"<endpoint_key>\",\"title\":\"qBittorrent 下载完成\",\"body\":\"名称: %N\\n分类: %L\\n大小: %Z bytes\",\"group\":\"qbittorrent\"}"
```

### 6.5 MoviePilot
在 MoviePilot 通知渠道中，任选以下一种即可把所有入库/订阅消息收口到 `nas-notify`：
- **Bark 方式**：
  - `BARK_SERVER`：`http://nas-notify:8080/compat/bark`
  - `BARK_KEY`：`<endpoint_key>`
- **企业微信机器人 Webhook 方式**：
  - Webhook 地址：`http://nas-notify:8080/compat/wecom/cgi-bin/webhook/send?key=<endpoint_key>`

### 6.6 青龙面板 (QingLong)
在青龙面板 **配置文件 (`config.sh`)** 或 **环境变量** 中配置 Gotify 或 Bark（任选其一）：

```bash
# 方式一：Gotify（推荐，支持标题和优先级）
export GOTIFY_URL="http://nas-notify:8080/compat/gotify"
export GOTIFY_TOKEN="<endpoint_key>"
export GOTIFY_PRIORITY="5"

# 方式二：Bark
export BARK_PUSH="http://nas-notify:8080/compat/bark/<endpoint_key>"

# 方式三：Server酱
# 若脚本支持自定义 Server酱地址，可指向 http://nas-notify:8080/compat/serverchan/<endpoint_key>.send
```

### 6.7 Uptime Kuma
- **方式一（推荐，自动识别 UP / DOWN 告警级别）**：在 `nas-notify` 创建预设为 **「Uptime Kuma 监控告警」** 的端点，在 Uptime Kuma 通知中选 **Webhook**，Post URL 填 `http://nas-notify:8080/hook/<endpoint_key>`。
- **方式二（Gotify）**：在 Uptime Kuma 通知中选 **Gotify**，Server URL 填 `http://nas-notify:8080/compat/gotify`，Token 填 `<endpoint_key>`。

### 6.8 Watchtower（Docker 镜像自动更新）
在 Watchtower 容器的 `environment` 中配置 Shoutrrr Gotify URL：

```yaml
environment:
  - WATCHTOWER_NOTIFICATIONS=shoutrrr
  - WATCHTOWER_NOTIFICATION_URL=gotify://nas-notify:8080/compat/gotify/<endpoint_key>?disabletls=yes
```

> 若通过 HTTPS 反代访问，去掉 `?disabletls=yes` 即可。

### 6.9 Prometheus Alertmanager / GitHub / Gitea
1. 在 `nas-notify` 新建入站端点，预设分别选择 **「Prometheus Alertmanager」** 或 **「GitHub / Gitea 仓库事件」**。
2. Alertmanager `receivers` 配置：
   ```yaml
   receivers:
     - name: nas-notify
       webhook_configs:
         - url: "http://nas-notify:8080/hook/<endpoint_key>"
           send_resolved: true
   ```
3. GitHub / Gitea 仓库 **Settings → Webhooks**：Payload URL 填 `https://notify.yourdomain.com/hook/<endpoint_key>`，Content type 选 `application/json`；若配置了 Secret，在 `nas-notify` 对应端点将鉴权设为 `hmac_sha256` 并填入相同 Secret。

### 6.10 自定义 Python / Shell 脚本

**Python（零第三方依赖）**：
```python
import json
import urllib.request

def send_nas_notify(title: str, content: str, level: str = "info", tags: list[str] | None = None):
    payload = {
        "title": title,
        "content": content,
        "level": level,
        "tags": tags or ["script"],
    }
    req = urllib.request.Request(
        "http://nas-notify:8080/api/v1/push",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer nn_your_api_token",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")
```

---

## 7. 常见排障清单

| 现象 | 常见原因 | 解决方法 |
| :--- | :--- | :--- |
| 容器内请求 `http://nas-notify:8080` 报 `Could not resolve host` | 两个容器不在同一个自定义 Docker 桥接网络（默认 `bridge` 网络不支持容器名 DNS 解析） | 执行 `docker network create nas-notify-net` 并将两边容器都接入该网络，或改用宿主机局域网 IP |
| 接口返回 `200` / `202`，但微信/钉钉没收到消息，日志显示 **`未命中路由 (no_route)`** | 当前用户没有匹配的启用状态「路由规则」 | 进入「路由规则」新建一条兜底规则（匹配条件留空）或检查来源端点/级别条件是否过严 |
| 兼容接口返回 `401 Unauthorized` | 传入的 `endpoint_key` 或 `API Token` 拼写错误、多带了空格、或 Token 已吊销/过期 | 在「应用接入中心」直接复制完整地址并校验 Token 状态 |
| 兼容接口返回 `403 Forbidden` | 对应的入站端点已被停用 | 前往「入站端点与调试」重新启用该端点 |
| 自定义 Webhook 解析出的内容不符合预期 | 第三方应用的真实 JSON 结构与模板字段名有差异 | 先在「推送记录」抽屉查看原始入站 Payload，再复制到「入站端点 → 在线调试」微调 Jinja2 / JSONPath 模板 |

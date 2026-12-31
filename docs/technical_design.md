# NAS 统一消息通知中心（`nas-notify`）技术设计方案

## 1. 系统概述与总体架构

`nas-notify` 是一个面向家庭与团队 NAS 环境设计的**单容器 Docker 多用户消息通知中心**。它负责统一承接 NAS 中各类应用与脚本产生的事件通知，通过可配置的解析模板转化为标准内部消息，并依据路由规则与主备故障转移策略，可靠地分发至钉钉、微信（企微机器人 / 企微应用 / 第三方微信服务）、飞书及其他主流互联网推送渠道。

### 1.1 系统逻辑架构

```mermaid
flowchart LR
    subgraph Inbound["入站来源 (NAS 生态)"]
        A1["NAS 系统告警 (群晖/fnOS/PVE)"]
        A2["影音与下载 (Emby/Jellyfin/qB)"]
        A3["运维与自托管 (Uptime Kuma/Watchtower)"]
        A4["自定义脚本 (Shell/Python/Cron)"]
    end

    subgraph Core["nas-notify 单容器服务 (FastAPI + Vue 3 SPA)"]
        direction TB
        GW["统一入站网关 (/api/v1/push & /hook/{key})"]
        PE["模板解析引擎 (Jinja2 沙箱 + JSONPath + 预设库)"]
        RE["路由匹配引擎 (来源/级别/标签/关键字)"]
        DE["异步分发与故障转移引擎 (退避重试 + 主备切换)"]
        PR["网络代理与反代解析器 (全局/单渠道 HTTP & SOCKS5)"]
        UI["Vue 3 Web 管理台 (静态托管 + 在线调试器)"]
        DB[("SQLite WAL (/data/nas_notify.db)")]
        SEC["密钥加密层 (HKDF + Fernet)"]
    end

    subgraph Outbound["出站互联网渠道 (插件化 Channel Registry)"]
        C1["钉钉群机器人"]
        C2["微信体系 (企微机器人/企微应用反代/Server酱/PushPlus/WxPusher)"]
        C3["飞书群机器人"]
        C4["扩展渠道 (Webhook/SMTP/Bark/Telegram/ntfy/Gotify/Discord/Slack)"]
    end

    A1 & A2 & A3 & A4 --> GW
    GW --> PE
    PE --> RE
    RE --> DE
    DE --> PR
    PR --> C1 & C2 & C3 & C4
    UI <--> DB
    GW & DE <--> DB
    DB <--> SEC
```

### 1.2 技术栈选型

| 层级 | 选型 | 选型理由 |
| :--- | :--- | :--- |
| **后端框架** | Python 3.12 + FastAPI + Uvicorn | 异步高性能、自动 OpenAPI 文档、与 Pydantic 深度契合、模板及脚本生态完善 |
| **数据存储** | SQLite 3（WAL 模式）+ SQLAlchemy 2.0 (async) + `aiosqlite` + Alembic | 单文件持久化至 `/data`，零外部数据库运维成本，满足 NAS 中低并发场景 |
| **HTTP 与代理** | `httpx` + `httpx[socks]` + `aiosmtplib` | 原生异步 HTTP/2 与 HTTP/SOCKS5 代理支持，支持单请求自定义超时与反代基地址 |
| **模板解析** | `Jinja2` (`SandboxedEnvironment`) + `jsonpath-ng` | 安全沙箱隔离防止模板注入，灵活提取任意第三方 Webhook JSON/Form 字段 |
| **安全与加密** | `argon2-cffi`（密码哈希）、`PyJWT`（会话令牌）、`cryptography`（Fernet 加密） | 行业标准加密方案，确保 SQLite 中渠道密钥、代理凭据和 Token 密文落盘 |
| **前端框架** | Vue 3 (`<script setup>`) + TypeScript + Vite + Tailwind CSS + Pinia | 轻量高效、开发体验流畅、全中文现代管理台，构建后直接由 FastAPI 静态托管 |
| **容器部署** | 多阶段 `Dockerfile`（Node 22 构建 -> Python 3.12 Slim 运行），支持 `amd64`/`arm64` | 单镜像单容器，内存占用低（空闲约 80-120MB），适合主流 x86/ARM NAS |

---

## 2. 项目目录结构

```text
nas-notify/
├── Dockerfile                      # 多阶段构建（前端编译 + 后端运行时）
├── docker-compose.yml              # NAS 开箱即用编排文件
├── .env.example                    # 环境变量说明模板
├── README.md                       # 部署与快速接入文档
├── backend/
│   ├── pyproject.toml              # Python 依赖与工具配置
│   ├── alembic.ini                 # 数据库迁移配置
│   ├── alembic/                    # Alembic 迁移脚本目录
│   ├── tests/                      # pytest 单元与集成测试
│   └── app/
│       ├── main.py                 # FastAPI 入口、生命周期、静态文件托管
│       ├── config.py               # 环境变量与路径配置（/data 等）
│       ├── core/
│       │   ├── database.py         # 异步 SQLite 引擎、WAL Pragma 初始化
│       │   ├── security.py         # Argon2 密码、JWT、Fernet 密钥派生与加解密
│       │   ├── http_client.py      # 代理与反代感知的 httpx 客户端工厂
│       │   └── scheduler.py        # 轻量 asyncio 后台任务（日志自动清理）
│       ├── models/                 # SQLAlchemy ORM 模型
│       │   ├── user.py
│       │   ├── channel.py
│       │   ├── endpoint.py
│       │   ├── rule.py
│       │   ├── message.py
│       │   ├── token.py
│       │   └── setting.py
│       ├── schemas/                # Pydantic v2 请求/响应 DTO
│       ├── api/
│       │   ├── deps.py             # 鉴权依赖（Admin/User/API Token/Init Guard）
│       │   └── v1/
│       │       ├── system.py       # 系统状态、健康检查、首次初始化
│       │       ├── auth.py         # 登录、个人信息、改密
│       │       ├── push.py         # 统一推送 API (/api/v1/push)
│       │       ├── hook.py         # 入站 Webhook (/hook/{endpoint_key})
│       │       ├── channels.py     # 渠道 CRUD、类型元数据、连通性测试
│       │       ├── endpoints.py    # 入站端点 CRUD、预设列表、在线模板调试
│       │       ├── rules.py        # 路由规则 CRUD 与排序
│       │       ├── logs.py         # 消息与投递日志查询、一键补发、仪表盘统计
│       │       ├── tokens.py       # 个人 API Token 管理
│       │       └── admin.py        # 管理员：用户管理、全局设置、手工清理日志
│       ├── services/
│       │   ├── parser.py           # Jinja2 沙箱 + JSONPath Webhook 解析器
│       │   ├── router.py           # 路由规则匹配引擎
│       │   ├── dispatcher.py       # 异步分发、指数退避重试与主备故障转移引擎
│       │   └── cleanup.py          # 过期日志清理服务
│       ├── channels/               # 插件化出站渠道实现
│       │   ├── base.py             # BaseChannel 抽象基类与 SendResult 模型
│       │   ├── registry.py         # 渠道自动注册表与元数据导出
│       │   ├── dingtalk.py         # 钉钉群机器人
│       │   ├── wecom_webhook.py    # 企业微信群机器人
│       │   ├── wecom_app.py        # 企业微信自建应用（含 Token 缓存与反代）
│       │   ├── wechat_third.py     # Server酱 / PushPlus / WxPusher
│       │   ├── feishu.py           # 飞书群机器人
│       │   ├── custom_webhook.py   # 通用自定义 HTTP Webhook
│       │   ├── smtp.py             # 邮件 SMTP
│       │   ├── bark.py             # Bark
│       │   ├── telegram.py         # Telegram Bot
│       │   ├── ntfy.py             # ntfy
│       │   ├── gotify.py           # Gotify
│       │   ├── discord.py          # Discord Webhook
│       │   └── slack.py            # Slack Webhook
│       └── presets/
│           └── webhook_presets.py  # 常见 NAS 应用入站解析预设模板库
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.ts
    └── src/
        ├── main.ts
        ├── router/                 # 路由与初始化/登录/管理员守卫
        ├── stores/                 # Pinia 状态（auth、system）
        ├── api/                    # 后端 API 封装
        ├── types/                  # TypeScript 接口定义
        ├── components/             # 通用表单、动态渠道字段、日志抽屉、Payload 调试器
        └── views/                  # 业务页面（Setup/Login/Dashboard/Channels/Endpoints/Rules/Logs/Tokens/Admin）
```

---

## 3. 数据库设计（SQLite）

### 3.1 ER 关系图

```mermaid
erDiagram
    users ||--o{ channels : "owns"
    users ||--o{ inbound_endpoints : "owns"
    users ||--o{ routing_rules : "owns"
    users ||--o{ api_tokens : "owns"
    users ||--o{ messages : "owns"
    inbound_endpoints ||--o{ messages : "receives"
    messages ||--o{ delivery_logs : "dispatches"
    routing_rules ||--o{ delivery_logs : "matches"
    channels ||--o{ delivery_logs : "delivers_via"

    users {
        int id PK
        string username UK
        string password_hash
        string role "admin | user"
        bool is_active
        datetime created_at
    }

    channels {
        int id PK
        int owner_id FK
        string name
        string type "dingtalk_webhook | wecom_app | ..."
        bool is_public "仅管理员可设为 true"
        bool enabled
        text config_encrypted "Fernet 密文 JSON"
        string proxy_mode "inherit | none | custom"
        text proxy_url_encrypted "Fernet 密文"
        string custom_base_url "自定义反代基地址"
        datetime created_at
    }

    inbound_endpoints {
        int id PK
        int owner_id FK
        string name
        string endpoint_key UK "32位随机安全串"
        string auth_type "none | token_header | token_query | hmac_sha256"
        text auth_secret_encrypted
        string preset_type "generic_json | synology_dsm | ..."
        text parse_template_json "Jinja2/JSONPath 映射规则"
        string default_level
        text default_tags_json
        bool enabled
        datetime created_at
    }

    routing_rules {
        int id PK
        int owner_id FK
        string name
        int priority "数值越小优先级越高"
        bool enabled
        bool stop_on_match
        text match_conditions_json "来源/级别/标签/关键字"
        text targets_json "目标组与主备故障转移链"
        datetime created_at
    }

    api_tokens {
        int id PK
        int owner_id FK
        string name
        string token_prefix "前8位用于展示"
        string token_hash UK "SHA-256"
        bool enabled
        datetime last_used_at
        datetime expires_at
        datetime created_at
    }

    messages {
        int id PK
        int owner_id FK
        string source_type "api | webhook | test"
        int endpoint_id FK
        text raw_payload_json
        string title
        text content
        string level "debug|info|warning|error|critical"
        string format "text | markdown"
        text tags_json
        string url
        string image_url
        string status "pending | success | partial | failed"
        datetime created_at
    }

    delivery_logs {
        int id PK
        int message_id FK
        int owner_id FK
        int rule_id FK
        int channel_id FK
        string channel_name_snapshot
        string channel_type
        bool is_fallback
        int attempt_count
        string status "pending | success | failed"
        text request_summary_json "脱敏后的请求摘要"
        int response_status
        text response_body
        text error_message
        int duration_ms
        datetime created_at
        datetime finished_at
    }

    system_settings {
        string key PK
        text value_text
        bool is_secret
        datetime updated_at
    }
```

### 3.2 关键 JSON 字段结构规范

#### 1) `routing_rules.match_conditions_json`
```json
{
  "endpoint_ids": [1, 2],
  "source_types": ["webhook", "api"],
  "levels": ["warning", "error", "critical"],
  "tags_any": ["nas", "disk"],
  "tags_all": [],
  "keyword_regex": "(RAID|SMART|磁盘异常)"
}
```
- 空数组或未填写的维度默认视为“不限制”；已填写的多个维度之间为 **AND** 关系。

#### 2) `routing_rules.targets_json`（同时支持多路并发 + 主备故障转移）
```json
[
  {
    "primary_channel_id": 1,
    "fallback_channel_ids": [2, 3],
    "max_retries": 3
  },
  {
    "primary_channel_id": 5,
    "fallback_channel_ids": [],
    "max_retries": 2
  }
]
```
- 数组中每一项代表一个**独立的目标组**，不同目标组之间**并发发送**（例如同时发给“钉钉主备组”和“邮件备份组”）。
- 单个目标组内：先发送给 `primary_channel_id`，若重试 `max_retries` 次后仍失败，按顺序自动故障转移至 `fallback_channel_ids`，直到其中一个成功或全部耗尽。

#### 3) `inbound_endpoints.parse_template_json`
```json
{
  "filter_expr": "{{ payload.Event != 'playback.progress' }}",
  "title": "[Emby] {{ payload.Title | default('系统通知') }}",
  "content": "**事件**: {{ payload.Event }}\n**详情**: {{ payload.Description | default(payload | tojson) }}",
  "level": "{{ 'error' if 'fail' in (payload.Event | lower) else 'info' }}",
  "format": "markdown",
  "tags": ["emby", "{{ payload.Event | default('event') }}"],
  "url": "{{ payload.Item.Url | default('') }}",
  "image_url": "{{ payload.Item.ImageUrl | default('') }}"
}
```

### 3.3 SQLite 性能与可靠性配置

- 启动时强制执行：
  - `PRAGMA journal_mode = WAL;`（读写并发不阻塞）
  - `PRAGMA synchronous = NORMAL;`（兼顾掉电安全与写入性能）
  - `PRAGMA foreign_keys = ON;`（外键约束与级联清理）
  - `PRAGMA busy_timeout = 5000;`
- 关键索引：`messages(owner_id, created_at DESC)`、`delivery_logs(message_id)`、`delivery_logs(owner_id, created_at DESC)`、`inbound_endpoints(endpoint_key)`、`api_tokens(token_hash)`。

---

## 4. 核心引擎设计

### 4.1 统一内部消息模型（`NormalizedMessage`）

所有入站消息（无论是 REST API 还是第三方 Webhook）在进入路由层之前均标准化为：

```python
class NormalizedMessage(BaseModel):
    title: str = ""
    content: str
    level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    format: Literal["text", "markdown"] = "markdown"
    tags: list[str] = Field(default_factory=list)
    url: str | None = None
    image_url: str | None = None
    source_name: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    extra: dict[str, Any] = Field(default_factory=dict)
```

### 4.2 入站 Webhook 解析引擎与预设模板库

1. **安全沙箱**：使用 `jinja2.sandbox.SandboxedEnvironment` 禁用危险属性访问，注入受控上下文变量：`payload`（解析后的 JSON / Form 字典）、`raw_body`（原始文本）、`headers`（小写键名字典）、`query`（查询参数字典）。
2. **自定义过滤器**：
   - `jsonpath(expr)`：通过 `jsonpath-ng` 抽取深层嵌套字段
   - `fromjson` / `tojson`：字符串与 JSON 互转
   - `truncate_text(length)`：截断过长内容，防止渠道字数超限
3. **过滤丢弃机制**：当配置了 `filter_expr` 且渲染结果为假值（`false` / `0` / 空串）时，直接返回 `200 OK`（标记为 `ignored`），不触发路由推送（适用于忽略无意义的保活心跳或播放进度事件）。
4. **首期内置预设模板库**：
   - `generic_json`（通用 JSON：自动识别 `title`/`subject`、`content`/`message`/`text`/`body`、`level`/`severity`）
   - `synology_dsm`（群晖 DSM 自定义 Webhook 文本与表单参数）
   - `emby_jellyfin`（Emby / Jellyfin 新片入库、登录、转码与播放告警）
   - `uptime_kuma`（服务宕机/恢复状态与响应耗时）
   - `alertmanager`（Prometheus Alertmanager `alerts[]` 批量摘要格式化）
   - `watchtower`（Docker 镜像更新摘要）
   - `github_gitea`（Push / Release / Issue / Workflow 失败通知）

### 4.3 路由、重试与主备故障转移流程

```mermaid
sequenceDiagram
    participant App as NAS 应用/脚本
    participant API as 入站网关
    participant Parser as 解析引擎
    participant Router as 路由引擎
    participant Disp as 异步分发引擎
    participant Primary as 主渠道
    participant Backup as 备用渠道
    participant DB as SQLite

    App->>API: POST /hook/{endpoint_key} 或 /api/v1/push
    API->>Parser: 鉴权并解析为 NormalizedMessage
    Parser->>DB: 写入 messages (status=pending)
    API->>Router: 匹配归属用户的启用规则 (按 priority 升序)
    Router-->>API: 返回目标组列表 (target_groups)
    API-->>App: 立即返回 202 Accepted (携带 message_id; ?sync=true 则同步等待)

    par 并发执行各目标组
        Disp->>Primary: 尝试发送 (第 1..N 次, 指数退避 1s/2s/4s)
        alt 主渠道成功
            Primary-->>Disp: 200 OK
            Disp->>DB: 记录 delivery_log (status=success)
        else 主渠道最终失败 (或遇到不可重试的 4xx)
            Primary-->>Disp: Error
            Disp->>DB: 记录 delivery_log (status=failed, attempt_count=N)
            loop 依次尝试 fallback_channel_ids
                Disp->>Backup: 故障转移发送 (is_fallback=true)
                alt 备用渠道成功
                    Backup-->>Disp: 200 OK
                    Disp->>DB: 记录 delivery_log (status=success, is_fallback=true)
                else 备用渠道失败
                    Backup-->>Disp: Error
                    Disp->>DB: 记录 delivery_log (status=failed, is_fallback=true)
                end
            end
        end
    end

    Disp->>DB: 汇总更新 messages.status (success / partial / failed)
```

- **智能重试策略**：
  - 网络超时、连接重置、HTTP `429` / `5xx` 触发指数退避重试（`1s -> 2s -> 4s`）。
  - 明确的业务配置错误（如无效 Token、加签错误、HTTP `400`/`401`/`403`）标记 `retryable=False`，**立即停止重试并直接触发备用渠道故障转移**，减少无效等待。
- **一键手动补发**：支持对单条 `delivery_log`（原渠道重发）或整条 `message`（重新匹配路由或重发失败目标）触发补发，保留完整历史轨迹。

### 4.4 插件化出站渠道体系（15 种内置渠道）

所有渠道均实现统一的 `BaseChannel` 抽象基类：

```python
class BaseChannel(ABC):
    channel_type: str
    display_name: str
    category: Literal["domestic", "international", "generic"]
    config_model: type[BaseModel]       # 驱动参数校验与前端动态表单生成
    secret_fields: set[str]             # 落盘加密 & API 返回脱敏的字段名
    supports_custom_base_url: bool = False
    default_base_url: str | None = None

    @abstractmethod
    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult: ...
```

| 渠道类型 (`type`) | 名称 | 核心配置项（加粗为加密字段） | 支持消息格式 | 代理 / 反代说明 |
| :--- | :--- | :--- | :--- | :--- |
| `dingtalk_webhook` | 钉钉群机器人 | **webhook_url** / **access_token**、**secret**（HMAC-SHA256 加签）、keyword、at_mobiles、is_at_all | text / markdown / actionCard | 支持全局/独立代理 |
| `wecom_webhook` | 企业微信群机器人 | **webhook_key**、mentioned_list | text / markdown / news | 支持全局/独立代理 |
| `wecom_app` | 企业微信自建应用 | corpid、**corpsecret**、agentid、touser、toparty | text / markdown / textcard | **内置 `access_token` 内存缓存 + 自动刷新；支持自定义反代基地址**（默认 `https://qyapi.weixin.qq.com`） |
| `serverchan` | Server酱 | **send_key**、version（Turbo / Server酱³）、channel | markdown | 支持全局/独立代理 |
| `pushplus` | PushPlus | **token**、topic、template（markdown/html/txt）、channel | markdown / html / text | 支持全局/独立代理 |
| `wxpusher` | WxPusher | **app_token**、uids、topic_ids | markdown / html / text | 支持全局/独立代理 |
| `feishu_webhook` | 飞书群机器人 | **webhook_url**、**secret**（HMAC-SHA256 加签） | text / post / interactive 卡片 | 支持全局/独立代理 |
| `custom_webhook` | 通用自定义 Webhook | url、method、headers_json、**auth_header**、body_template（Jinja2）、content_type | 任意 JSON/Form/Text | 支持全局/独立代理 |
| `smtp` | 邮件（SMTP） | host、port、use_tls/starttls、username、**password**、from_addr、to_addrs | text / html（Markdown 自动转 HTML） | 直连 SMTP |
| `bark` | Bark（iOS） | server_url（默认 `https://api.day.app`）、**device_key**、group、sound、icon | 标题 + 正文 + 跳转 URL | 支持自定义自建 Bark 地址与代理 |
| `telegram` | Telegram Bot | **bot_token**、chat_id、parse_mode（MarkdownV2 / HTML）、disable_notification | markdown / html / text | **支持 HTTP/SOCKS5 代理及自定义 API 反代**（默认 `https://api.telegram.org`） |
| `ntfy` | ntfy | server_url、topic、**access_token**、priority | text / markdown | 支持自建地址与代理 |
| `gotify` | Gotify | server_url、**app_token**、priority | text / markdown | 支持自建地址与代理 |
| `discord` | Discord Webhook | **webhook_url**、username、use_embed | text / rich embed | 支持 HTTP/SOCKS5 代理与反代 |
| `slack` | Slack Webhook | **webhook_url** | text / mrkdwn blocks | 支持 HTTP/SOCKS5 代理与反代 |

### 4.5 网络代理与反代解析优先级

```text
通道 proxy_mode:
  ├── "none"    ──▶ 强制直连（忽略全局代理）
  ├── "custom"  ──▶ 使用通道自身的 proxy_url_encrypted（支持 http://, https://, socks5://, socks5h://）
  └── "inherit" ──▶ 使用系统设置中的 global_proxy_url（未配置则直连）

API 基地址 (如 wecom_app / telegram / discord):
  └── 若通道配置了 custom_base_url，则替换默认官方域名，保留官方 API 路径与参数
```

---

## 5. 安全、权限与运维设计

### 5.1 首次初始化与账号安全
- **启动引导**：
  - 容器首次启动若 `users` 表为空：
    - 若环境变量同时设置了 `INITIAL_ADMIN_USER` 与 `INITIAL_ADMIN_PASSWORD`，后端自动创建管理员并标记系统已初始化。
    - 否则系统处于未初始化状态，前端任意页面自动跳转至 `/setup` 引导创建首个管理员账号。
  - 一旦管理员创建成功，`POST /api/v1/auth/setup` 永久返回 `403 Forbidden`。
- **关闭开放注册**：仅管理员可在后台创建、禁用、重置密码或删除普通用户。
- **密码与会话**：用户密码采用 `Argon2id` 哈希存储；登录后签发带过期时间的 JWT（支持手动刷新/登出），API 推送采用独立长期有效的 `api_tokens`（数据库仅存 SHA-256 哈希，创建时仅明文展示一次）。

### 5.2 两级 RBAC 权限矩阵

| 资源 / 操作 | 管理员 (`admin`) | 普通用户 (`user`) |
| :--- | :---: | :---: |
| 系统设置（全局代理、日志清理策略） | 读写 | 仅读取只读摘要（不含代理密码） |
| 用户账号管理 | 增删改查 / 禁用 / 重置密码 | 无权限（仅可修改自身密码） |
| 公共渠道 (`is_public = true`) | 增删改查 / 连通性测试 | 仅可见名称与类型（**隐藏 `config` 密钥**），可在自身路由规则中引用 |
| 个人私有渠道 (`is_public = false`) | 增删改查（本人） | 增删改查 / 连通性测试（仅限本人） |
| 入站端点、API Token、路由规则 | 管理本人资源 | 管理本人资源（严格按 `owner_id` 隔离） |
| 推送消息与投递日志 | 查看本人日志（可切视图查看全局审计统计） | 仅查看并补发本人归属的日志 |

### 5.3 敏感信息加密存储
- **主密钥来源**：优先读取环境变量 `APP_SECRET_KEY`；若未提供，首次启动自动生成 32 字节高熵随机密钥并持久化至 `/data/.secret_key`（权限 `0600`），避免容器重建后无法解密历史配置。
- **字段级加密**：通过 HKDF-SHA256 派生 Fernet 密钥，对 `channels.config_encrypted`、`channels.proxy_url_encrypted`、`inbound_endpoints.auth_secret_encrypted` 及加密系统配置进行加密存储。
- **脱敏回显**：编辑渠道时，敏感字段返回脱敏占位符（如 `********`），前端若未修改该字段则后端保留原密文，防止密钥在前端意外泄露。

> [!IMPORTANT]
> **NAS 备份提醒**：迁移或备份 NAS 数据时，务必完整备份 `/data` 目录（同时包含 `nas_notify.db` 与 `.secret_key`）；若通过环境变量固定了 `APP_SECRET_KEY`，迁移到新宿主机时需保持一致。

### 5.4 日志自动清理
- 内置 `asyncio` 后台定时协程，每日凌晨 03:00（遵循 `TZ` 时区）自动执行清理：
  - 按保留天数清理（默认 `log_retention_days = 30`）
  - 按最大条数上限兜底清理（默认 `log_retention_max_count = 10000`，超出部分按时间淘汰最旧记录）
  - 管理员也可在系统设置页手动点击“立即清理过期日志”。

---

## 6. REST API 接口规范

### 6.1 外部入站接口（供 NAS 应用与脚本调用）

| 方法与路径 | 鉴权方式 | 说明 |
| :--- | :--- | :--- |
| `POST /api/v1/push` | `Bearer Token` / `X-API-Key` | 标准 JSON 推送（支持指定 `title`、`content`、`level`、`format`、`tags`、`url`、`image_url`，以及可选直接指定 `channel_ids` 或走自动路由；支持 `?sync=true` 同步等待投递结果） |
| `GET /api/v1/push` | `?token=` | 极简 URL 快捷推送（适合路由器/极简脚本：`?token=xxx&title=提醒&content=备份完成&level=info`） |
| `POST /hook/{endpoint_key}` | 端点 URL Key + 可选 Header/Query/HMAC | 第三方 NAS 应用 Webhook 入站，自动按端点绑定模板解析并触发路由 |
| `GET /hook/{endpoint_key}` | 同上 | 兼容部分仅支持 GET 请求回调的老旧设备或脚本 |

### 6.2 管理台内部 API（JWT 鉴权）

| 模块 | 核心端点 |
| :--- | :--- |
| **系统与认证** | `GET /api/v1/system/health`、`GET /api/v1/system/status`、`POST /api/v1/auth/setup`、`POST /api/v1/auth/login`、`GET /api/v1/auth/me`、`PUT /api/v1/auth/password` |
| **渠道管理** | `GET /api/v1/channels/types`（导出 15 种渠道动态表单 Schema）、`GET/POST /api/v1/channels`、`GET/PUT/DELETE /api/v1/channels/{id}`、`POST /api/v1/channels/{id}/test` |
| **入站端点与调试** | `GET /api/v1/endpoints/presets`、`GET/POST /api/v1/endpoints`、`PUT/DELETE /api/v1/endpoints/{id}`、`POST /api/v1/endpoints/debug-template`（在线 Payload 解析预览 + 路由命中模拟） |
| **路由规则** | `GET/POST /api/v1/rules`、`PUT/DELETE /api/v1/rules/{id}`、`PUT /api/v1/rules/reorder` |
| **日志与统计** | `GET /api/v1/dashboard/stats`、`GET /api/v1/messages`、`GET /api/v1/messages/{id}`、`POST /api/v1/messages/{id}/resend`、`POST /api/v1/logs/{id}/resend` |
| **API Token** | `GET/POST /api/v1/tokens`、`DELETE /api/v1/tokens/{id}` |
| **管理员专属** | `GET/POST /api/v1/admin/users`、`PUT/DELETE /api/v1/admin/users/{id}`、`GET/PUT /api/v1/admin/settings`、`POST /api/v1/admin/logs/cleanup` |

---

## 7. 前端管理台页面规划（Vue 3 + Tailwind CSS）

1. **首次初始化 `/setup` 与登录 `/login`**：简洁卡片式引导页，完成后自动进入仪表盘。
2. **概览仪表盘 `/`** ：展示今日/近 7 日推送总量、成功率、活跃渠道数、渠道健康状态、近期失败告警及快捷测试入口。
3. **推送渠道 `/channels`**：
   - 分区展示“我的渠道”与“公共渠道”（普通用户对公共渠道仅可见状态标识）。
   - 根据 `/api/v1/channels/types` 动态渲染不同渠道的配置表单，折叠提供“网络代理与自定义反代地址”配置区。
   - 每个渠道卡片支持**一键发送测试消息**并即时展示渠道返回的原始响应与耗时。
4. **入站端点与在线调试器 `/endpoints`**：
   - 展示专属 Webhook URL 与一键复制 `cURL` 调用示例。
   - **左右分栏在线调试器**：左侧选择预设模板或粘贴 NAS 应用发出的真实 JSON Payload；右侧实时展示解析后的标题、正文（Markdown 渲染预览）、级别、标签，以及“将命中哪些路由规则和目标渠道”，支持一键真发测试。
5. **路由规则 `/rules`**：
   - 列表支持按优先级调整顺序，直观展示匹配条件摘要与“主渠道 -> 备用渠道”的故障转移链视图。
6. **推送记录 `/logs`**：
   - 按时间、状态（成功/部分成功/失败）、级别、渠道、关键词检索。
   - 点击记录弹出右侧抽屉，展示原始入站 Payload、解析后内容、以及每次尝试与故障转移的时间线和 HTTP 响应详情，支持**一键补发**。
7. **API 密钥 `/tokens`**：创建、查看最后使用时间、吊销个人 Token，并附带 `cURL` / Python / Shell 调用示例。
8. **系统管理 `/admin/*`（仅管理员）**：用户管理、全局 HTTP/SOCKS5 代理配置与连通性测试、日志留存天数/条数设置与手动清理。

---

## 8. Docker 单容器部署设计

### 8.1 多阶段 `Dockerfile` 思路
- **Stage 1 (`node:22-alpine`)**：安装前端依赖并执行 `npm run build`，输出静态文件至 `frontend/dist`。
- **Stage 2 (`python:3.12-slim`)**：安装后端依赖，复制 `backend/` 与前端构建产物 `static/`，以非 root 用户运行 `uvicorn app.main:app --host 0.0.0.0 --port 8080`。
- 内置 `HEALTHCHECK` 每 30 秒探测 `http://127.0.0.1:8080/api/v1/system/health`。

### 8.2 NAS `docker-compose.yml` 示例

```yaml
services:
  nas-notify:
    image: nas-notify:latest
    build: .
    container_name: nas-notify
    restart: unless-stopped
    ports:
      - "8080:8080"
    volumes:
      - ./data:/data
    environment:
      - TZ=Asia/Shanghai
      # 可选：固定加密主密钥，不填则首次启动自动生成并保存至 /data/.secret_key
      # - APP_SECRET_KEY=replace-with-your-random-secret
      # 可选：无头预设初始管理员，不填则通过 Web 页面 /setup 引导创建
      # - INITIAL_ADMIN_USER=admin
      # - INITIAL_ADMIN_PASSWORD=change-me-strong-password
```

---

## 9. 分阶段实施路线图

| 阶段 | 核心交付内容 | 验收标准 |
| :--- | :--- | :--- |
| **Phase 1：后端骨架与核心三渠道** | 项目初始化、SQLite + Alembic 迁移、Fernet 加密、初始化与两级 RBAC 认证、渠道注册表、**钉钉 / 微信（企微机器人、企微应用反代与 Token 缓存、Server酱/PushPlus/WxPusher）/ 飞书**实现 + 单元测试 | 所有核心 API、加密读写与三大渠道构造/签名/发送逻辑通过 pytest 单元与 Mock 测试 |
| **Phase 2：全渠道、解析与路由引擎** | 其余 8 种扩展渠道（Custom Webhook/SMTP/Bark/Telegram/ntfy/Gotify/Discord/Slack）、代理与反代工厂、Jinja2+JSONPath 解析器与 7 个 NAS 预设模板、路由匹配 + 退避重试 + 主备故障转移 + 日志补发与自动清理 | 覆盖 Webhook 调试、主备转移、不可重试错误快速切换与全渠道 Mock 测试通过 |
| **Phase 3：Vue 3 全中文管理台** | Setup/Login、Dashboard、动态渠道配置与测试、入站端点与在线 Payload 调试器、可视化路由编辑器、日志抽屉与补发、Token 与管理员后台 | 前端 `npm run build` 无错，FastAPI 托管 SPA 完整跑通所有用户/管理员流程 |
| **Phase 4：Docker 打包与端到端验证** | 多阶段 `Dockerfile`、`docker-compose.yml`、`.env.example`、`README.md`、完整冒烟测试 | 镜像构建成功，容器内端到端验证初始化、入站解析、路由转发与日志落盘 |

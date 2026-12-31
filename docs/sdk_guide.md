# `nas-notify` 应用内直连 SDK 开发指南

`nas-notify` 提供 **Python** 与 **TypeScript / JavaScript (Node.js)** 两套**零第三方运行时依赖**的官方 SDK，方便你在 NAS 自研服务、自动化脚本、定时任务与 Web 后端中直接以代码发送消息。

## 核心特性

- **零第三方运行时依赖**：Python 仅依赖标准库（Python 3.9+）；Node.js 仅依赖原生 `fetch` 与 `node:crypto`（Node 18+）。
- **双模式鉴权**：同时支持个人 **API Token**（`/api/v1/push`）与 **入站端点**（`/hook/{endpoint_key}`，内置 HMAC-SHA256 自动签名）。
- **内网单文件免外网拉取**：`nas-notify` 服务端内置 `/sdk/*` 下载端点，内网容器可直接 `curl -O` 拉取，无需连接 PyPI 或 npm。
- **业务防崩溃设计**：内置超时控制、网络抖动/5xx 指数退避重试，以及 `fail_silently` / `failSilently` 静默容错开关。

---

## 1. 获取与安装

### 方式 A：直接从正在运行的 `nas-notify` 内网单文件拉取（最推荐）

```bash
# 查看可用文件清单与 SHA-256 校验和
curl -fsS http://nas-notify:8080/sdk/manifest

# 拉取 Python 单文件 SDK（放到项目目录即可 import nas_notify_sdk）
curl -fsSLO http://nas-notify:8080/sdk/python/nas_notify_sdk.py

# 拉取 Node.js ESM 单文件 SDK + TypeScript 类型定义
curl -fsSLO http://nas-notify:8080/sdk/js/nas-notify-sdk.mjs
curl -fsSLO http://nas-notify:8080/sdk/js/nas-notify-sdk.d.ts

# 如需 CommonJS (require) 版本：
curl -fsSLO http://nas-notify:8080/sdk/js/nas-notify-sdk.cjs
```

### 方式 B：作为标准包安装（从本仓库本地或 Git 安装）

```bash
# Python
pip install ./sdk/python

# Node.js / TypeScript
npm install ./sdk/js
```

---

## 2. 环境变量自动发现约定

在宿主业务容器的 `docker-compose.yml` 中注入环境变量后，可直接通过 `from_env()` / `fromEnv()` 零样板代码初始化客户端：

| 环境变量 | 说明 |
| :--- | :--- |
| `NAS_NOTIFY_URL` | 服务基地址，例如 `http://nas-notify:8080` 或 `http://192.168.1.10:8080` |
| `NAS_NOTIFY_TOKEN` | 个人 API Token（`nn_...`，走 `/api/v1/push`） |
| `NAS_NOTIFY_ENDPOINT_KEY` | 入站端点 Key（未设 Token 时自动走 `/hook/{endpoint_key}`，按来源端点路由） |
| `NAS_NOTIFY_ENDPOINT_SECRET` | 入站端点密钥（可选，默认用于 HMAC-SHA256 签名） |

---

## 3. Python SDK 使用指南

### 3.1 基础推送与容错

```python
from nas_notify_sdk import NasNotifyClient

# 方式一：环境变量自动初始化（推荐用于 Docker 容器）
client = NasNotifyClient.from_env(fail_silently=True, default_tags=["my-nas-app"])

# 方式二：显式传参初始化
client = NasNotifyClient(
    "http://nas-notify:8080",
    token="nn_your_api_token",
    timeout=10.0,
    max_retries=2,
    fail_silently=True,  # 通知发送失败不抛异常，避免中断主业务
)

# 快捷级别方法：debug / info / warning / error / critical
res = client.info("数据库每日备份成功", title="备份任务", tags=["db"])
if not res.ok:
    print("推送失败:", res.error)

# 同步等待所有渠道投递与故障转移完成（返回最终 success / partial / failed）
res_sync = client.critical(
    "存储池 /volume1 RAID 降级！",
    title="紧急硬件告警",
    url="http://192.168.1.10:5000",
    sync=True,
)
```

### 3.2 推送至入站端点（含自动 HMAC-SHA256 签名）

```python
client = NasNotifyClient(
    "http://nas-notify:8080",
    endpoint_key="your_32_char_endpoint_key",
    endpoint_secret="your_hmac_secret",  # 自动计算 X-Signature-256
)

# 直接调用 send() 或发送自定义 JSON Payload
client.send_webhook({"event": "backup.done", "size_gb": 128.4})
```

### 3.3 挂载到 Python 标准 `logging`

将 `NasNotifyLogHandler` 挂到任意 Logger，业务中执行 `logger.error(...)` 时自动触发推送（内置防递归锁与静默异常保护）：

```python
import logging
from nas_notify_sdk import NasNotifyClient, NasNotifyLogHandler

client = NasNotifyClient.from_env(fail_silently=True)

logger = logging.getLogger("nas.worker")
logger.setLevel(logging.INFO)
logger.addHandler(NasNotifyLogHandler(client, level=logging.ERROR, tags=["worker"]))

logger.error("连接媒体库数据库超时，请检查容器状态")
```

### 3.4 异常捕获装饰器与任务监控上下文

```python
# 装饰器：同时支持同步与 async 函数，异常自动截取 Traceback 发送告警
@client.notify_on_error(title="字幕下载脚本异常", tags=["subtitle"], reraise=True)
def download_subtitles():
    ...

# 上下文管理器：失败自动上报异常与耗时，notify_on_success=True 时成功也推送耗时摘要
with client.watch_task("夜间 ZFS 快照同步", notify_on_success=True, tags=["zfs"]):
    run_zfs_sync()
```

### 3.5 异步客户端（`AsyncNasNotifyClient`）

适合 FastAPI / Telegram Bot / asyncio 爬虫等异步应用（零额外依赖）：

```python
from nas_notify_sdk import AsyncNasNotifyClient

async_client = AsyncNasNotifyClient.from_env(fail_silently=True)

async def job():
    async with async_client.watch_task("异步同步作业", notify_on_success=True):
        await do_async_work()
```

---

## 4. TypeScript / JavaScript (Node.js) SDK 使用指南

### 4.1 基础推送与环境变量初始化

```ts
import { NasNotifyClient } from './nas-notify-sdk.mjs'
// 若通过 npm install ./sdk/js 安装：
// import { NasNotifyClient } from 'nas-notify-sdk'

const client = NasNotifyClient.fromEnv({
  failSilently: true,
  defaultTags: ['node-service'],
})

const res = await client.warning('容器内存占用达到 90%', {
  title: '资源告警',
  tags: ['docker'],
  url: 'http://192.168.1.10:9000',
  sync: true,
})
console.log(res.ok, res.messageId, res.status)
```

### 4.2 入站端点与 HMAC-SHA256 签名

```ts
const hookClient = new NasNotifyClient({
  baseUrl: 'http://nas-notify:8080',
  endpointKey: 'your_32_char_endpoint_key',
  endpointSecret: 'your_hmac_secret', // 自动生成 X-Signature-256
})

await hookClient.sendWebhook({ title: '构建完成', artifact: 'v1.2.0' })
```

### 4.3 任务异常监控与错误上报

```ts
// 1. 包装定时任务或关键业务流程
await client.watchTask(
  '每日媒体元数据刮削',
  async () => {
    await scrapeLibrary()
  },
  { notifyOnSuccess: true, tags: ['media'] }
)

// 2. 在全局异常兜底或 Express/Fastify 错误中间件中上报
try {
  await riskyOperation()
} catch (err) {
  await client.notifyError(err, { title: '订单同步异常', tags: ['sync'] })
}
```

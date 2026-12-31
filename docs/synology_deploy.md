# 群晖 NAS（Synology DSM）部署指南

本部署包专为群晖 **Container Manager（DSM 7.2+）** 及旧版 **Docker 套件** 优化：
- **免 Node.js / 免 `apt-get` 极速构建**：Vue 3 全中文管理台与 Python/JS SDK 均已预编译打包在压缩包内，群晖上仅需约 15–30 秒拉取 Python 依赖即可完成构建。
- **默认对外端口**：`8099`（映射到容器内 `8080`，可在 `.env` 中修改 `HOST_PORT`）。
- **默认数据目录**：`./data`（相对路径，解压到群晖任意共享文件夹均可直接运行）。

---

## 方式一：群晖网页端零命令行部署（推荐）

全程在 DSM 浏览器界面完成，无需打开 SSH：

### 1. 上传并解压部署包
1. 打开群晖 **File Station**，进入常用的 Docker 目录（例如 `/docker`）。
2. 将 `nas-notify-synology-v0.1.0.zip` 上传到 `/docker` 目录。
3. 右键点击压缩包 → 选择 **「解压缩 → 解压缩到此」**，解压后将得到完整的 `/docker/nas-notify` 文件夹。

> **确认目录结构**：打开 `/docker/nas-notify`，里面应直接能看到 `docker-compose.yml`、`Dockerfile`、`.env`、`data/`、`backend/`、`static/`、`sdk/`。

### 2. 在 Container Manager 中创建项目并启动
1. 打开群晖套件 **Container Manager** → 点击左侧 **「项目」** → 点击 **「新增」**。
2. 填写项目信息：
   - **项目名称**：`nas-notify`
   - **路径**：点击选择刚刚解压出来的 `/docker/nas-notify`
   - **来源**：系统会自动检测到目录下的 `docker-compose.yml`，保持默认的 **「使用现有的 docker-compose.yml」** 即可。
3. 点击 **下一步** →（可选：按需在「网页门户设置」中配置，或直接跳过）→ 点击 **完成**。
4. 等待约 15–30 秒自动完成镜像构建与容器启动，日志显示 `Application startup complete.` 即部署成功。

### 3. 初始化管理员账号
打开浏览器访问：
```text
http://<你的群晖局域网IP>:8099
```
首次访问会自动进入 `/setup` 引导页面，设置你的首个管理员用户名与密码即可开始配置钉钉、微信（企微机器人/企微应用反代/Server酱/PushPlus/WxPusher）、飞书等渠道。

---

## 方式二：群晖 SSH 一键部署

如果你习惯使用 SSH（或旧版 DSM 6/7 没有 Container Manager「项目」界面）：

1. 将 `nas-notify-synology-v0.1.0.tar.gz` 上传到群晖（例如 `/volume1/docker/`）。
2. SSH 登录群晖并执行：
   ```bash
   cd /volume1/docker
   tar -xzf nas-notify-synology-v0.1.0.tar.gz
   cd nas-notify
   ./deploy-synology.sh
   ```
3. 脚本会自动兼容 `docker compose` 与旧版 `docker-compose`，完成构建并后台启动。

---

## 修改端口、国内基础镜像加速与环境变量

打开解压目录下的 `.env` 文件即可直接调整配置（改完后在 Container Manager「项目」中点击 **「操作 → 重建」** 或重新执行 `./deploy-synology.sh` 生效）：

```dotenv
# 对外访问端口（默认 8099）
HOST_PORT=8099

# 时区
TZ=Asia/Shanghai

# 若群晖拉取官方 python:3.12-slim 超时，可改为可用的国内镜像加速地址：
BASE_IMAGE=python:3.12-slim

# 国内 PyPI 加速源（默认清华源，也可换阿里云 https://mirrors.aliyun.com/pypi/simple）
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn
```

> **提示**：如果你已在群晖 **Container Manager → 注册表 → 设置 → 注册表镜像** 中配置了国内 Docker Hub 加速源，`BASE_IMAGE` 保持 `python:3.12-slim` 即可高速拉取。

---

## 群晖上其他容器如何对接 `nas-notify`

1. **快速查阅对接地址**：登录 `nas-notify` Web 管理台 → 左侧 **「应用接入中心」**，可一键切换 Docker 内网地址或群晖局域网 IP，直接复制 8 种第三方兼容协议（Gotify / Bark / Server酱 / 钉钉 / 企微 / 飞书 / Discord / Slack）与 Python/Node.js SDK 接入代码。
2. **推荐同一桥接网络容器名直连**：
   - 在群晖 SSH 执行一次：`docker network create nas-notify-net`；
   - 取消 `docker-compose.yml` 底部 `networks:` 注释并重建项目；
   - 将 Emby、Jellyfin、Sonarr、Radarr、MoviePilot、青龙面板、Uptime Kuma 也加入 `nas-notify-net`，即可直接填 `http://nas-notify:8080/...` 内网互通。
3. 详细对接教程见包内 `docs/integration_guide.md` 与 `docs/sdk_guide.md`。

---

## 数据备份与版本升级

- **数据备份**：只需备份解压目录下的 `./data` 文件夹（内含 SQLite 数据库 `nas_notify.db` 与自动生成的加密主密钥 `.secret_key`）。**迁移时务必将这两个文件一起备份**，否则历史加密渠道密钥将无法解密。
- **版本升级**：下载新版部署包，保留原 `./data`（与 `.env`）目录，覆盖其余文件后在 Container Manager「项目」中点击 **「操作 → 构建/重建」** 即可平滑升级。

---

## 常见问题排障

| 问题现象 | 排查与解决方法 |
| :--- | :--- |
| 构建时卡在 `FROM python:3.12-slim` 或拉取超时 | 在群晖 Container Manager「注册表」配置镜像加速，或在 `.env` 中把 `BASE_IMAGE` 替换为国内加速镜像地址 |
| 容器已运行但浏览器无法打开 `http://<群晖IP>:8099` | 检查群晖 **控制面板 → 安全性 → 防火墙** 是否放行了 `8099` TCP 端口；或修改 `.env` 的 `HOST_PORT` 避开端口冲突 |
| 需要通过 HTTPS 域名外网访问 | 在群晖 **控制面板 → 登录门户 → 高级 → 反向代理服务器** 中新增规则，目标指向 `http://localhost:8099` |
| 需要从源码重新生成最新群晖压缩包 | 在开发机项目根目录运行 `scripts\pack-synology.bat --rebuild`（或 `python scripts/pack-synology.py --rebuild`） |

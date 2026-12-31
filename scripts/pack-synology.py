#!/usr/bin/env python3
"""Package nas-notify into Synology Container Manager ready .zip and .tar.gz archives.

Zero third-party dependencies (Python 3.9+ stdlib only).
Outputs:
  dist/nas-notify-synology-v<version>.zip
  dist/nas-notify-synology-v<version>.tar.gz
  dist/nas-notify-synology-v<version>.sha256
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

EXCLUDED_DIRS = {
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    ".git",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".pyd", ".db", ".db-wal", ".db-shm"}
EXCLUDED_FILES = {".secret_key", ".DS_Store", "Thumbs.db"}


def _synology_dockerfile() -> str:
    return """ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1 \\
    DATA_DIR=/data \\
    PORT=8080 \\
    TZ=Asia/Shanghai

WORKDIR /app

COPY backend/pyproject.toml /app/pyproject.toml
COPY backend/app /app/app

RUN pip install --no-cache-dir -i "${PIP_INDEX_URL}" --trusted-host "${PIP_TRUSTED_HOST}" . tzdata

COPY static /app/static
COPY sdk /app/sdk

RUN mkdir -p /data

VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \\
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\\"PORT\\",\\"8080\\")}/api/v1/system/health', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
"""


def _synology_compose(version: str, host_port: int) -> str:
    return f"""services:
  nas-notify:
    image: nas-notify:{version}
    build:
      context: .
      dockerfile: Dockerfile
      args:
        BASE_IMAGE: ${{BASE_IMAGE:-python:3.12-slim}}
        PIP_INDEX_URL: ${{PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}}
        PIP_TRUSTED_HOST: ${{PIP_TRUSTED_HOST:-pypi.tuna.tsinghua.edu.cn}}
    container_name: nas-notify
    restart: unless-stopped
    ports:
      - "${{HOST_PORT:-{host_port}}}:8080"
    volumes:
      - ./data:/data
    environment:
      - TZ=${{TZ:-Asia/Shanghai}}
      - DATA_DIR=/data
      - LOG_LEVEL=${{LOG_LEVEL:-INFO}}
      # 可选：固定加密主密钥（留空首次启动自动生成并保存在 ./data/.secret_key）
      # - APP_SECRET_KEY=replace-with-your-long-random-secret-key
      # 可选：无头预设初始管理员（留空则首次打开浏览器 /setup 引导创建）
      # - INITIAL_ADMIN_USER=admin
      # - INITIAL_ADMIN_PASSWORD=change-me-strong-password
    # 可选：与群晖上其他容器共享桥接网络，使其他容器可通过 http://nas-notify:8080 内网直连
    # 需先在 SSH 执行一次: docker network create nas-notify-net
    # networks:
    #   - nas-notify-net

# networks:
#   nas-notify-net:
#     external: true
"""


def _synology_env(host_port: int) -> str:
    return f"""# 对外映射端口（访问地址 http://<群晖IP>:{host_port}）
HOST_PORT={host_port}

# 时区与日志级别
TZ=Asia/Shanghai
LOG_LEVEL=INFO

# 构建基础镜像（如群晖访问 Docker Hub 慢，可改为国内镜像加速前缀，例如 docker.m.daocloud.io/library/python:3.12-slim）
BASE_IMAGE=python:3.12-slim

# 国内 PyPI 加速源（默认清华源，也可切换为阿里云 https://mirrors.aliyun.com/pypi/simple）
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn
"""


def _deploy_script(host_port: int) -> str:
    return f"""#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

mkdir -p ./data

if [ ! -f ./.env ] && [ -f ./.env.example ]; then
  cp ./.env.example ./.env
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE_CMD="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE_CMD="docker-compose"
else
  echo "[ERROR] 未检测到 docker compose 或 docker-compose，请确认群晖已安装 Container Manager / Docker 套件。"
  exit 1
fi

echo "[INFO] 正在构建并启动 nas-notify（使用: $COMPOSE_CMD）..."
$COMPOSE_CMD up -d --build

PORT_SHOW="${{HOST_PORT:-{host_port}}}"
if [ -f ./.env ]; then
  ENV_PORT="$(grep -E '^HOST_PORT=' ./.env | tail -n 1 | cut -d '=' -f 2 | tr -d '\\r\\n ' || true)"
  if [ -n "$ENV_PORT" ]; then
    PORT_SHOW="$ENV_PORT"
  fi
fi

echo ""
echo "[OK] nas-notify 已启动！"
echo "     浏览器访问: http://<群晖局域网IP>:$PORT_SHOW"
echo "     数据持久化目录: $SCRIPT_DIR/data"
echo "     查看实时日志: $COMPOSE_CMD logs -f"
"""


def _run_rebuild() -> None:
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    print("[INFO] Rebuilding Vue 3 frontend...")
    subprocess.run([npm_cmd, "run", "build"], cwd=str(ROOT_DIR / "frontend"), check=True)
    static_target = ROOT_DIR / "backend" / "static"
    if static_target.exists():
        shutil.rmtree(static_target)
    shutil.copytree(ROOT_DIR / "frontend" / "dist", static_target)

    print("[INFO] Rebuilding TypeScript/JS SDK...")
    subprocess.run([npm_cmd, "run", "build"], cwd=str(ROOT_DIR / "sdk" / "js"), check=True)


def _ensure_prebuilt_artifacts() -> None:
    required = [
        ROOT_DIR / "backend" / "pyproject.toml",
        ROOT_DIR / "backend" / "app" / "main.py",
        ROOT_DIR / "backend" / "static" / "index.html",
        ROOT_DIR / "sdk" / "python" / "nas_notify_sdk.py",
        ROOT_DIR / "sdk" / "js" / "dist" / "nas-notify-sdk.mjs",
        ROOT_DIR / "sdk" / "js" / "dist" / "nas-notify-sdk.cjs",
        ROOT_DIR / "sdk" / "js" / "dist" / "nas-notify-sdk.d.ts",
        ROOT_DIR / "docs" / "synology_deploy.md",
    ]
    missing = [str(p.relative_to(ROOT_DIR)) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "缺少打包所需的预编译文件，请先构建或传入 --rebuild 参数：\n  - " + "\n  - ".join(missing)
        )


def _should_skip(path: Path) -> bool:
    if path.name in EXCLUDED_FILES:
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    for part in path.parts:
        if part in EXCLUDED_DIRS:
            return True
    return False


def _collect_entries(version: str, host_port: int) -> list[tuple[str, bytes, int]]:
    """Return list of (archive_rel_path, content_bytes, posix_mode)."""
    prefix = "nas-notify"
    entries: list[tuple[str, bytes, int]] = []

    def add_text(rel_path: str, text: str, mode: int = 0o644) -> None:
        normalized = text.replace("\r\n", "\n").encode("utf-8")
        entries.append((f"{prefix}/{rel_path}", normalized, mode))

    def add_file(rel_path: str, src: Path, mode: int = 0o644) -> None:
        entries.append((f"{prefix}/{rel_path}", src.read_bytes(), mode))

    def add_tree(rel_base: str, src_dir: Path) -> None:
        for file_path in sorted(src_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel_sub = file_path.relative_to(src_dir)
            if _should_skip(rel_sub):
                continue
            posix_sub = rel_sub.as_posix()
            add_file(f"{rel_base}/{posix_sub}", file_path)

    # Generated Synology deployment files
    add_text("Dockerfile", _synology_dockerfile(), 0o644)
    add_text("docker-compose.yml", _synology_compose(version, host_port), 0o644)
    add_text(".env", _synology_env(host_port), 0o644)
    add_text(".env.example", _synology_env(host_port), 0o644)
    add_text("deploy-synology.sh", _deploy_script(host_port), 0o755)
    add_text("data/.gitkeep", "", 0o644)

    # Synology guide & integration docs
    synology_doc = (ROOT_DIR / "docs" / "synology_deploy.md").read_text(encoding="utf-8")
    add_text("群晖部署说明.md", synology_doc, 0o644)
    for doc_name in ("integration_guide.md", "sdk_guide.md"):
        doc_path = ROOT_DIR / "docs" / doc_name
        if doc_path.is_file():
            add_file(f"docs/{doc_name}", doc_path)

    # Backend pure source
    add_file("backend/pyproject.toml", ROOT_DIR / "backend" / "pyproject.toml")
    add_tree("backend/app", ROOT_DIR / "backend" / "app")

    # Prebuilt Vue 3 SPA static assets
    add_tree("static", ROOT_DIR / "backend" / "static")

    # SDK artifacts (Python single file + built JS ESM/CJS/DTS)
    add_file("sdk/python/nas_notify_sdk.py", ROOT_DIR / "sdk" / "python" / "nas_notify_sdk.py")
    for js_file in ("nas-notify-sdk.mjs", "nas-notify-sdk.cjs", "nas-notify-sdk.d.ts"):
        add_file(f"sdk/js/dist/{js_file}", ROOT_DIR / "sdk" / "js" / "dist" / js_file)

    return entries


def _write_zip(dest: Path, entries: list[tuple[str, bytes, int]]) -> None:
    now_tuple = time.localtime(time.time())[:6]
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, data, mode in entries:
            zi = zipfile.ZipInfo(filename=arcname, date_time=now_tuple)
            zi.create_system = 3  # Unix permissions preserved on Synology Linux unzip
            zi.external_attr = ((0o100000 | mode) & 0xFFFF) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data)


def _write_tar_gz(dest: Path, entries: list[tuple[str, bytes, int]]) -> None:
    now_ts = int(time.time())
    with tarfile.open(dest, "w:gz", compresslevel=9) as tf:
        for arcname, data, mode in entries:
            ti = tarfile.TarInfo(name=arcname)
            ti.size = len(data)
            ti.mode = mode
            ti.mtime = now_ts
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(data))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Synology Container Manager deployment archives for nas-notify")
    parser.add_argument("--version", default="0.1.0", help="Package version label (default: 0.1.0)")
    parser.add_argument("--port", type=int, default=8099, help="Default Synology host port (default: 8099)")
    parser.add_argument("--output-dir", default="dist", help="Output directory relative to repo root (default: dist)")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild frontend and JS SDK before packaging")
    args = parser.parse_args()

    if args.rebuild:
        _run_rebuild()

    _ensure_prebuilt_artifacts()
    entries = _collect_entries(args.version, args.port)

    out_dir = (ROOT_DIR / args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    base_name = f"nas-notify-synology-v{args.version}"
    zip_path = out_dir / f"{base_name}.zip"
    tgz_path = out_dir / f"{base_name}.tar.gz"
    sha_path = out_dir / f"{base_name}.sha256"

    _write_zip(zip_path, entries)
    _write_tar_gz(tgz_path, entries)

    zip_sha = _sha256(zip_path)
    tgz_sha = _sha256(tgz_path)
    sha_lines = [
        f"{zip_sha}  {zip_path.name}",
        f"{tgz_sha}  {tgz_path.name}",
    ]
    sha_path.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    print(f"[OK] Packed {len(entries)} files into Synology deployment archives:")
    print(f"  - {zip_path} ({zip_path.stat().st_size / 1024:.1f} KB)")
    print(f"  - {tgz_path} ({tgz_path.stat().st_size / 1024:.1f} KB)")
    print(f"  - {sha_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

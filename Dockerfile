# Stage 1: Build Vue 3 SPA & TypeScript/JS SDK
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

WORKDIR /sdk-js
COPY sdk/js/package.json sdk/js/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY sdk/js/ ./
RUN npm run build

# Stage 2: Python 3.12 Slim Runtime (amd64 & arm64 compatible)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8080 \
    TZ=Asia/Shanghai

WORKDIR /app

# Install minimal runtime tools (curl for healthcheck, tzdata for NAS local timezone)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml /app/pyproject.toml
COPY backend/app /app/app
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

COPY --from=frontend-builder /frontend/dist /app/static
COPY sdk/python/nas_notify_sdk.py /app/sdk/python/nas_notify_sdk.py
COPY --from=frontend-builder /sdk-js/dist /app/sdk/js/dist

RUN useradd --create-home --shell /bin/sh appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data

USER appuser

VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:${PORT}/api/v1/system/health || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]

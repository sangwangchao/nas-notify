from __future__ import annotations

from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult

_NTFY_PRIORITY = {
    "debug": "2",
    "info": "3",
    "warning": "4",
    "error": "5",
    "critical": "5",
}

_GOTIFY_PRIORITY = {
    "debug": 2,
    "info": 5,
    "warning": 7,
    "error": 9,
    "critical": 10,
}


class NtfyChannel(BaseChannel):
    channel_type = "ntfy"
    display_name = "ntfy"
    category = "international"
    description = "通过 ntfy.sh 或自建 ntfy 服务器推送通知"
    supports_custom_base_url = True
    default_base_url = "https://ntfy.sh"
    fields = [
        FieldSpec(name="topic", label="主题 Topic", type="text", required=True, placeholder="my-nas-alerts"),
        FieldSpec(name="access_token", label="访问令牌 (可选)", type="password", required=False, secret=True, placeholder="tk_xxxx"),
        FieldSpec(name="priority", label="覆盖优先级（1-5，留空按告警级别自动映射）", type="text", required=False),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        api_base = (base_url or self.default_base_url or "https://ntfy.sh").rstrip("/")
        topic = str(config["topic"]).strip().lstrip("/")
        headers: dict[str, str] = {
            "Priority": str(config.get("priority") or _NTFY_PRIORITY.get(message.level, "3")),
        }
        if message.title:
            headers["Title"] = message.title.encode("utf-8").decode("latin-1", errors="ignore") or "NAS Alert"
        if message.tags:
            headers["Tags"] = ",".join(message.tags[:5])
        if message.url:
            headers["Click"] = message.url
        if config.get("access_token"):
            headers["Authorization"] = f"Bearer {str(config['access_token']).strip()}"

        body = f"{message.title}\n\n{message.content}" if message.title else message.content
        resp = await http_client.post(f"{api_base}/{topic}", headers=headers, content=body.encode("utf-8"))
        body_text = resp.text[:2000]
        if 200 <= resp.status_code < 300:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"api_base": api_base, "topic": topic},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"api_base": api_base, "topic": topic},
        )


class GotifyChannel(BaseChannel):
    channel_type = "gotify"
    display_name = "Gotify"
    category = "international"
    description = "向自建 Gotify 通知服务器推送消息"
    supports_custom_base_url = True
    default_base_url = "http://localhost:8081"
    fields = [
        FieldSpec(name="server_url", label="Gotify 服务地址", type="text", required=True, placeholder="https://gotify.example.com"),
        FieldSpec(name="app_token", label="Application Token", type="password", required=True, secret=True),
        FieldSpec(name="priority", label="优先级（留空按级别映射）", type="number", required=False),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        api_base = (base_url or str(config["server_url"])).strip().rstrip("/")
        token = str(config["app_token"]).strip()
        priority = config.get("priority")
        payload: dict[str, Any] = {
            "title": message.title or "NAS 通知",
            "message": message.render_markdown(),
            "priority": int(priority) if priority not in (None, "") else _GOTIFY_PRIORITY.get(message.level, 5),
            "extras": {
                "client::display": {"contentType": "text/markdown"},
            },
        }
        if message.url:
            payload["extras"]["client::notification"] = {"click": {"url": message.url}}

        resp = await http_client.post(f"{api_base}/message", params={"token": token}, json=payload)
        body_text = resp.text[:2000]
        if 200 <= resp.status_code < 300:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"api_base": api_base, "title": payload["title"]},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"api_base": api_base},
        )

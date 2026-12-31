from __future__ import annotations

from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class BarkChannel(BaseChannel):
    channel_type = "bark"
    display_name = "Bark（iOS 推送）"
    category = "domestic"
    description = "通过 Bark 官方或自建服务端向 iOS 设备发送实时推送通知"
    supports_custom_base_url = True
    default_base_url = "https://api.day.app"
    fields = [
        FieldSpec(name="device_key", label="Device Key", type="password", required=True, secret=True),
        FieldSpec(name="group", label="通知分组（可选）", type="text", default="NAS-Notify"),
        FieldSpec(name="sound", label="提示音（可选）", type="text", required=False, placeholder="minuet / alarm 等"),
        FieldSpec(name="icon", label="自定义图标 URL（可选）", type="text", required=False),
        FieldSpec(
            name="level",
            label="中断级别",
            type="select",
            default="active",
            options=[
                {"label": "默认 (active)", "value": "active"},
                {"label": "时效性通知 (timeSensitive)", "value": "timeSensitive"},
                {"label": "静默通知 (passive)", "value": "passive"},
            ],
        ),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        api_base = (base_url or self.default_base_url or "https://api.day.app").rstrip("/")
        payload: dict[str, Any] = {
            "device_key": str(config["device_key"]).strip(),
            "title": message.title or "NAS 通知",
            "body": message.content,
            "level": config.get("level") or "active",
        }
        if config.get("group"):
            payload["group"] = str(config["group"]).strip()
        if config.get("sound"):
            payload["sound"] = str(config["sound"]).strip()
        if config.get("icon") or message.image_url:
            payload["icon"] = str(config.get("icon") or message.image_url).strip()
        if message.url:
            payload["url"] = message.url

        resp = await http_client.post(f"{api_base}/push", json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        if resp.status_code == 200 and data.get("code") == 200:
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
            error_message=data.get("message") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"api_base": api_base},
        )

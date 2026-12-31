from __future__ import annotations

import html
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class TelegramChannel(BaseChannel):
    channel_type = "telegram"
    display_name = "Telegram Bot"
    category = "international"
    description = "通过 Telegram Bot API 发送消息，支持配置 HTTP/SOCKS5 代理或自定义 API 反代地址"
    supports_custom_base_url = True
    default_base_url = "https://api.telegram.org"
    fields = [
        FieldSpec(name="bot_token", label="Bot Token", type="password", required=True, secret=True, placeholder="123456:ABC-DEF..."),
        FieldSpec(name="chat_id", label="Chat ID", type="text", required=True, placeholder="用户 ID 或群组 -100xxxx"),
        FieldSpec(
            name="parse_mode",
            label="解析模式",
            type="select",
            default="HTML",
            options=[
                {"label": "HTML（推荐，兼容性好）", "value": "HTML"},
                {"label": "Markdown", "value": "Markdown"},
                {"label": "纯文本", "value": ""},
            ],
        ),
        FieldSpec(name="disable_notification", label="静默发送", type="boolean", default=False),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        api_base = (base_url or self.default_base_url or "https://api.telegram.org").rstrip("/")
        bot_token = str(config["bot_token"]).strip()
        chat_id = str(config["chat_id"]).strip()
        parse_mode = str(config.get("parse_mode") if config.get("parse_mode") is not None else "HTML")

        if parse_mode == "HTML":
            parts: list[str] = []
            if message.title:
                parts.append(f"<b>{html.escape(message.title)}</b>")
            parts.append(html.escape(message.content))
            if message.url:
                safe_url = html.escape(message.url, quote=True)
                parts.append(f'<a href="{safe_url}">查看详情</a>')
            text = "\n\n".join(parts)
        elif parse_mode == "Markdown":
            text = message.render_markdown()
        else:
            text = message.render_plain_text()

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:4096],
            "disable_notification": bool(config.get("disable_notification", False)),
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode

        url = f"{api_base}/bot{bot_token}/sendMessage"
        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        if resp.status_code == 200 and data.get("ok") is True:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"api_base": api_base, "chat_id": chat_id},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("description") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"api_base": api_base, "chat_id": chat_id},
        )

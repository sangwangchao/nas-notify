from __future__ import annotations

from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult

_DISCORD_COLOR = {
    "debug": 0x9CA3AF,
    "info": 0x3B82F6,
    "warning": 0xF59E0B,
    "error": 0xEF4444,
    "critical": 0x991B1B,
}


class DiscordChannel(BaseChannel):
    channel_type = "discord"
    display_name = "Discord Webhook"
    category = "international"
    description = "通过 Discord 频道 Webhook 发送文本或 Embed 卡片消息，支持配置代理"
    fields = [
        FieldSpec(
            name="webhook_url",
            label="Webhook URL",
            type="password",
            required=True,
            secret=True,
            placeholder="https://discord.com/api/webhooks/xxx/yyy",
        ),
        FieldSpec(name="username", label="机器人显示名称（可选）", type="text", default="NAS-Notify"),
        FieldSpec(name="use_embed", label="使用富文本 Embed 卡片", type="boolean", default=True),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = str(config["webhook_url"]).strip()
        if base_url and url.startswith("https://discord.com"):
            url = base_url.rstrip("/") + url[len("https://discord.com") :]

        payload: dict[str, Any] = {}
        if config.get("username"):
            payload["username"] = str(config["username"]).strip()

        if config.get("use_embed", True):
            embed: dict[str, Any] = {
                "title": (message.title or "NAS 通知")[:256],
                "description": message.content[:4096],
                "color": _DISCORD_COLOR.get(message.level, 0x3B82F6),
            }
            if message.url:
                embed["url"] = message.url
            if message.image_url:
                embed["image"] = {"url": message.image_url}
            if message.tags:
                embed["footer"] = {"text": f"级别: {message.level.upper()} | 标签: {', '.join(message.tags)}"}
            payload["embeds"] = [embed]
        else:
            payload["content"] = message.render_markdown()[:2000]

        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        if 200 <= resp.status_code < 300:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text or "OK",
                request_summary={"title": message.title},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=f"HTTP {resp.status_code}",
            retryable=retryable,
        )


class SlackChannel(BaseChannel):
    channel_type = "slack"
    display_name = "Slack Webhook"
    category = "international"
    description = "通过 Slack Incoming Webhook 发送 Block Kit 消息，支持配置代理"
    fields = [
        FieldSpec(
            name="webhook_url",
            label="Incoming Webhook URL",
            type="password",
            required=True,
            secret=True,
            placeholder="https://hooks.slack.com/services/T00/B00/XXXX",
        ),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = str(config["webhook_url"]).strip()
        blocks: list[dict[str, Any]] = []
        if message.title:
            blocks.append(
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": message.title[:150]},
                }
            )
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": message.content[:3000]},
            }
        )
        if message.url:
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"<{message.url}|查看详情>"},
                }
            )

        payload = {"text": message.render_plain_text()[:3000], "blocks": blocks}
        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        if 200 <= resp.status_code < 300:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"title": message.title},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=body_text or f"HTTP {resp.status_code}",
            retryable=retryable,
        )

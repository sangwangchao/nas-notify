from __future__ import annotations

import urllib.parse
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class WeComWebhookChannel(BaseChannel):
    channel_type = "wecom_webhook"
    display_name = "企业微信群机器人"
    category = "domestic"
    description = "通过企业微信群机器人 Webhook 发送文本、Markdown 或图文卡片消息"
    fields = [
        FieldSpec(
            name="webhook_key",
            label="Webhook 地址或 Key",
            type="password",
            required=True,
            secret=True,
            placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx 或直接填 key",
        ),
        FieldSpec(
            name="msg_type",
            label="消息类型",
            type="select",
            default="markdown",
            options=[
                {"label": "Markdown", "value": "markdown"},
                {"label": "纯文本 (Text)", "value": "text"},
                {"label": "图文卡片 (News)", "value": "news"},
            ],
        ),
        FieldSpec(
            name="mentioned_list",
            label="@成员 UserID（逗号分隔，@all 表示全员）",
            type="text",
            required=False,
            placeholder="@all 或 zhangsan,lisi",
        ),
    ]

    def _build_url(self, raw_key: str) -> str:
        raw = raw_key.strip()
        if raw.startswith("http://") or raw.startswith("https://"):
            return raw
        return f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={urllib.parse.quote(raw)}"

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = self._build_url(config["webhook_key"])
        msg_type = config.get("msg_type") or "markdown"
        mentioned = [m.strip() for m in str(config.get("mentioned_list") or "").split(",") if m.strip()]

        if msg_type == "text":
            text_payload: dict[str, Any] = {"content": message.render_plain_text()}
            if mentioned:
                text_payload["mentioned_list"] = mentioned
            payload: dict[str, Any] = {"msgtype": "text", "text": text_payload}
        elif msg_type == "news":
            article: dict[str, Any] = {
                "title": message.title or "NAS 通知",
                "description": message.content[:512],
                "url": message.url or "https://work.weixin.qq.com",
            }
            if message.image_url:
                article["picurl"] = message.image_url
            payload = {"msgtype": "news", "news": {"articles": [article]}}
        else:
            payload = {
                "msgtype": "markdown",
                "markdown": {"content": message.render_markdown()[:4096]},
            }

        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        errcode = data.get("errcode")
        if resp.status_code == 200 and errcode == 0:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"msgtype": payload["msgtype"], "title": message.title},
            )

        retryable = resp.status_code >= 500 or resp.status_code == 429 or errcode in (None, -1, 45009)
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("errmsg") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"msgtype": payload["msgtype"], "title": message.title},
        )

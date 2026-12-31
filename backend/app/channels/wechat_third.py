from __future__ import annotations

import re
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class ServerChanChannel(BaseChannel):
    channel_type = "serverchan"
    display_name = "Server酱（微信推送）"
    category = "domestic"
    description = "通过 Server酱 Turbo / Server酱³ 免公网 IP 直接推送消息到个人微信"
    fields = [
        FieldSpec(
            name="send_key",
            label="SendKey",
            type="password",
            required=True,
            secret=True,
            placeholder="SCTxxxx 或 sctp1234txxxx",
        ),
        FieldSpec(
            name="channel",
            label="推送通道代码（可选）",
            type="text",
            required=False,
            placeholder="如 9（方糖服务号），留空使用默认通道",
        ),
    ]

    def _build_url(self, send_key: str) -> str:
        key = send_key.strip()
        match = re.match(r"^sctp(\d+)t", key, re.IGNORECASE)
        if match:
            uid = match.group(1)
            return f"https://{uid}.push.ft07.com/send/{key}.send"
        return f"https://sctapi.ftqq.com/{key}.send"

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = self._build_url(config["send_key"])
        payload: dict[str, Any] = {
            "title": (message.title or "NAS 通知")[:32],
            "desp": message.render_markdown(),
        }
        if config.get("channel"):
            payload["channel"] = str(config["channel"]).strip()

        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        code = data.get("code")
        if resp.status_code == 200 and code == 0:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"title": payload["title"]},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("message") or data.get("info") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"title": payload["title"]},
        )


class PushPlusChannel(BaseChannel):
    channel_type = "pushplus"
    display_name = "PushPlus（微信推送）"
    category = "domestic"
    description = "通过 PushPlus 推送加将通知直接发送到个人微信或群组"
    fields = [
        FieldSpec(
            name="token",
            label="用户 Token",
            type="password",
            required=True,
            secret=True,
        ),
        FieldSpec(
            name="topic",
            label="群组编码（可选）",
            type="text",
            required=False,
            placeholder="留空发送给个人",
        ),
        FieldSpec(
            name="template",
            label="消息模板",
            type="select",
            default="markdown",
            options=[
                {"label": "Markdown", "value": "markdown"},
                {"label": "HTML", "value": "html"},
                {"label": "纯文本", "value": "txt"},
            ],
        ),
        FieldSpec(
            name="channel",
            label="发送渠道",
            type="select",
            default="wechat",
            options=[
                {"label": "微信公众号 (wechat)", "value": "wechat"},
                {"label": "企业微信 (cp)", "value": "cp"},
                {"label": "邮箱 (mail)", "value": "mail"},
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
        url = "https://www.pushplus.plus/send"
        payload: dict[str, Any] = {
            "token": str(config["token"]).strip(),
            "title": message.title or "NAS 通知",
            "content": message.render_markdown() if config.get("template", "markdown") == "markdown" else message.render_plain_text(),
            "template": config.get("template") or "markdown",
            "channel": config.get("channel") or "wechat",
        }
        if config.get("topic"):
            payload["topic"] = str(config["topic"]).strip()

        resp = await http_client.post(url, json=payload)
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
                request_summary={"title": payload["title"], "channel": payload["channel"]},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("msg") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"title": payload["title"]},
        )


class WxPusherChannel(BaseChannel):
    channel_type = "wxpusher"
    display_name = "WxPusher（微信推送）"
    category = "domestic"
    description = "通过 WxPusher 微信推送服务向指定 UID 或主题发送消息"
    fields = [
        FieldSpec(
            name="app_token",
            label="AppToken",
            type="password",
            required=True,
            secret=True,
            placeholder="AT_xxxxxxxx",
        ),
        FieldSpec(
            name="uids",
            label="接收用户 UID（逗号分隔）",
            type="text",
            required=False,
            placeholder="UID_xxxx,UID_yyyy",
        ),
        FieldSpec(
            name="topic_ids",
            label="主题 TopicID（逗号分隔，与 UID 至少填一项）",
            type="text",
            required=False,
            placeholder="123,456",
        ),
        FieldSpec(
            name="content_type",
            label="内容类型",
            type="select",
            default="3",
            options=[
                {"label": "Markdown (3)", "value": "3"},
                {"label": "HTML (2)", "value": "2"},
                {"label": "纯文本 (1)", "value": "1"},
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
        uids = [u.strip() for u in str(config.get("uids") or "").split(",") if u.strip()]
        topic_ids = [int(t.strip()) for t in str(config.get("topic_ids") or "").split(",") if t.strip().isdigit()]
        if not uids and not topic_ids:
            return SendResult(
                success=False,
                error_message="WxPusher 需要至少配置 uids 或 topic_ids 中的一项",
                retryable=False,
            )

        payload: dict[str, Any] = {
            "appToken": str(config["app_token"]).strip(),
            "content": message.render_markdown(),
            "summary": (message.title or message.content)[:96],
            "contentType": int(config.get("content_type") or 3),
            "uids": uids,
            "topicIds": topic_ids,
        }
        if message.url:
            payload["url"] = message.url

        resp = await http_client.post("https://wxpusher.zjiecode.com/api/send/message", json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        if resp.status_code == 200 and data.get("code") == 1000:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"summary": payload["summary"]},
            )
        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("msg") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"summary": payload["summary"]},
        )

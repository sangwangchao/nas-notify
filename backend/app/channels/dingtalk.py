from __future__ import annotations

import base64
import hashlib
import hmac
import time
import urllib.parse
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class DingTalkWebhookChannel(BaseChannel):
    channel_type = "dingtalk_webhook"
    display_name = "钉钉群机器人"
    category = "domestic"
    description = "通过钉钉自定义群机器人 Webhook 发送文本、Markdown 或卡片消息，支持加签与关键词安全设置"
    fields = [
        FieldSpec(
            name="webhook_url",
            label="Webhook 地址或 AccessToken",
            type="password",
            required=True,
            secret=True,
            placeholder="https://oapi.dingtalk.com/robot/send?access_token=xxx 或直接填 access_token",
        ),
        FieldSpec(
            name="secret",
            label="加签密钥 (SEC...)",
            type="password",
            required=False,
            secret=True,
            placeholder="开启加签安全设置时填写",
        ),
        FieldSpec(
            name="keyword",
            label="自定义关键词",
            type="text",
            required=False,
            placeholder="开启关键词安全设置时自动附加到消息中",
        ),
        FieldSpec(
            name="msg_type",
            label="消息类型",
            type="select",
            default="markdown",
            options=[
                {"label": "Markdown", "value": "markdown"},
                {"label": "纯文本 (Text)", "value": "text"},
                {"label": "跳转卡片 (ActionCard)", "value": "actionCard"},
            ],
        ),
        FieldSpec(
            name="at_mobiles",
            label="@手机号（逗号分隔）",
            type="text",
            required=False,
            placeholder="13800138000,13900139000",
        ),
        FieldSpec(
            name="is_at_all",
            label="@所有人",
            type="boolean",
            default=False,
        ),
    ]

    def _build_url(self, raw_webhook: str, secret: str | None) -> str:
        raw = raw_webhook.strip()
        if raw.startswith("http://") or raw.startswith("https://"):
            url = raw
        else:
            url = f"https://oapi.dingtalk.com/robot/send?access_token={urllib.parse.quote(raw)}"

        if secret:
            timestamp = str(round(time.time() * 1000))
            string_to_sign = f"{timestamp}\n{secret}"
            hmac_code = hmac.new(
                secret.encode("utf-8"),
                string_to_sign.encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
            sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}timestamp={timestamp}&sign={sign}"
        return url

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = self._build_url(config["webhook_url"], config.get("secret"))
        keyword = (config.get("keyword") or "").strip()
        msg_type = config.get("msg_type") or "markdown"
        mobiles = [m.strip() for m in str(config.get("at_mobiles") or "").split(",") if m.strip()]
        is_at_all = bool(config.get("is_at_all", False))

        title = message.title or "NAS 通知"
        if keyword and keyword not in title and keyword not in message.content:
            title = f"[{keyword}] {title}"

        at_block = {"atMobiles": mobiles, "isAtAll": is_at_all}

        if msg_type == "text":
            text_body = f"{title}\n{message.content}"
            if message.url:
                text_body += f"\n链接: {message.url}"
            payload: dict[str, Any] = {
                "msgtype": "text",
                "text": {"content": text_body},
                "at": at_block,
            }
        elif msg_type == "actionCard":
            md_body = message.render_markdown()
            if keyword and keyword not in md_body:
                md_body = f"[{keyword}]\n\n{md_body}"
            payload = {
                "msgtype": "actionCard",
                "actionCard": {
                    "title": title,
                    "text": md_body,
                    "singleTitle": "查看详情",
                    "singleURL": message.url or "https://dingtalk.com",
                },
            }
        else:
            md_body = message.render_markdown()
            if keyword and keyword not in md_body:
                md_body = f"**[{keyword}]**\n\n{md_body}"
            if mobiles:
                md_body += "\n\n" + " ".join(f"@{m}" for m in mobiles)
            payload = {
                "msgtype": "markdown",
                "markdown": {"title": title, "text": md_body},
                "at": at_block,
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
                request_summary={"msgtype": payload["msgtype"], "title": title},
            )

        # 310000 = security keyword/sign/ip error, 300001 = invalid token
        retryable = resp.status_code >= 500 or resp.status_code == 429 or errcode in (None, -1)
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("errmsg") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"msgtype": payload["msgtype"], "title": title},
        )

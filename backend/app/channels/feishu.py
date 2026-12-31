from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult

_LEVEL_COLOR = {
    "debug": "grey",
    "info": "blue",
    "warning": "orange",
    "error": "red",
    "critical": "red",
}


class FeishuWebhookChannel(BaseChannel):
    channel_type = "feishu_webhook"
    display_name = "飞书群机器人"
    category = "domestic"
    description = "通过飞书自定义群机器人 Webhook 发送文本、富文本或交互卡片消息，支持加签校验"
    fields = [
        FieldSpec(
            name="webhook_url",
            label="Webhook 地址",
            type="password",
            required=True,
            secret=True,
            placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/xxxx",
        ),
        FieldSpec(
            name="secret",
            label="签名校验密钥（可选）",
            type="password",
            required=False,
            secret=True,
            placeholder="开启飞书签名校验时填写",
        ),
        FieldSpec(
            name="keyword",
            label="自定义关键词（可选）",
            type="text",
            required=False,
        ),
        FieldSpec(
            name="msg_type",
            label="消息类型",
            type="select",
            default="interactive",
            options=[
                {"label": "消息卡片 (Interactive Card)", "value": "interactive"},
                {"label": "纯文本 (Text)", "value": "text"},
                {"label": "富文本 (Post)", "value": "post"},
            ],
        ),
    ]

    def _sign(self, timestamp: str, secret: str) -> str:
        string_to_sign = f"{timestamp}\n{secret}"
        hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
        return base64.b64encode(hmac_code).decode("utf-8")

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = str(config["webhook_url"]).strip()
        secret = (config.get("secret") or "").strip()
        keyword = (config.get("keyword") or "").strip()
        msg_type = config.get("msg_type") or "interactive"

        title = message.title or "NAS 通知"
        if keyword and keyword not in title and keyword not in message.content:
            title = f"[{keyword}] {title}"

        if msg_type == "text":
            payload: dict[str, Any] = {
                "msg_type": "text",
                "content": {"text": f"{title}\n{message.content}" + (f"\n链接: {message.url}" if message.url else "")},
            }
        elif msg_type == "post":
            lines: list[list[dict[str, Any]]] = [[{"tag": "text", "text": message.content}]]
            if message.url:
                lines.append([{"tag": "a", "text": "查看详情", "href": message.url}])
            payload = {
                "msg_type": "post",
                "content": {
                    "post": {
                        "zh_cn": {
                            "title": title,
                            "content": lines,
                        }
                    }
                },
            }
        else:
            elements: list[dict[str, Any]] = [
                {"tag": "markdown", "content": message.content},
            ]
            if message.tags:
                elements.append(
                    {
                        "tag": "note",
                        "elements": [
                            {"tag": "plain_text", "content": f"级别: {message.level.upper()} | 标签: {', '.join(message.tags)}"}
                        ],
                    }
                )
            if message.url:
                elements.append(
                    {
                        "tag": "action",
                        "actions": [
                            {
                                "tag": "button",
                                "text": {"tag": "plain_text", "content": "查看详情"},
                                "type": "primary",
                                "url": message.url,
                            }
                        ],
                    }
                )
            payload = {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "title": {"tag": "plain_text", "content": title},
                        "template": _LEVEL_COLOR.get(message.level, "blue"),
                    },
                    "elements": elements,
                },
            }

        if secret:
            ts = str(int(time.time()))
            payload["timestamp"] = ts
            payload["sign"] = self._sign(ts, secret)

        resp = await http_client.post(url, json=payload)
        body_text = resp.text[:2000]
        try:
            data = resp.json()
        except Exception:
            data = {}

        code = data.get("code", data.get("StatusCode"))
        if resp.status_code == 200 and code == 0:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"msg_type": payload["msg_type"], "title": title},
            )

        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("msg") or data.get("StatusMessage") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"msg_type": payload["msg_type"], "title": title},
        )

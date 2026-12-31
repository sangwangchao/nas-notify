from __future__ import annotations

import json
from typing import Any

import httpx
from jinja2.sandbox import SandboxedEnvironment

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult

_jinja_env = SandboxedEnvironment(autoescape=False)


class CustomWebhookChannel(BaseChannel):
    channel_type = "custom_webhook"
    display_name = "通用自定义 Webhook"
    category = "generic"
    description = "向任意 HTTP 接口发送自定义 Method、Headers 和 Jinja2 Body 模板"
    fields = [
        FieldSpec(
            name="url",
            label="目标 URL",
            type="text",
            required=True,
            placeholder="https://example.com/webhook",
        ),
        FieldSpec(
            name="method",
            label="HTTP 方法",
            type="select",
            default="POST",
            options=[
                {"label": "POST", "value": "POST"},
                {"label": "PUT", "value": "PUT"},
                {"label": "GET", "value": "GET"},
            ],
        ),
        FieldSpec(
            name="content_type",
            label="Content-Type",
            type="select",
            default="application/json",
            options=[
                {"label": "application/json", "value": "application/json"},
                {"label": "application/x-www-form-urlencoded", "value": "application/x-www-form-urlencoded"},
                {"label": "text/plain", "value": "text/plain"},
            ],
        ),
        FieldSpec(
            name="headers_json",
            label="附加请求头 (JSON 对象，可选)",
            type="textarea",
            required=False,
            placeholder='{"X-Custom": "value"}',
        ),
        FieldSpec(
            name="auth_header",
            label="Authorization 请求头（加密保存，可选）",
            type="password",
            required=False,
            secret=True,
            placeholder="Bearer your-token",
        ),
        FieldSpec(
            name="body_template",
            label="Body 模板 (Jinja2，留空发送默认 JSON)",
            type="textarea",
            required=False,
            placeholder='{"title": {{ title | tojson }}, "content": {{ content | tojson }}, "level": {{ level | tojson }}}',
        ),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        url = str(config["url"]).strip()
        method = str(config.get("method") or "POST").upper()
        content_type = str(config.get("content_type") or "application/json")

        headers: dict[str, str] = {"Content-Type": content_type}
        raw_headers = (config.get("headers_json") or "").strip()
        if raw_headers:
            try:
                parsed_headers = json.loads(raw_headers)
                if isinstance(parsed_headers, dict):
                    headers.update({str(k): str(v) for k, v in parsed_headers.items()})
            except json.JSONDecodeError as exc:
                return SendResult(
                    success=False,
                    error_message=f"headers_json 格式错误: {exc}",
                    retryable=False,
                )

        if config.get("auth_header"):
            headers["Authorization"] = str(config["auth_header"]).strip()

        ctx = {
            "title": message.title,
            "content": message.content,
            "level": message.level,
            "format": message.format,
            "tags": message.tags,
            "url": message.url or "",
            "image_url": message.image_url or "",
            "timestamp": message.timestamp.isoformat(),
            "extra": message.extra,
        }

        body_template = (config.get("body_template") or "").strip()
        if method == "GET":
            resp = await http_client.get(url, headers=headers, params={"title": message.title, "content": message.content, "level": message.level})
        else:
            if body_template:
                try:
                    rendered = _jinja_env.from_string(body_template).render(**ctx)
                except Exception as exc:
                    return SendResult(
                        success=False,
                        error_message=f"Body 模板渲染失败: {exc}",
                        retryable=False,
                    )
                resp = await http_client.request(method, url, headers=headers, content=rendered.encode("utf-8"))
            else:
                resp = await http_client.request(method, url, headers=headers, json=ctx)

        body_text = resp.text[:2000]
        if 200 <= resp.status_code < 300:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"method": method, "url": url},
            )

        retryable = resp.status_code >= 500 or resp.status_code == 429
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"method": method, "url": url},
        )

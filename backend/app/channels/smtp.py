from __future__ import annotations

from email.message import EmailMessage
from typing import Any

import aiosmtplib
import httpx
import markdown as md_lib

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult


class SMTPChannel(BaseChannel):
    channel_type = "smtp"
    display_name = "邮件 (SMTP)"
    category = "generic"
    description = "通过 SMTP 服务器发送纯文本与 HTML 邮件通知（支持 TLS / STARTTLS）"
    fields = [
        FieldSpec(name="host", label="SMTP 服务器地址", type="text", required=True, placeholder="smtp.qq.com"),
        FieldSpec(name="port", label="端口", type="number", required=True, default=465, placeholder="465 或 587"),
        FieldSpec(
            name="security",
            label="加密方式",
            type="select",
            default="ssl",
            options=[
                {"label": "SSL/TLS (465)", "value": "ssl"},
                {"label": "STARTTLS (587)", "value": "starttls"},
                {"label": "无加密 (25)", "value": "none"},
            ],
        ),
        FieldSpec(name="username", label="发件账号", type="text", required=True, placeholder="user@example.com"),
        FieldSpec(name="password", label="密码 / 授权码", type="password", required=True, secret=True),
        FieldSpec(name="from_addr", label="发件人地址（留空同发件账号）", type="text", required=False),
        FieldSpec(
            name="to_addrs",
            label="收件人列表（逗号分隔）",
            type="text",
            required=True,
            placeholder="a@example.com,b@example.com",
        ),
    ]

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        host = str(config["host"]).strip()
        port = int(config.get("port") or 465)
        security = str(config.get("security") or "ssl").lower()
        username = str(config["username"]).strip()
        password = str(config["password"])
        from_addr = str(config.get("from_addr") or username).strip()
        recipients = [r.strip() for r in str(config["to_addrs"]).split(",") if r.strip()]

        if not recipients:
            return SendResult(success=False, error_message="收件人地址为空", retryable=False)

        email_msg = EmailMessage()
        email_msg["Subject"] = message.title or "NAS 通知"
        email_msg["From"] = from_addr
        email_msg["To"] = ", ".join(recipients)
        email_msg.set_content(message.render_plain_text())

        html_body = md_lib.markdown(message.render_markdown(), extensions=["fenced_code", "tables", "nl2br"])
        email_msg.add_alternative(
            f"<html><body style='font-family:sans-serif;line-height:1.6'>{html_body}</body></html>",
            subtype="html",
        )

        use_tls = security == "ssl"
        start_tls = security == "starttls"

        try:
            await aiosmtplib.send(
                email_msg,
                hostname=host,
                port=port,
                username=username,
                password=password,
                use_tls=use_tls,
                start_tls=start_tls,
                timeout=15,
            )
            return SendResult(
                success=True,
                status_code=250,
                response_body="SMTP sent OK",
                request_summary={"host": host, "to": recipients, "subject": email_msg["Subject"]},
            )
        except aiosmtplib.SMTPAuthenticationError as exc:
            return SendResult(
                success=False,
                error_message=f"SMTP 认证失败: {exc}",
                retryable=False,
                request_summary={"host": host, "to": recipients},
            )
        except Exception as exc:
            return SendResult(
                success=False,
                error_message=f"SMTP 发送异常: {exc}",
                retryable=True,
                request_summary={"host": host, "to": recipients},
            )

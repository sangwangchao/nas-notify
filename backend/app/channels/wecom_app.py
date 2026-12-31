from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.channels.base import BaseChannel, FieldSpec, NormalizedMessage, SendResult

# In-memory access_token cache keyed by (base_url, corpid, corpsecret)
_token_cache: dict[tuple[str, str, str], tuple[str, float]] = {}
_token_lock = asyncio.Lock()


def clear_wecom_token_cache() -> None:
    _token_cache.clear()


class WeComAppChannel(BaseChannel):
    channel_type = "wecom_app"
    display_name = "企业微信自建应用"
    category = "domestic"
    description = "通过企业微信自建应用推送消息（可在个人微信中直接接收），支持配置自定义反代地址规避 NAS 动态公网 IP 白名单限制"
    supports_custom_base_url = True
    default_base_url = "https://qyapi.weixin.qq.com"
    fields = [
        FieldSpec(
            name="corpid",
            label="企业 ID (CorpID)",
            type="text",
            required=True,
            placeholder="wwxxxxxxxxxxxxxxxx",
        ),
        FieldSpec(
            name="corpsecret",
            label="应用 Secret (CorpSecret)",
            type="password",
            required=True,
            secret=True,
        ),
        FieldSpec(
            name="agentid",
            label="应用 AgentID",
            type="number",
            required=True,
            placeholder="1000002",
        ),
        FieldSpec(
            name="touser",
            label="接收用户 (ToUser)",
            type="text",
            default="@all",
            placeholder="@all 或 user1|user2",
        ),
        FieldSpec(
            name="toparty",
            label="接收部门 (ToParty，可选)",
            type="text",
            required=False,
        ),
        FieldSpec(
            name="msg_type",
            label="消息类型",
            type="select",
            default="textcard",
            options=[
                {"label": "文本卡片 (TextCard，个人微信体验最佳)", "value": "textcard"},
                {"label": "纯文本 (Text)", "value": "text"},
                {"label": "Markdown（仅企业微信客户端显示）", "value": "markdown"},
            ],
        ),
    ]

    async def _get_access_token(
        self,
        api_base: str,
        corpid: str,
        corpsecret: str,
        http_client: httpx.AsyncClient,
        force_refresh: bool = False,
    ) -> tuple[str | None, str | None, int | None]:
        cache_key = (api_base, corpid, corpsecret)
        now = time.monotonic()

        if not force_refresh:
            cached = _token_cache.get(cache_key)
            if cached and cached[1] > now + 60:
                return cached[0], None, 200

        async with _token_lock:
            if not force_refresh:
                cached = _token_cache.get(cache_key)
                if cached and cached[1] > now + 60:
                    return cached[0], None, 200

            url = f"{api_base}/cgi-bin/gettoken"
            resp = await http_client.get(
                url,
                params={"corpid": corpid, "corpsecret": corpsecret},
            )
            try:
                data = resp.json()
            except Exception:
                return None, f"获取企业微信 access_token 失败: HTTP {resp.status_code}", resp.status_code

            if resp.status_code == 200 and data.get("errcode") == 0 and data.get("access_token"):
                expires_in = int(data.get("expires_in", 7200))
                _token_cache[cache_key] = (data["access_token"], time.monotonic() + expires_in)
                return data["access_token"], None, 200

            return None, data.get("errmsg") or f"errcode={data.get('errcode')}", resp.status_code

    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        api_base = (base_url or self.default_base_url or "https://qyapi.weixin.qq.com").rstrip("/")
        corpid = str(config["corpid"]).strip()
        corpsecret = str(config["corpsecret"]).strip()
        agentid = int(config["agentid"])
        touser = str(config.get("touser") or "@all").strip()
        toparty = str(config.get("toparty") or "").strip()
        msg_type = config.get("msg_type") or "textcard"

        token, token_err, token_status = await self._get_access_token(
            api_base, corpid, corpsecret, http_client
        )
        if not token:
            return SendResult(
                success=False,
                status_code=token_status,
                error_message=f"获取 access_token 失败: {token_err}",
                retryable=(token_status or 0) >= 500,
                request_summary={"api_base": api_base, "agentid": agentid},
            )

        payload: dict[str, Any] = {
            "touser": touser,
            "agentid": agentid,
            "msgtype": msg_type,
        }
        if toparty:
            payload["toparty"] = toparty

        if msg_type == "text":
            payload["text"] = {"content": message.render_plain_text()[:2048]}
        elif msg_type == "markdown":
            payload["markdown"] = {"content": message.render_markdown()[:2048]}
        else:
            payload["msgtype"] = "textcard"
            payload["textcard"] = {
                "title": (message.title or "NAS 通知")[:128],
                "description": message.content[:512],
                "url": message.url or "https://work.weixin.qq.com",
                "btntxt": "查看详情",
            }

        send_url = f"{api_base}/cgi-bin/message/send"
        resp = await http_client.post(send_url, params={"access_token": token}, json=payload)
        try:
            data = resp.json()
        except Exception:
            data = {}

        # Expired token -> refresh once and retry immediately
        if data.get("errcode") in (40014, 42001):
            token, token_err, token_status = await self._get_access_token(
                api_base, corpid, corpsecret, http_client, force_refresh=True
            )
            if token:
                resp = await http_client.post(send_url, params={"access_token": token}, json=payload)
                try:
                    data = resp.json()
                except Exception:
                    data = {}

        body_text = resp.text[:2000]
        errcode = data.get("errcode")
        if resp.status_code == 200 and errcode == 0:
            return SendResult(
                success=True,
                status_code=resp.status_code,
                response_body=body_text,
                request_summary={"api_base": api_base, "agentid": agentid, "msgtype": payload["msgtype"]},
            )

        # 60020 = IP not in whitelist (not retryable without proxy/base_url change)
        retryable = resp.status_code >= 500 or resp.status_code == 429 or errcode in (None, -1)
        return SendResult(
            success=False,
            status_code=resp.status_code,
            response_body=body_text,
            error_message=data.get("errmsg") or f"HTTP {resp.status_code}",
            retryable=retryable,
            request_summary={"api_base": api_base, "agentid": agentid, "msgtype": payload["msgtype"]},
        )

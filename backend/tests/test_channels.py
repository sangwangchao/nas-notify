from __future__ import annotations

import httpx
import pytest
import respx

from app.channels import NormalizedMessage, get_channel_provider, list_channel_metas
from app.channels.wecom_app import clear_wecom_token_cache
from app.core.http_client import resolve_proxy_url


def test_registry_has_all_15_channels():
    metas = list_channel_metas()
    types = {m.type for m in metas}
    expected = {
        "dingtalk_webhook",
        "wecom_webhook",
        "wecom_app",
        "serverchan",
        "pushplus",
        "wxpusher",
        "feishu_webhook",
        "custom_webhook",
        "smtp",
        "bark",
        "telegram",
        "ntfy",
        "gotify",
        "discord",
        "slack",
    }
    assert expected.issubset(types)


def test_proxy_url_resolution():
    assert resolve_proxy_url("inherit", "http://ch:8080", "http://global:7890") == "http://global:7890"
    assert resolve_proxy_url("none", "http://ch:8080", "http://global:7890") is None
    assert resolve_proxy_url("custom", "socks5://127.0.0.1:1080", "http://global:7890") == "socks5://127.0.0.1:1080"


@pytest.mark.asyncio
async def test_dingtalk_webhook_sign_and_keyword():
    provider = get_channel_provider("dingtalk_webhook")
    assert provider is not None

    with respx.mock as mock:
        route = mock.post(url__startswith="https://oapi.dingtalk.com/robot/send").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        )
        async with httpx.AsyncClient() as client:
            res = await provider.send(
                NormalizedMessage(title="磁盘告警", content="空间不足"),
                {
                    "webhook_url": "my_token_123",
                    "secret": "SECtestsecret",
                    "keyword": "NAS",
                    "msg_type": "markdown",
                },
                client,
            )
        assert res.success is True
        assert route.called
        req = route.calls[0].request
        assert "timestamp=" in str(req.url)
        assert "sign=" in str(req.url)
        assert "[NAS]" in req.content.decode("utf-8")


@pytest.mark.asyncio
async def test_wecom_app_reverse_proxy_and_token_cache():
    clear_wecom_token_cache()
    provider = get_channel_provider("wecom_app")
    assert provider is not None

    with respx.mock as mock:
        token_route = mock.get("https://wecom-proxy.my-nas.com/cgi-bin/gettoken").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "access_token": "tok_abc", "expires_in": 7200})
        )
        send_route = mock.post("https://wecom-proxy.my-nas.com/cgi-bin/message/send").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        )
        cfg = {"corpid": "ww123", "corpsecret": "sec456", "agentid": 1000002, "touser": "@all", "msg_type": "textcard"}
        async with httpx.AsyncClient() as client:
            res1 = await provider.send(
                NormalizedMessage(title="测试1", content="正文1"),
                cfg,
                client,
                base_url="https://wecom-proxy.my-nas.com",
            )
            res2 = await provider.send(
                NormalizedMessage(title="测试2", content="正文2"),
                cfg,
                client,
                base_url="https://wecom-proxy.my-nas.com",
            )
        assert res1.success is True
        assert res2.success is True
        # Cached access_token means gettoken was called only once
        assert token_route.call_count == 1
        assert send_route.call_count == 2


@pytest.mark.asyncio
async def test_feishu_and_wechat_third_party_channels():
    feishu = get_channel_provider("feishu_webhook")
    serverchan = get_channel_provider("serverchan")
    pushplus = get_channel_provider("pushplus")
    wxpusher = get_channel_provider("wxpusher")
    telegram = get_channel_provider("telegram")
    custom_wh = get_channel_provider("custom_webhook")
    assert all([feishu, serverchan, pushplus, wxpusher, telegram, custom_wh])

    with respx.mock as mock:
        mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/abc").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "success"})
        )
        mock.post("https://sctapi.ftqq.com/SCT12345.send").mock(
            return_value=httpx.Response(200, json={"code": 0, "message": "ok"})
        )
        mock.post("https://www.pushplus.plus/send").mock(
            return_value=httpx.Response(200, json={"code": 200, "msg": "ok"})
        )
        mock.post("https://wxpusher.zjiecode.com/api/send/message").mock(
            return_value=httpx.Response(200, json={"code": 1000, "msg": "ok"})
        )
        mock.post("https://tg-proxy.example.com/bot123:XYZ/sendMessage").mock(
            return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        )
        mock.post("https://custom.local/notify").mock(
            return_value=httpx.Response(201, text="created")
        )

        msg = NormalizedMessage(title="告警标题", content="测试正文", level="warning", tags=["nas"])
        async with httpx.AsyncClient() as client:
            assert (await feishu.send(msg, {"webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/abc", "secret": "mysec"}, client)).success
            assert (await serverchan.send(msg, {"send_key": "SCT12345"}, client)).success
            assert (await pushplus.send(msg, {"token": "pp_tok"}, client)).success
            assert (await wxpusher.send(msg, {"app_token": "AT_1", "uids": "UID_1"}, client)).success
            assert (
                await telegram.send(
                    msg,
                    {"bot_token": "123:XYZ", "chat_id": "-1001", "parse_mode": "HTML"},
                    client,
                    base_url="https://tg-proxy.example.com",
                )
            ).success
            assert (
                await custom_wh.send(
                    msg,
                    {
                        "url": "https://custom.local/notify",
                        "method": "POST",
                        "body_template": '{"msg": {{ title | tojson }}}',
                    },
                    client,
                )
            ).success

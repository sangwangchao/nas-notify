from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.core.database import create_all_tables, dispose_engine, init_engine
from app.core.security import reset_secret_cache
from app.main import create_app
from app.services import dispatcher


@pytest.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_SECRET_KEY", "compat-test-master-secret-key")
    monkeypatch.setattr(dispatcher, "RETRY_BACKOFF_SECONDS", [0.0, 0.0, 0.0])
    get_settings.cache_clear()
    reset_secret_cache()

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'compat_test.db').as_posix()}"
    init_engine(db_url)
    await create_all_tables()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    await dispose_engine()
    get_settings.cache_clear()
    reset_secret_cache()


@pytest.mark.asyncio
async def test_all_8_compat_protocols_and_dual_credentials(client: AsyncClient):
    # Setup admin & create outbound channels (Feishu for endpoint-scoped, DingTalk for general API token)
    r = await client.post("/api/v1/auth/setup", json={"username": "admin", "password": "adminpassword"})
    assert r.status_code == 201
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    ch_ep = (
        await client.post(
            "/api/v1/channels",
            headers=headers,
            json={
                "name": "端点专属飞书",
                "type": "feishu_webhook",
                "config": {"webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/ep_target"},
            },
        )
    ).json()

    ch_tok = (
        await client.post(
            "/api/v1/channels",
            headers=headers,
            json={
                "name": "通用钉钉",
                "type": "dingtalk_webhook",
                "config": {"webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=tok_target"},
            },
        )
    ).json()

    # Create an InboundEndpoint with default tags
    ep = (
        await client.post(
            "/api/v1/endpoints",
            headers=headers,
            json={
                "name": "影音与下载兼容入口",
                "preset_type": "generic_json",
                "default_level": "info",
                "default_tags": ["media-stack"],
            },
        )
    ).json()
    ep_key = ep["endpoint_key"]

    # Create API Token
    api_token = (
        await client.post("/api/v1/tokens", headers=headers, json={"name": "Compat Global Token"})
    ).json()["token"]

    # Rule 1: endpoint-specific -> Feishu (stop_on_match=True)
    await client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "name": "按来源端点分发到飞书",
            "priority": 10,
            "stop_on_match": True,
            "match_conditions": {"endpoint_ids": [ep["id"]]},
            "targets": [{"primary_channel_id": ch_ep["id"], "fallback_channel_ids": [], "max_retries": 1}],
        },
    )

    # Rule 2: fallback catch-all -> DingTalk (matches API Token calls)
    await client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "name": "通用兜底到钉钉",
            "priority": 100,
            "match_conditions": {},
            "targets": [{"primary_channel_id": ch_tok["id"], "fallback_channel_ids": [], "max_retries": 1}],
        },
    )

    # Gotify health & version probes
    assert (await client.get("/compat/gotify/health")).json()["health"] == "green"
    assert "version" in (await client.get("/compat/gotify/version")).json()

    # Invalid credential rejected
    r_unauth = await client.post("/compat/gotify/message?token=bad_token", json={"title": "x", "message": "y"})
    assert r_unauth.status_code == 401

    # Unknown compat path returns 404 (not SPA index.html)
    assert (await client.get("/compat/does-not-exist")).status_code == 404

    with respx.mock as mock:
        feishu_mock = mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/ep_target").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "success"})
        )
        dingtalk_mock = mock.post(url__startswith="https://oapi.dingtalk.com/robot/send").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        )

        # 1) Gotify via endpoint_key (priority 8 -> error, routed to Feishu)
        r_g = await client.post(
            f"/compat/gotify/message?token={ep_key}&sync=true",
            json={"title": "Sonarr 告警", "message": "索引器连接失败", "priority": 8},
        )
        assert r_g.status_code == 200
        assert r_g.json()["title"] == "Sonarr 告警"
        gotify_msg_id = r_g.json()["id"]
        assert r_g.headers["x-nas-notify-message-id"] == str(gotify_msg_id)
        assert r_g.headers["x-nas-notify-status"] == "success"

        # Verify endpoint tags + level mapping persisted
        detail = (await client.get(f"/api/v1/messages/{gotify_msg_id}", headers=headers)).json()
        assert detail["level"] == "error"
        assert "media-stack" in detail["tags"]
        assert "gotify" in detail["tags"]
        assert detail["status"] == "success"

        # 2) Bark POST /push + GET 3-segment + GET 2-segment
        assert (
            await client.post(
                "/compat/bark/push?sync=true",
                json={"device_key": ep_key, "title": "青龙任务", "body": "签到完成", "group": "ql"},
            )
        ).json()["code"] == 200
        assert (await client.get(f"/compat/bark/{ep_key}/标题测试/正文测试?sync=true")).json()["code"] == 200
        assert (await client.get(f"/compat/bark/{api_token}/纯正文测试?sync=true")).json()["code"] == 200

        # 3) ServerChan POST & GET
        assert (
            await client.post(
                f"/compat/serverchan/{ep_key}.send?sync=true",
                json={"title": "Server酱标题", "desp": "Markdown 正文"},
            )
        ).json()["code"] == 0

        # 4) DingTalk Robot compat (via API Token -> routed to DingTalk outbound!)
        assert (
            await client.post(
                f"/compat/dingtalk/robot/send?access_token={api_token}&sync=true",
                json={"msgtype": "markdown", "markdown": {"title": "钉钉入站", "text": "**内容**"}},
            )
        ).json()["errcode"] == 0

        # 5) WeCom Robot compat (via endpoint_key)
        assert (
            await client.post(
                f"/compat/wecom/cgi-bin/webhook/send?key={ep_key}&sync=true",
                json={"msgtype": "markdown", "markdown": {"content": "### MoviePilot\n影片整理完成"}},
            )
        ).json()["errcode"] == 0

        # 6) Feishu Robot compat (via endpoint_key)
        assert (
            await client.post(
                f"/compat/feishu/open-apis/bot/v2/hook/{ep_key}?sync=true",
                json={
                    "msg_type": "interactive",
                    "card": {
                        "header": {"title": {"content": "飞书卡片入站"}},
                        "elements": [{"tag": "markdown", "content": "测试内容"}],
                    },
                },
            )
        ).json()["code"] == 0

        # 7) Discord 2-segment Webhook compat (via endpoint_key)
        r_dc = await client.post(
            f"/compat/discord/api/webhooks/123456789/{ep_key}?sync=true",
            json={"embeds": [{"title": "Radarr 入库", "description": "沙丘2 已下载完成", "color": 0xEF4444}]},
        )
        assert r_dc.status_code == 200

        # 8) Slack 3-segment Webhook compat (via API Token)
        r_sl = await client.post(
            f"/compat/slack/services/T000/B000/{api_token}?sync=true",
            json={"text": "Grafana CPU 告警", "blocks": [{"type": "header", "text": {"text": "CPU 95%"}}]},
        )
        assert r_sl.status_code == 200
        assert r_sl.text == "ok"

        # 7 endpoint_key requests went to Feishu; 3 API Token requests went to DingTalk
        assert feishu_mock.call_count == 7
        assert dingtalk_mock.call_count == 3

    # Disabling endpoint rejects subsequent compat calls using endpoint_key
    await client.put(f"/api/v1/endpoints/{ep['id']}", headers=headers, json={"enabled": False})
    r_disabled = await client.post(
        f"/compat/gotify/message?token={ep_key}",
        json={"title": "blocked", "message": "should fail"},
    )
    assert r_disabled.status_code == 403

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.config import get_settings
from app.core.database import create_all_tables, dispose_engine, get_session_factory, init_engine
from app.core.security import reset_secret_cache
from app.main import create_app
from app.models.channel import Channel
from app.services import dispatcher


@pytest.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_SECRET_KEY", "test-master-secret-key-for-pytest-only")
    monkeypatch.setattr(dispatcher, "RETRY_BACKOFF_SECONDS", [0.0, 0.0, 0.0])
    get_settings.cache_clear()
    reset_secret_cache()

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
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
async def test_full_lifecycle_rbac_encryption_failover_and_resend(client: AsyncClient):
    # 1. System initially uninitialized
    r = await client.get("/api/v1/system/status")
    assert r.status_code == 200
    assert r.json()["initialized"] is False

    # 2. First-run admin setup
    r = await client.post("/api/v1/auth/setup", json={"username": "admin", "password": "adminpassword"})
    assert r.status_code == 201
    admin_token = r.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Setup endpoint permanently locked
    r_dup = await client.post("/api/v1/auth/setup", json={"username": "admin2", "password": "password2"})
    assert r_dup.status_code == 403

    # 3. Admin creates a public DingTalk channel (will simulate failure) and a public Feishu channel (backup)
    r_ch1 = await client.post(
        "/api/v1/channels",
        headers=admin_headers,
        json={
            "name": "公共钉钉主渠道",
            "type": "dingtalk_webhook",
            "is_public": True,
            "config": {
                "webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=super_secret_token",
                "secret": "SEC_very_secret_sign",
                "msg_type": "markdown",
            },
        },
    )
    assert r_ch1.status_code == 201
    ch_primary_id = r_ch1.json()["id"]
    # Returned secret is masked
    assert "super_secret_token" not in json.dumps(r_ch1.json())

    # Verify DB stores ciphertext, not plaintext secret
    factory = get_session_factory()
    async with factory() as db:
        row = (await db.execute(select(Channel).where(Channel.id == ch_primary_id))).scalar_one()
        assert "super_secret_token" not in row.config_encrypted
        assert "SEC_very_secret_sign" not in row.config_encrypted

    r_ch2 = await client.post(
        "/api/v1/channels",
        headers=admin_headers,
        json={
            "name": "公共飞书备用渠道",
            "type": "feishu_webhook",
            "is_public": True,
            "config": {
                "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/backup_hook",
                "msg_type": "interactive",
            },
        },
    )
    assert r_ch2.status_code == 201
    ch_backup_id = r_ch2.json()["id"]

    # 4. Admin creates regular user 'alice'
    r_u = await client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={"username": "alice", "password": "alicepassword", "role": "user"},
    )
    assert r_u.status_code == 201

    r_login = await client.post("/api/v1/auth/login", json={"username": "alice", "password": "alicepassword"})
    assert r_login.status_code == 200
    alice_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    # Alice sees public channels with empty config and can_edit=False
    r_list = await client.get("/api/v1/channels", headers=alice_headers)
    assert r_list.status_code == 200
    public_chs = {c["id"]: c for c in r_list.json()}
    assert ch_primary_id in public_chs
    assert public_chs[ch_primary_id]["config"] == {}
    assert public_chs[ch_primary_id]["can_edit"] is False

    # Alice cannot edit admin's public channel or access admin endpoints
    assert (await client.put(f"/api/v1/channels/{ch_primary_id}", headers=alice_headers, json={"name": "hack"})).status_code == 403
    assert (await client.get("/api/v1/admin/users", headers=alice_headers)).status_code == 403

    # 5. Alice creates an inbound webhook endpoint with HMAC-SHA256 auth and Uptime Kuma preset
    r_ep = await client.post(
        "/api/v1/endpoints",
        headers=alice_headers,
        json={
            "name": "Uptime Kuma 告警入口",
            "auth_type": "hmac_sha256",
            "auth_secret": "hmac_secret_123",
            "preset_type": "uptime_kuma",
            "default_tags": ["homelab"],
        },
    )
    assert r_ep.status_code == 201
    ep = r_ep.json()

    # 6. Alice creates a routing rule using Admin's public channels with failover (Primary DingTalk -> Backup Feishu)
    r_rule = await client.post(
        "/api/v1/rules",
        headers=alice_headers,
        json={
            "name": "故障告警主备路由",
            "priority": 10,
            "match_conditions": {"endpoint_ids": [ep["id"]], "levels": ["error"]},
            "targets": [
                {
                    "primary_channel_id": ch_primary_id,
                    "fallback_channel_ids": [ch_backup_id],
                    "max_retries": 2,
                }
            ],
        },
    )
    assert r_rule.status_code == 201

    # 7. Test online template debugger (dry-run shows matched rule and failover channels)
    sample_kuma = {
        "heartbeat": {"status": 0, "msg": "Connection refused"},
        "monitor": {"name": "Emby", "url": "http://192.168.1.5:8096"},
        "msg": "Emby is DOWN",
    }
    r_dbg = await client.post(
        "/api/v1/endpoints/debug-template",
        headers=alice_headers,
        json={
            "payload": sample_kuma,
            "preset_type": "uptime_kuma",
            "default_tags": ["homelab"],
            "endpoint_id": ep["id"],
        },
    )
    assert r_dbg.status_code == 200
    dbg = r_dbg.json()
    assert dbg["ok"] is True
    assert dbg["message"]["level"] == "error"
    assert len(dbg["matched_rules"]) == 1
    assert dbg["matched_rules"][0]["target_groups"][0]["primary_channel_id"] == ch_primary_id

    # 8. Send real webhook -> DingTalk returns 500 twice, automatically fails over to Feishu (200 OK)
    raw_body = json.dumps(sample_kuma).encode("utf-8")
    good_sig = "sha256=" + hmac.new(b"hmac_secret_123", raw_body, hashlib.sha256).hexdigest()

    # Bad signature rejected
    r_bad = await client.post(f"/hook/{ep['endpoint_key']}?sync=true", content=raw_body, headers={"Content-Type": "application/json", "X-Signature-256": "sha256=wrong"})
    assert r_bad.status_code == 401

    with respx.mock as mock:
        dt_route = mock.post(url__startswith="https://oapi.dingtalk.com/robot/send").mock(
            return_value=httpx.Response(500, text="server error")
        )
        fs_route = mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/backup_hook").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "ok"})
        )

        r_hook = await client.post(
            f"/hook/{ep['endpoint_key']}?sync=true",
            content=raw_body,
            headers={"Content-Type": "application/json", "X-Signature-256": good_sig},
        )
        assert r_hook.status_code == 200
        assert r_hook.json()["status"] == "success"
        msg_id = r_hook.json()["message_id"]
        assert dt_route.call_count == 2  # Retried max_retries=2
        assert fs_route.call_count == 1  # Failover succeeded

    # Inspect message delivery timeline
    r_detail = await client.get(f"/api/v1/messages/{msg_id}", headers=alice_headers)
    assert r_detail.status_code == 200
    deliveries = r_detail.json()["deliveries"]
    assert len(deliveries) == 2
    assert deliveries[0]["status"] == "failed" and deliveries[0]["is_fallback"] is False and deliveries[0]["attempt_count"] == 2
    assert deliveries[1]["status"] == "success" and deliveries[1]["is_fallback"] is True

    # 9. Manual resend on failed delivery log now succeeds when DingTalk recovers
    failed_log_id = deliveries[0]["id"]
    with respx.mock as mock:
        mock.post(url__startswith="https://oapi.dingtalk.com/robot/send").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        )
        r_resend = await client.post(f"/api/v1/logs/{failed_log_id}/resend", headers=alice_headers)
        assert r_resend.status_code == 200
        assert r_resend.json()["status"] == "success"

    # 10. Alice creates API Token and calls GET/POST /api/v1/push directly
    r_tok = await client.post("/api/v1/tokens", headers=alice_headers, json={"name": "NAS Script"})
    assert r_tok.status_code == 201
    api_token = r_tok.json()["token"]

    with respx.mock as mock:
        mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/backup_hook").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "ok"})
        )
        r_push = await client.get(
            "/api/v1/push",
            params={
                "token": api_token,
                "title": "备份完成",
                "content": "每日快照已同步",
                "channel_ids": str(ch_backup_id),
                "sync": "true",
            },
        )
        assert r_push.status_code == 200
        assert r_push.json()["status"] == "success"

    # 11. Test server-side endpoint test-send (real send + cross-user 404 isolation)
    with respx.mock as mock:
        mock.post(url__startswith="https://oapi.dingtalk.com/robot/send").mock(
            return_value=httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        )
        r_ep_test = await client.post(
            f"/api/v1/endpoints/{ep['id']}/test-send",
            headers=alice_headers,
            json={"payload": sample_kuma},
        )
        assert r_ep_test.status_code == 200
        ep_res = r_ep_test.json()
        assert ep_res["ok"] is True
        assert ep_res["status"] == "success"
        assert len(ep_res["deliveries"]) == 1

    # Admin cannot invoke test-send on Alice's private endpoint
    assert (
        await client.post(
            f"/api/v1/endpoints/{ep['id']}/test-send",
            headers=admin_headers,
            json={"payload": sample_kuma},
        )
    ).status_code == 404

    # Dashboard stats reflect Alice's activity (3 messages total)
    r_stats = await client.get("/api/v1/dashboard/stats", headers=alice_headers)
    assert r_stats.status_code == 200
    assert r_stats.json()["total_messages"] == 3
    assert r_stats.json()["today_messages"] == 3


@pytest.mark.asyncio
async def test_spa_static_serving_and_api_404(client: AsyncClient):
    r_health = await client.get("/api/v1/system/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_404 = await client.get("/api/v1/non-existent-route")
    assert r_404.status_code == 404

    static_index = get_settings().static_dir / "index.html"
    if static_index.exists():
        r_root = await client.get("/")
        assert r_root.status_code == 200
        assert '<div id="app">' in r_root.text

        r_spa = await client.get("/channels")
        assert r_spa.status_code == 200
        assert '<div id="app">' in r_spa.text


@pytest.mark.asyncio
async def test_channel_test_draft_and_secret_merge(client: AsyncClient):
    r_setup = await client.post("/api/v1/auth/setup", json={"username": "admin", "password": "adminpassword"})
    assert r_setup.status_code == 201
    admin_headers = {"Authorization": f"Bearer {r_setup.json()['access_token']}"}

    # 1. Draft test with brand-new Feishu webhook config (not persisted to DB)
    with respx.mock as mock:
        fs_route = mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/draft_hook").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "success"})
        )
        r_draft = await client.post(
            "/api/v1/channels/test-draft",
            headers=admin_headers,
            json={
                "type": "feishu_webhook",
                "config": {
                    "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/draft_hook",
                    "secret": "draft_secret",
                    "msg_type": "interactive",
                },
                "title": "飞书试发标题",
                "content": "飞书试发内容",
                "level": "info",
            },
        )
        assert r_draft.status_code == 200
        body = r_draft.json()
        assert body["success"] is True
        assert body["status_code"] == 200
        assert fs_route.call_count == 1
        sent_json = json.loads(fs_route.calls[0].request.content.decode("utf-8"))
        assert sent_json["msg_type"] == "interactive"
        assert "sign" in sent_json and "timestamp" in sent_json

    # Confirm draft test did not create any channel row
    r_list = await client.get("/api/v1/channels", headers=admin_headers)
    assert r_list.status_code == 200
    assert r_list.json() == []

    # 2. Save a Feishu channel, then test-draft with masked placeholder secret + updated title
    r_create = await client.post(
        "/api/v1/channels",
        headers=admin_headers,
        json={
            "name": "我的飞书群",
            "type": "feishu_webhook",
            "is_public": True,
            "config": {
                "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/saved_hook",
                "secret": "saved_secret_xyz",
                "msg_type": "interactive",
            },
        },
    )
    assert r_create.status_code == 201
    saved = r_create.json()

    with respx.mock as mock:
        fs_saved = mock.post("https://open.feishu.cn/open-apis/bot/v2/hook/saved_hook").mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "success"})
        )
        r_merge = await client.post(
            "/api/v1/channels/test-draft",
            headers=admin_headers,
            json={
                "channel_id": saved["id"],
                "type": "feishu_webhook",
                "config": {
                    "webhook_url": saved["config"]["webhook_url"],  # masked placeholder
                    "secret": saved["config"]["secret"],  # masked placeholder
                    "msg_type": "text",
                },
                "title": "复用密钥试发",
                "content": "测试正文",
            },
        )
        assert r_merge.status_code == 200
        assert r_merge.json()["success"] is True
        assert fs_saved.call_count == 1
        sent_json = json.loads(fs_saved.calls[0].request.content.decode("utf-8"))
        assert sent_json["msg_type"] == "text"
        assert "sign" in sent_json

    # 3. Regular user cannot test-draft using admin's public channel_id
    r_u = await client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={"username": "bob", "password": "bobpassword", "role": "user"},
    )
    assert r_u.status_code == 201
    r_login = await client.post("/api/v1/auth/login", json={"username": "bob", "password": "bobpassword"})
    bob_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    r_forbid = await client.post(
        "/api/v1/channels/test-draft",
        headers=bob_headers,
        json={
            "channel_id": saved["id"],
            "type": "feishu_webhook",
            "config": {"webhook_url": "****"},
            "content": "hack",
        },
    )
    assert r_forbid.status_code == 403


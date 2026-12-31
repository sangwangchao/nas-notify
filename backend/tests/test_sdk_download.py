from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.core.database import create_all_tables, dispose_engine, init_engine
from app.core.security import reset_secret_cache
from app.main import create_app


@pytest.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_SECRET_KEY", "sdk-download-test-secret")
    get_settings.cache_clear()
    reset_secret_cache()

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'sdk_test.db').as_posix()}"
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
async def test_sdk_manifest_and_downloads(client: AsyncClient):
    r_manifest = await client.get("/sdk/manifest")
    assert r_manifest.status_code == 200
    manifest = r_manifest.json()
    paths = {f["path"] for f in manifest["files"]}
    assert "/sdk/python/nas_notify_sdk.py" in paths
    assert "/sdk/js/nas-notify-sdk.mjs" in paths
    assert "/sdk/js/nas-notify-sdk.cjs" in paths
    assert "/sdk/js/nas-notify-sdk.d.ts" in paths

    r_py = await client.get("/sdk/python/nas_notify_sdk.py")
    assert r_py.status_code == 200
    assert "class NasNotifyClient" in r_py.text

    r_mjs = await client.get("/sdk/js/nas-notify-sdk.mjs")
    assert r_mjs.status_code == 200
    assert "class NasNotifyClient" in r_mjs.text

    r_dts = await client.get("/sdk/js/nas-notify-sdk.d.ts")
    assert r_dts.status_code == 200
    assert "export interface SendOptions" in r_dts.text

    # Unknown SDK path returns 404 (not SPA HTML)
    assert (await client.get("/sdk/unknown/file.py")).status_code == 404

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx


def resolve_proxy_url(
    proxy_mode: str,
    channel_proxy_url: str | None,
    global_proxy_url: str | None,
) -> str | None:
    mode = (proxy_mode or "inherit").lower()
    if mode == "none":
        return None
    if mode == "custom":
        return channel_proxy_url.strip() if channel_proxy_url else None
    return global_proxy_url.strip() if global_proxy_url else None


@asynccontextmanager
async def create_http_client(
    proxy_url: str | None = None,
    timeout: float = 15.0,
) -> AsyncIterator[httpx.AsyncClient]:
    kwargs: dict = {
        "timeout": httpx.Timeout(timeout, connect=10.0),
        "follow_redirects": True,
        "headers": {"User-Agent": "nas-notify/0.1.0"},
    }
    if proxy_url:
        kwargs["proxy"] = proxy_url
    async with httpx.AsyncClient(**kwargs) as client:
        yield client

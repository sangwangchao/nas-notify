"""Zero-dependency Python SDK for nas-notify.

Supports:
- Sync (`NasNotifyClient`) & Async (`AsyncNasNotifyClient`) clients (Python 3.9+)
- API Token (`/api/v1/push`) and Inbound Endpoint (`/hook/{endpoint_key}` with HMAC-SHA256)
- Auto-configuration from environment variables (`from_env()`)
- Exponential backoff retries & `fail_silently` resilience for host apps
- Standard `logging.Handler` integration (`NasNotifyLogHandler`)
- Error notification decorator (`@client.notify_on_error`) & context manager (`watch_task`)
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import hmac
import inspect
import json
import logging
import os
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Iterator, Literal, TypeVar

__version__ = "0.1.0"
__all__ = [
    "AsyncNasNotifyClient",
    "NasNotifyClient",
    "NasNotifyError",
    "NasNotifyLogHandler",
    "NotifyLevel",
    "PushResponse",
    "__version__",
]

NotifyLevel = Literal["debug", "info", "warning", "error", "critical"]
MessageFormat = Literal["text", "markdown"]
WebhookAuthType = Literal["none", "hmac_sha256", "token_header", "token_query"]

F = TypeVar("F", bound=Callable[..., Any])


class NasNotifyError(Exception):
    """Raised when sending a notification fails and `fail_silently=False`."""

    def __init__(self, message: str, *, status_code: int | None = None, response_body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


@dataclass
class PushResponse:
    ok: bool
    status_code: int | None = None
    message_id: int | None = None
    status: str | None = None
    matched_targets: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class NasNotifyClient:
    """Synchronous zero-dependency client for nas-notify."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        endpoint_key: str | None = None,
        endpoint_secret: str | None = None,
        endpoint_auth_type: WebhookAuthType = "hmac_sha256",
        timeout: float = 10.0,
        max_retries: int = 2,
        retry_backoff: float = 0.5,
        fail_silently: bool = False,
        default_tags: list[str] | None = None,
        default_level: NotifyLevel = "info",
    ) -> None:
        if not base_url or not base_url.strip():
            raise ValueError("base_url is required")
        self.base_url = base_url.strip().rstrip("/")
        self.token = token.strip() if token else None
        self.endpoint_key = endpoint_key.strip() if endpoint_key else None
        self.endpoint_secret = endpoint_secret.strip() if endpoint_secret else None
        self.endpoint_auth_type: WebhookAuthType = endpoint_auth_type
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.fail_silently = bool(fail_silently)
        self.default_tags = list(default_tags or [])
        self.default_level: NotifyLevel = default_level

    @classmethod
    def from_env(
        cls,
        *,
        base_url: str | None = None,
        token: str | None = None,
        endpoint_key: str | None = None,
        endpoint_secret: str | None = None,
        **kwargs: Any,
    ) -> NasNotifyClient:
        """Create client from NAS_NOTIFY_URL / NAS_NOTIFY_TOKEN / NAS_NOTIFY_ENDPOINT_KEY / NAS_NOTIFY_ENDPOINT_SECRET."""
        resolved_url = base_url or os.environ.get("NAS_NOTIFY_URL", "")
        resolved_token = token if token is not None else os.environ.get("NAS_NOTIFY_TOKEN")
        resolved_ep = endpoint_key if endpoint_key is not None else os.environ.get("NAS_NOTIFY_ENDPOINT_KEY")
        resolved_secret = endpoint_secret if endpoint_secret is not None else os.environ.get("NAS_NOTIFY_ENDPOINT_SECRET")
        if not resolved_url:
            raise ValueError("Missing NAS_NOTIFY_URL environment variable or base_url argument")
        return cls(
            resolved_url,
            token=resolved_token,
            endpoint_key=resolved_ep,
            endpoint_secret=resolved_secret,
            **kwargs,
        )

    def _merge_tags(self, tags: list[str] | None) -> list[str]:
        merged = list(self.default_tags)
        for t in tags or []:
            t_clean = str(t).strip()
            if t_clean and t_clean not in merged:
                merged.append(t_clean)
        return merged

    def _request_json(
        self,
        url: str,
        payload_bytes: bytes,
        headers: dict[str, str],
        *,
        fail_silently: bool | None = None,
    ) -> PushResponse:
        silent = self.fail_silently if fail_silently is None else fail_silently
        attempts = self.max_retries + 1
        last_error: str = "unknown error"
        last_status: int | None = None
        last_body: str | None = None

        for attempt in range(1, attempts + 1):
            req = urllib.request.Request(url, data=payload_bytes, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    status_code = resp.getcode()
                    raw_text = resp.read().decode("utf-8", errors="replace")
                    parsed: dict[str, Any] = {}
                    if raw_text:
                        try:
                            data = json.loads(raw_text)
                            if isinstance(data, dict):
                                parsed = data
                        except json.JSONDecodeError:
                            parsed = {"text": raw_text}
                    return PushResponse(
                        ok=200 <= status_code < 300,
                        status_code=status_code,
                        message_id=parsed.get("message_id"),
                        status=parsed.get("status"),
                        matched_targets=int(parsed.get("matched_targets") or 0),
                        raw=parsed,
                    )
            except urllib.error.HTTPError as exc:
                last_status = exc.code
                try:
                    last_body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    last_body = str(exc)
                last_error = f"HTTP {exc.code}: {last_body}"
                retryable = exc.code == 429 or exc.code >= 500
                if not retryable or attempt >= attempts:
                    break
            except Exception as exc:
                last_error = f"Network error: {exc}"
                if attempt >= attempts:
                    break

            delay = self.retry_backoff * (2 ** (attempt - 1))
            if delay > 0:
                time.sleep(delay)

        if silent:
            return PushResponse(
                ok=False,
                status_code=last_status,
                error=last_error,
                raw={"body": last_body} if last_body else {},
            )
        raise NasNotifyError(last_error, status_code=last_status, response_body=last_body)

    def send(
        self,
        content: str,
        *,
        title: str = "",
        level: NotifyLevel | None = None,
        format: MessageFormat = "markdown",
        tags: list[str] | None = None,
        url: str | None = None,
        image_url: str | None = None,
        channel_ids: list[int] | None = None,
        extra: dict[str, Any] | None = None,
        sync: bool = False,
        fail_silently: bool | None = None,
    ) -> PushResponse:
        """Send a notification via `/api/v1/push` (or fallback to `/hook/{endpoint_key}` if only endpoint_key is set)."""
        if not self.token and self.endpoint_key:
            return self.send_webhook(
                {
                    "title": title,
                    "content": content,
                    "level": level or self.default_level,
                    "format": format,
                    "tags": self._merge_tags(tags),
                    "url": url or "",
                    "image_url": image_url or "",
                    **(extra or {}),
                },
                sync=sync,
                fail_silently=fail_silently,
            )

        if not self.token:
            err = "Either `token` or `endpoint_key` must be configured"
            if self.fail_silently if fail_silently is None else fail_silently:
                return PushResponse(ok=False, error=err)
            raise NasNotifyError(err)

        body: dict[str, Any] = {
            "title": title,
            "content": content,
            "level": level or self.default_level,
            "format": format,
            "tags": self._merge_tags(tags),
            "url": url,
            "image_url": image_url,
            "channel_ids": channel_ids,
            "extra": extra or {},
        }
        target_url = f"{self.base_url}/api/v1/push"
        if sync:
            target_url += "?sync=true"

        payload_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"nas-notify-python-sdk/{__version__}",
        }
        return self._request_json(target_url, payload_bytes, headers, fail_silently=fail_silently)

    def send_webhook(
        self,
        payload: dict[str, Any],
        *,
        endpoint_key: str | None = None,
        secret: str | None = None,
        auth_type: WebhookAuthType | None = None,
        sync: bool = False,
        fail_silently: bool | None = None,
    ) -> PushResponse:
        """Send an arbitrary JSON payload to `/hook/{endpoint_key}` with optional HMAC-SHA256 / token auth."""
        ep_key = (endpoint_key or self.endpoint_key or "").strip()
        if not ep_key:
            err = "endpoint_key is required for send_webhook()"
            if self.fail_silently if fail_silently is None else fail_silently:
                return PushResponse(ok=False, error=err)
            raise NasNotifyError(err)

        eff_secret = secret if secret is not None else self.endpoint_secret
        eff_auth = auth_type or (self.endpoint_auth_type if eff_secret else "none")

        query_params: dict[str, str] = {}
        if sync:
            query_params["sync"] = "true"
        if eff_secret and eff_auth == "token_query":
            query_params["token"] = eff_secret

        target_url = f"{self.base_url}/hook/{urllib.parse.quote(ep_key, safe='')}"
        if query_params:
            target_url += "?" + urllib.parse.urlencode(query_params)

        payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"nas-notify-python-sdk/{__version__}",
        }
        if eff_secret:
            if eff_auth == "hmac_sha256":
                sig = hmac.new(eff_secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
                headers["X-Signature-256"] = f"sha256={sig}"
            elif eff_auth == "token_header":
                headers["X-Webhook-Token"] = eff_secret

        return self._request_json(target_url, payload_bytes, headers, fail_silently=fail_silently)

    # Level shortcut methods
    def debug(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return self.send(content, title=title, level="debug", **kwargs)

    def info(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return self.send(content, title=title, level="info", **kwargs)

    def warning(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return self.send(content, title=title, level="warning", **kwargs)

    def error(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return self.send(content, title=title, level="error", **kwargs)

    def critical(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return self.send(content, title=title, level="critical", **kwargs)

    def notify_on_error(
        self,
        *,
        title: str | None = None,
        level: NotifyLevel = "error",
        tags: list[str] | None = None,
        reraise: bool = True,
    ) -> Callable[[F], F]:
        """Decorator that catches unhandled exceptions, sends a traceback alert, and optionally re-raises."""

        def decorator(func: F) -> F:
            alert_title = title or f"函数异常: {func.__name__}"

            if inspect.iscoroutinefunction(func):

                @functools.wraps(func)
                async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                    try:
                        return await func(*args, **kwargs)
                    except Exception as exc:
                        tb = traceback.format_exc()[-2000:]
                        await asyncio.to_thread(
                            self.send,
                            f"**异常类型**: `{type(exc).__name__}`\n**信息**: {exc}\n\n```python\n{tb}\n```",
                            title=alert_title,
                            level=level,
                            tags=tags,
                            fail_silently=True,
                        )
                        if reraise:
                            raise
                        return None

                return async_wrapper  # type: ignore[return-value]

            @functools.wraps(func)
            def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    tb = traceback.format_exc()[-2000:]
                    self.send(
                        f"**异常类型**: `{type(exc).__name__}`\n**信息**: {exc}\n\n```python\n{tb}\n```",
                        title=alert_title,
                        level=level,
                        tags=tags,
                        fail_silently=True,
                    )
                    if reraise:
                        raise
                    return None

            return sync_wrapper  # type: ignore[return-value]

        return decorator

    @contextlib.contextmanager
    def watch_task(
        self,
        task_name: str,
        *,
        notify_on_success: bool = False,
        level_on_error: NotifyLevel = "error",
        tags: list[str] | None = None,
        reraise: bool = True,
    ) -> Iterator[None]:
        """Context manager to monitor a task/cron job: alerts on failure, optionally reports completion time."""
        start = time.monotonic()
        try:
            yield
        except Exception as exc:
            elapsed = time.monotonic() - start
            tb = traceback.format_exc()[-2000:]
            self.send(
                f"任务 **{task_name}** 执行失败（耗时 {elapsed:.2f}s）\n"
                f"**异常**: `{type(exc).__name__}: {exc}`\n\n```python\n{tb}\n```",
                title=f"任务失败: {task_name}",
                level=level_on_error,
                tags=tags,
                fail_silently=True,
            )
            if reraise:
                raise
        else:
            if notify_on_success:
                elapsed = time.monotonic() - start
                self.send(
                    f"任务 **{task_name}** 已成功完成，总耗时 `{elapsed:.2f}s`。",
                    title=f"任务完成: {task_name}",
                    level="info",
                    tags=tags,
                    fail_silently=True,
                )


class AsyncNasNotifyClient:
    """Async zero-dependency client for nas-notify (wraps stdlib HTTP via asyncio.to_thread)."""

    def __init__(self, base_url: str, **kwargs: Any) -> None:
        self._sync = NasNotifyClient(base_url, **kwargs)

    @classmethod
    def from_env(cls, **kwargs: Any) -> AsyncNasNotifyClient:
        sync_client = NasNotifyClient.from_env(**kwargs)
        inst = cls.__new__(cls)
        inst._sync = sync_client
        return inst

    async def send(self, content: str, **kwargs: Any) -> PushResponse:
        return await asyncio.to_thread(self._sync.send, content, **kwargs)

    async def send_webhook(self, payload: dict[str, Any], **kwargs: Any) -> PushResponse:
        return await asyncio.to_thread(self._sync.send_webhook, payload, **kwargs)

    async def debug(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return await self.send(content, title=title, level="debug", **kwargs)

    async def info(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return await self.send(content, title=title, level="info", **kwargs)

    async def warning(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return await self.send(content, title=title, level="warning", **kwargs)

    async def error(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return await self.send(content, title=title, level="error", **kwargs)

    async def critical(self, content: str, *, title: str = "", **kwargs: Any) -> PushResponse:
        return await self.send(content, title=title, level="critical", **kwargs)

    @contextlib.asynccontextmanager
    async def watch_task(
        self,
        task_name: str,
        *,
        notify_on_success: bool = False,
        level_on_error: NotifyLevel = "error",
        tags: list[str] | None = None,
        reraise: bool = True,
    ) -> AsyncIterator[None]:
        start = time.monotonic()
        try:
            yield
        except Exception as exc:
            elapsed = time.monotonic() - start
            tb = traceback.format_exc()[-2000:]
            await self.send(
                f"任务 **{task_name}** 执行失败（耗时 {elapsed:.2f}s）\n"
                f"**异常**: `{type(exc).__name__}: {exc}`\n\n```python\n{tb}\n```",
                title=f"任务失败: {task_name}",
                level=level_on_error,
                tags=tags,
                fail_silently=True,
            )
            if reraise:
                raise
        else:
            if notify_on_success:
                elapsed = time.monotonic() - start
                await self.send(
                    f"任务 **{task_name}** 已成功完成，总耗时 `{elapsed:.2f}s`。",
                    title=f"任务完成: {task_name}",
                    level="info",
                    tags=tags,
                    fail_silently=True,
                )


class NasNotifyLogHandler(logging.Handler):
    """Standard Python logging.Handler that forwards log records to nas-notify safely."""

    _LEVEL_MAP: dict[int, NotifyLevel] = {
        logging.DEBUG: "debug",
        logging.INFO: "info",
        logging.WARNING: "warning",
        logging.ERROR: "error",
        logging.CRITICAL: "critical",
    }

    def __init__(
        self,
        client: NasNotifyClient,
        *,
        level: int = logging.ERROR,
        title_prefix: str = "[日志告警]",
        tags: list[str] | None = None,
    ) -> None:
        super().__init__(level=level)
        self.client = client
        self.title_prefix = title_prefix
        self.tags = list(tags or ["logging"])
        self._local = threading.local()

    def _map_level(self, levelno: int) -> NotifyLevel:
        if levelno >= logging.CRITICAL:
            return "critical"
        if levelno >= logging.ERROR:
            return "error"
        if levelno >= logging.WARNING:
            return "warning"
        if levelno >= logging.INFO:
            return "info"
        return "debug"

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(self._local, "in_emit", False):
            return
        self._local.in_emit = True
        try:
            msg = self.format(record)
            title = f"{self.title_prefix} {record.name} ({record.levelname})"
            self.client.send(
                msg,
                title=title,
                level=self._map_level(record.levelno),
                tags=self.tags,
                fail_silently=True,
            )
        except Exception:
            pass
        finally:
            self._local.in_emit = False

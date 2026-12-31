from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SDK_DIR = Path(__file__).resolve().parent.parent
if str(SDK_DIR) not in sys.path:
    sys.path.insert(0, str(SDK_DIR))

from nas_notify_sdk import (  # noqa: E402
    AsyncNasNotifyClient,
    NasNotifyClient,
    NasNotifyError,
    NasNotifyLogHandler,
)


class _MockServer:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.responses: list[tuple[int, dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length)
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "raw_body": raw_body,
                        "json": json.loads(raw_body.decode("utf-8")) if raw_body else {},
                    }
                )
                status_code, resp_body = outer.responses.pop(0) if outer.responses else (202, {"message_id": 1, "status": "accepted", "matched_targets": 1})
                encoded = json.dumps(resp_body).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def mock_server():
    srv = _MockServer()
    yield srv
    srv.close()


def test_send_retry_and_fail_silently(mock_server: _MockServer):
    # First attempt 500 -> retries -> second attempt 200
    mock_server.responses = [
        (500, {"detail": "temp failure"}),
        (200, {"message_id": 42, "status": "success", "matched_targets": 2}),
    ]
    client = NasNotifyClient(
        mock_server.url,
        token="nn_test_token",
        max_retries=2,
        retry_backoff=0.0,
        default_tags=["app"],
    )
    res = client.warning("磁盘空间不足", title="NAS 告警", tags=["disk"], sync=True)
    assert res.ok is True
    assert res.message_id == 42
    assert res.status == "success"
    assert len(mock_server.requests) == 2
    last_req = mock_server.requests[-1]
    assert last_req["path"] == "/api/v1/push?sync=true"
    assert last_req["headers"]["authorization"] == "Bearer nn_test_token"
    assert last_req["json"]["level"] == "warning"
    assert last_req["json"]["tags"] == ["app", "disk"]

    # 401 does NOT retry and raises when fail_silently=False
    mock_server.requests.clear()
    mock_server.responses = [(401, {"detail": "bad token"})]
    with pytest.raises(NasNotifyError) as exc_info:
        client.info("should fail")
    assert exc_info.value.status_code == 401
    assert len(mock_server.requests) == 1

    # fail_silently=True swallows error and returns PushResponse(ok=False) after retries exhaust
    mock_server.responses = [(503, {"detail": "down"})] * 3
    silent_res = client.info("silent fail", fail_silently=True)
    assert silent_res.ok is False
    assert silent_res.status_code == 503


def test_webhook_hmac_signing_and_from_env(mock_server: _MockServer, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NAS_NOTIFY_URL", mock_server.url)
    monkeypatch.setenv("NAS_NOTIFY_ENDPOINT_KEY", "ep_key_abc")
    monkeypatch.setenv("NAS_NOTIFY_ENDPOINT_SECRET", "my_hmac_secret")
    monkeypatch.delenv("NAS_NOTIFY_TOKEN", raising=False)

    client = NasNotifyClient.from_env(retry_backoff=0.0)
    res = client.send("快照完成", title="ZFS")
    assert res.ok is True
    req = mock_server.requests[0]
    assert req["path"] == "/hook/ep_key_abc"
    expected_sig = "sha256=" + hmac.new(b"my_hmac_secret", req["raw_body"], hashlib.sha256).hexdigest()
    assert req["headers"]["x-signature-256"] == expected_sig


def test_logging_handler_decorator_and_watch_task(mock_server: _MockServer):
    client = NasNotifyClient(mock_server.url, token="nn_tok", retry_backoff=0.0)

    # 1. Logging handler
    logger = logging.getLogger("test.nas_notify.sdk")
    logger.setLevel(logging.INFO)
    handler = NasNotifyLogHandler(client, level=logging.ERROR, tags=["backend"])
    logger.addHandler(handler)
    try:
        logger.info("ignored info")
        logger.error("database connection lost")
    finally:
        logger.removeHandler(handler)

    assert len(mock_server.requests) == 1
    assert mock_server.requests[0]["json"]["level"] == "error"
    assert "database connection lost" in mock_server.requests[0]["json"]["content"]

    # 2. Decorator on error
    @client.notify_on_error(title="作业异常", reraise=False)
    def broken_job():
        raise RuntimeError("boom")

    broken_job()
    assert len(mock_server.requests) == 2
    assert mock_server.requests[1]["json"]["title"] == "作业异常"
    assert "RuntimeError" in mock_server.requests[1]["json"]["content"]

    # 3. Context manager watch_task (success + failure)
    with client.watch_task("每日同步", notify_on_success=True):
        pass
    assert len(mock_server.requests) == 3
    assert "每日同步" in mock_server.requests[2]["json"]["title"]


@pytest.mark.asyncio
async def test_async_client_and_watch_task(mock_server: _MockServer):
    client = AsyncNasNotifyClient(mock_server.url, token="nn_async", retry_backoff=0.0)
    res = await client.error("异步异常", title="Async Test")
    assert res.ok is True
    assert mock_server.requests[0]["json"]["level"] == "error"

    with pytest.raises(ValueError):
        async with client.watch_task("异步任务"):
            raise ValueError("async boom")
    assert len(mock_server.requests) == 2
    assert "ValueError" in mock_server.requests[1]["json"]["content"]

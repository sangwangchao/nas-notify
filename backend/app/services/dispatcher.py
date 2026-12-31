from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels import NormalizedMessage, SendResult, get_channel_provider
from app.core.database import get_session_factory
from app.core.http_client import create_http_client, resolve_proxy_url
from app.core.security import decrypt_json, decrypt_str
from app.models.channel import Channel
from app.models.message import DeliveryLog, Message
from app.models.setting import SystemSetting
from app.services.router import TargetGroup

logger = logging.getLogger(__name__)

# Exponential backoff delays (seconds) between retries; overridable in tests
RETRY_BACKOFF_SECONDS: list[float] = [1.0, 2.0, 4.0]


async def get_global_proxy_url(db: AsyncSession) -> str | None:
    res = await db.execute(select(SystemSetting).where(SystemSetting.key == "global_proxy_url"))
    setting = res.scalar_one_or_none()
    if not setting or not setting.value_text:
        return None
    if setting.is_secret:
        return decrypt_str(setting.value_text)
    return setting.value_text


async def send_with_provider_once(
    *,
    channel_type: str,
    config: dict[str, Any],
    proxy_mode: str,
    channel_proxy_url: str | None,
    custom_base_url: str | None,
    message: NormalizedMessage,
    global_proxy_url: str | None,
) -> tuple[SendResult, int]:
    """Execute one delivery attempt using explicit channel parameters. Returns (SendResult, duration_ms)."""
    start = time.monotonic()
    provider = get_channel_provider(channel_type)
    if not provider:
        return (
            SendResult(
                success=False,
                error_message=f"未知的渠道类型: {channel_type}",
                retryable=False,
            ),
            0,
        )

    proxy_url = resolve_proxy_url(proxy_mode, channel_proxy_url, global_proxy_url)

    try:
        async with create_http_client(proxy_url=proxy_url) as client:
            result = await provider.send(
                message=message,
                config=config,
                http_client=client,
                base_url=custom_base_url or None,
            )
    except Exception as exc:
        result = SendResult(
            success=False,
            error_message=f"网络或执行异常: {exc}",
            retryable=True,
        )

    duration_ms = int((time.monotonic() - start) * 1000)
    return result, duration_ms


async def send_via_channel_once(
    channel: Channel,
    message: NormalizedMessage,
    global_proxy_url: str | None,
) -> tuple[SendResult, int]:
    """Execute one delivery attempt to a persisted channel. Returns (SendResult, duration_ms)."""
    config = decrypt_json(channel.config_encrypted)
    channel_proxy = decrypt_str(channel.proxy_url_encrypted)
    return await send_with_provider_once(
        channel_type=channel.type,
        config=config,
        proxy_mode=channel.proxy_mode,
        channel_proxy_url=channel_proxy,
        custom_base_url=channel.custom_base_url,
        message=message,
        global_proxy_url=global_proxy_url,
    )


async def _deliver_with_retries(
    *,
    db: AsyncSession,
    message_id: int,
    owner_id: int,
    rule_id: int | None,
    channel: Channel,
    message: NormalizedMessage,
    global_proxy_url: str | None,
    max_retries: int,
    is_fallback: bool,
) -> DeliveryLog:
    total_duration = 0
    attempts = 0
    last_result = SendResult(success=False, error_message="未执行")

    for attempt in range(1, max(1, max_retries) + 1):
        attempts = attempt
        result, dur = await send_via_channel_once(channel, message, global_proxy_url)
        total_duration += dur
        last_result = result
        if result.success or not result.retryable:
            break
        if attempt < max_retries:
            backoff_idx = min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)
            delay = RETRY_BACKOFF_SECONDS[backoff_idx]
            if delay > 0:
                await asyncio.sleep(delay)

    log_entry = DeliveryLog(
        message_id=message_id,
        owner_id=owner_id,
        rule_id=rule_id,
        channel_id=channel.id,
        channel_name_snapshot=channel.name,
        channel_type=channel.type,
        is_fallback=is_fallback,
        attempt_count=attempts,
        status="success" if last_result.success else "failed",
        request_summary_json=json.dumps(last_result.request_summary, ensure_ascii=False),
        response_status=last_result.status_code,
        response_body=(last_result.response_body or "")[:4000] if last_result.response_body else None,
        error_message=last_result.error_message,
        duration_ms=total_duration,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(log_entry)
    await db.flush()
    return log_entry


async def dispatch_target_groups(
    *,
    message_id: int,
    owner_id: int,
    message: NormalizedMessage,
    target_groups: list[TargetGroup],
    db: AsyncSession | None = None,
) -> str:
    """
    Dispatch a message to all matched target groups concurrently.
    Within each target group, try primary channel (with retries), then failover sequentially to fallback channels.
    Returns final message status: success | partial | failed | no_route.
    """
    owns_session = db is None
    if owns_session:
        factory = get_session_factory()
        session = factory()
    else:
        session = db

    try:
        if not target_groups:
            msg_row = await session.get(Message, message_id)
            if msg_row:
                msg_row.status = "no_route"
                await session.commit()
            return "no_route"

        # Preload all referenced channels that this user can access (own or public)
        channel_ids: set[int] = set()
        for g in target_groups:
            channel_ids.add(g.primary_channel_id)
            channel_ids.update(g.fallback_channel_ids)

        ch_res = await session.execute(select(Channel).where(Channel.id.in_(channel_ids)))
        channels_map: dict[int, Channel] = {}
        for ch in ch_res.scalars().all():
            if ch.enabled and (ch.owner_id == owner_id or ch.is_public):
                channels_map[ch.id] = ch

        global_proxy_url = await get_global_proxy_url(session)

        async def _run_group(group: TargetGroup) -> bool:
            chain: list[tuple[int, bool]] = [(group.primary_channel_id, False)]
            for fid in group.fallback_channel_ids:
                chain.append((fid, True))

            for cid, is_fb in chain:
                ch = channels_map.get(cid)
                if not ch:
                    log_missing = DeliveryLog(
                        message_id=message_id,
                        owner_id=owner_id,
                        rule_id=group.rule_id if group.rule_id > 0 else None,
                        channel_id=None,
                        channel_name_snapshot=f"渠道 #{cid}",
                        channel_type="unknown",
                        is_fallback=is_fb,
                        attempt_count=0,
                        status="failed",
                        error_message="渠道不存在、已禁用或无权限使用",
                        duration_ms=0,
                        finished_at=datetime.now(timezone.utc),
                    )
                    session.add(log_missing)
                    await session.flush()
                    continue

                log_row = await _deliver_with_retries(
                    db=session,
                    message_id=message_id,
                    owner_id=owner_id,
                    rule_id=group.rule_id if group.rule_id > 0 else None,
                    channel=ch,
                    message=message,
                    global_proxy_url=global_proxy_url,
                    max_retries=group.max_retries,
                    is_fallback=is_fb,
                )
                if log_row.status == "success":
                    return True
            return False

        # SQLite session is not safe for concurrent writes on the same AsyncSession;
        # execute groups concurrently only if we isolate, or execute cleanly in sequence per session.
        # For NAS throughput, running group HTTP sends in parallel via gathered helpers then persisting
        # avoids SQLite session concurrency bugs while still delivering concurrently!
        group_outcomes = await _execute_groups_concurrently(
            target_groups=target_groups,
            channels_map=channels_map,
            message=message,
            global_proxy_url=global_proxy_url,
        )

        success_count = 0
        for group, logs_data, group_ok in group_outcomes:
            if group_ok:
                success_count += 1
            for item in logs_data:
                session.add(
                    DeliveryLog(
                        message_id=message_id,
                        owner_id=owner_id,
                        rule_id=group.rule_id if group.rule_id > 0 else None,
                        **item,
                    )
                )

        if success_count == len(target_groups):
            final_status = "success"
        elif success_count > 0:
            final_status = "partial"
        else:
            final_status = "failed"

        msg_row = await session.get(Message, message_id)
        if msg_row:
            msg_row.status = final_status

        await session.commit()
        return final_status
    except Exception:
        logger.exception("Failed dispatching message %s", message_id)
        await session.rollback()
        return "failed"
    finally:
        if owns_session:
            await session.close()


async def _execute_groups_concurrently(
    *,
    target_groups: list[TargetGroup],
    channels_map: dict[int, Channel],
    message: NormalizedMessage,
    global_proxy_url: str | None,
) -> list[tuple[TargetGroup, list[dict[str, Any]], bool]]:
    async def _run_one_group(group: TargetGroup) -> tuple[TargetGroup, list[dict[str, Any]], bool]:
        chain: list[tuple[int, bool]] = [(group.primary_channel_id, False)]
        for fid in group.fallback_channel_ids:
            chain.append((fid, True))

        collected_logs: list[dict[str, Any]] = []
        for cid, is_fb in chain:
            ch = channels_map.get(cid)
            if not ch:
                collected_logs.append(
                    {
                        "channel_id": None,
                        "channel_name_snapshot": f"渠道 #{cid}",
                        "channel_type": "unknown",
                        "is_fallback": is_fb,
                        "attempt_count": 0,
                        "status": "failed",
                        "request_summary_json": "{}",
                        "response_status": None,
                        "response_body": None,
                        "error_message": "渠道不存在、已禁用或无权限使用",
                        "duration_ms": 0,
                        "finished_at": datetime.now(timezone.utc),
                    }
                )
                continue

            total_duration = 0
            attempts = 0
            last_result = SendResult(success=False, error_message="未执行")
            for attempt in range(1, max(1, group.max_retries) + 1):
                attempts = attempt
                result, dur = await send_via_channel_once(ch, message, global_proxy_url)
                total_duration += dur
                last_result = result
                if result.success or not result.retryable:
                    break
                if attempt < group.max_retries:
                    backoff_idx = min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)
                    delay = RETRY_BACKOFF_SECONDS[backoff_idx]
                    if delay > 0:
                        await asyncio.sleep(delay)

            collected_logs.append(
                {
                    "channel_id": ch.id,
                    "channel_name_snapshot": ch.name,
                    "channel_type": ch.type,
                    "is_fallback": is_fb,
                    "attempt_count": attempts,
                    "status": "success" if last_result.success else "failed",
                    "request_summary_json": json.dumps(last_result.request_summary, ensure_ascii=False),
                    "response_status": last_result.status_code,
                    "response_body": (last_result.response_body or "")[:4000] if last_result.response_body else None,
                    "error_message": last_result.error_message,
                    "duration_ms": total_duration,
                    "finished_at": datetime.now(timezone.utc),
                }
            )
            if last_result.success:
                return group, collected_logs, True

        return group, collected_logs, False

    return list(await asyncio.gather(*(_run_one_group(g) for g in target_groups)))

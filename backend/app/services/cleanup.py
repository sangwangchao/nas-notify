from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session_factory
from app.models.message import Message
from app.models.setting import SystemSetting

logger = logging.getLogger(__name__)


async def get_retention_settings(db: AsyncSession) -> tuple[int, int]:
    res = await db.execute(
        select(SystemSetting).where(
            SystemSetting.key.in_(["log_retention_days", "log_retention_max_count"])
        )
    )
    kv = {s.key: s.value_text for s in res.scalars().all()}
    try:
        days = max(1, int(kv.get("log_retention_days", "30")))
    except ValueError:
        days = 30
    try:
        max_count = max(100, int(kv.get("log_retention_max_count", "10000")))
    except ValueError:
        max_count = 10000
    return days, max_count


async def cleanup_expired_logs(db: AsyncSession) -> dict[str, int]:
    days, max_count = await get_retention_settings(db)
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    res_age = await db.execute(delete(Message).where(Message.created_at < cutoff))
    deleted_by_age = res_age.rowcount or 0

    total_res = await db.execute(select(func.count()).select_from(Message))
    total = total_res.scalar_one() or 0
    deleted_by_count = 0
    if total > max_count:
        overflow = total - max_count
        old_ids_res = await db.execute(
            select(Message.id).order_by(Message.created_at.asc(), Message.id.asc()).limit(overflow)
        )
        old_ids = list(old_ids_res.scalars().all())
        if old_ids:
            res_cnt = await db.execute(delete(Message).where(Message.id.in_(old_ids)))
            deleted_by_count = res_cnt.rowcount or 0

    await db.commit()
    return {
        "deleted_by_age": deleted_by_age,
        "deleted_by_count": deleted_by_count,
        "total_deleted": deleted_by_age + deleted_by_count,
    }


async def run_cleanup_loop(stop_event: asyncio.Event) -> None:
    """Background loop running log retention cleanup every 12 hours."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=12 * 3600)
            break
        except asyncio.TimeoutError:
            pass
        try:
            factory = get_session_factory()
            async with factory() as db:
                result = await cleanup_expired_logs(db)
                if result["total_deleted"] > 0:
                    logger.info("Log retention cleanup removed %s messages", result["total_deleted"])
        except Exception:
            logger.exception("Scheduled log cleanup failed")

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.channels import NormalizedMessage
from app.core.database import get_db
from app.models.channel import Channel
from app.models.endpoint import InboundEndpoint
from app.models.message import DeliveryLog, Message
from app.models.rule import RoutingRule
from app.models.user import User
from app.services.dispatcher import dispatch_target_groups
from app.services.router import TargetGroup, evaluate_routing_rules

router = APIRouter(prefix="/api/v1", tags=["logs-and-dashboard"])


def _serialize_delivery(d: DeliveryLog) -> dict:
    try:
        req_summary = json.loads(d.request_summary_json or "{}")
    except json.JSONDecodeError:
        req_summary = {}
    return {
        "id": d.id,
        "message_id": d.message_id,
        "rule_id": d.rule_id,
        "channel_id": d.channel_id,
        "channel_name": d.channel_name_snapshot,
        "channel_type": d.channel_type,
        "is_fallback": d.is_fallback,
        "attempt_count": d.attempt_count,
        "status": d.status,
        "request_summary": req_summary,
        "response_status": d.response_status,
        "response_body": d.response_body,
        "error_message": d.error_message,
        "duration_ms": d.duration_ms,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "finished_at": d.finished_at.isoformat() if d.finished_at else None,
    }


def _serialize_message(m: Message, deliveries: list[DeliveryLog] | None = None) -> dict:
    try:
        tags = json.loads(m.tags_json or "[]")
    except json.JSONDecodeError:
        tags = []
    out = {
        "id": m.id,
        "owner_id": m.owner_id,
        "source_type": m.source_type,
        "endpoint_id": m.endpoint_id,
        "title": m.title,
        "content": m.content,
        "level": m.level,
        "format": m.format,
        "tags": tags,
        "url": m.url,
        "image_url": m.image_url,
        "status": m.status,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
    if deliveries is not None:
        out["raw_payload"] = m.raw_payload_json
        out["deliveries"] = [_serialize_delivery(d) for d in deliveries]
    return out


@router.get("/dashboard/stats")
async def dashboard_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    seven_days_ago = now - timedelta(days=7)

    total_messages = (
        await db.execute(select(func.count()).select_from(Message).where(Message.owner_id == user.id))
    ).scalar_one() or 0

    today_messages = (
        await db.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.owner_id == user.id, Message.created_at >= today_start)
        )
    ).scalar_one() or 0

    total_deliveries_7d = (
        await db.execute(
            select(func.count())
            .select_from(DeliveryLog)
            .where(DeliveryLog.owner_id == user.id, DeliveryLog.created_at >= seven_days_ago)
        )
    ).scalar_one() or 0

    success_deliveries_7d = (
        await db.execute(
            select(func.count())
            .select_from(DeliveryLog)
            .where(
                DeliveryLog.owner_id == user.id,
                DeliveryLog.created_at >= seven_days_ago,
                DeliveryLog.status == "success",
            )
        )
    ).scalar_one() or 0

    active_channels = (
        await db.execute(
            select(func.count())
            .select_from(Channel)
            .where(Channel.enabled.is_(True), or_(Channel.owner_id == user.id, Channel.is_public.is_(True)))
        )
    ).scalar_one() or 0

    active_endpoints = (
        await db.execute(
            select(func.count())
            .select_from(InboundEndpoint)
            .where(InboundEndpoint.owner_id == user.id, InboundEndpoint.enabled.is_(True))
        )
    ).scalar_one() or 0

    active_rules = (
        await db.execute(
            select(func.count())
            .select_from(RoutingRule)
            .where(RoutingRule.owner_id == user.id, RoutingRule.enabled.is_(True))
        )
    ).scalar_one() or 0

    # Daily trend for last 7 days
    recent_msgs_res = await db.execute(
        select(Message.created_at, Message.status)
        .where(Message.owner_id == user.id, Message.created_at >= seven_days_ago)
    )
    buckets: dict[str, dict[str, int]] = {}
    for offset in range(6, -1, -1):
        day_str = (now - timedelta(days=offset)).strftime("%m-%d")
        buckets[day_str] = {"date": day_str, "success": 0, "failed": 0, "total": 0}
    for created_at, st in recent_msgs_res.all():
        if created_at:
            dkey = created_at.strftime("%m-%d")
            if dkey in buckets:
                buckets[dkey]["total"] += 1
                if st == "success":
                    buckets[dkey]["success"] += 1
                elif st in ("failed", "partial"):
                    buckets[dkey]["failed"] += 1

    # Recent failed messages
    failed_res = await db.execute(
        select(Message)
        .where(Message.owner_id == user.id, Message.status.in_(["failed", "partial"]))
        .order_by(desc(Message.id))
        .limit(5)
    )
    recent_failures = [_serialize_message(m) for m in failed_res.scalars().all()]

    success_rate = round((success_deliveries_7d / total_deliveries_7d) * 100, 1) if total_deliveries_7d > 0 else 100.0

    return {
        "total_messages": total_messages,
        "today_messages": today_messages,
        "deliveries_7d": total_deliveries_7d,
        "success_rate_7d": success_rate,
        "active_channels": active_channels,
        "active_endpoints": active_endpoints,
        "active_rules": active_rules,
        "daily_trend": list(buckets.values()),
        "recent_failures": recent_failures,
    }


@router.get("/messages")
async def list_messages(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
    level: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Message).where(Message.owner_id == user.id)
    count_stmt = select(func.count()).select_from(Message).where(Message.owner_id == user.id)

    if status_filter:
        stmt = stmt.where(Message.status == status_filter)
        count_stmt = count_stmt.where(Message.status == status_filter)
    if level:
        stmt = stmt.where(Message.level == level)
        count_stmt = count_stmt.where(Message.level == level)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        cond = or_(Message.title.ilike(pattern), Message.content.ilike(pattern))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await db.execute(count_stmt)).scalar_one() or 0
    rows = (
        await db.execute(
            stmt.order_by(desc(Message.id)).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()

    msg_ids = [r.id for r in rows]
    delivery_counts: dict[int, int] = {}
    if msg_ids:
        cnt_res = await db.execute(
            select(DeliveryLog.message_id, func.count())
            .where(DeliveryLog.message_id.in_(msg_ids))
            .group_by(DeliveryLog.message_id)
        )
        delivery_counts = {mid: cnt for mid, cnt in cnt_res.all()}

    items = []
    for r in rows:
        item = _serialize_message(r)
        item["delivery_count"] = delivery_counts.get(r.id, 0)
        items.append(item)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/messages/{message_id}")
async def get_message_detail(
    message_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg = await db.get(Message, message_id)
    if not msg or msg.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="消息记录不存在")

    logs_res = await db.execute(
        select(DeliveryLog).where(DeliveryLog.message_id == msg.id).order_by(DeliveryLog.id.asc())
    )
    return _serialize_message(msg, list(logs_res.scalars().all()))


@router.post("/messages/{message_id}/resend")
async def resend_message(
    message_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_row = await db.get(Message, message_id)
    if not msg_row or msg_row.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="消息记录不存在")

    try:
        tags = json.loads(msg_row.tags_json or "[]")
    except json.JSONDecodeError:
        tags = []

    msg = NormalizedMessage(
        title=msg_row.title,
        content=msg_row.content,
        level=msg_row.level,  # type: ignore[arg-type]
        format=msg_row.format,  # type: ignore[arg-type]
        tags=tags,
        url=msg_row.url,
        image_url=msg_row.image_url,
    )

    rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == user.id))
    matched = evaluate_routing_rules(
        list(rules_res.scalars().all()),
        message=msg,
        source_type=msg_row.source_type,
        endpoint_id=msg_row.endpoint_id,
    )
    target_groups: list[TargetGroup] = []
    for m in matched:
        target_groups.extend(m.target_groups)

    final_status = await dispatch_target_groups(
        message_id=msg_row.id,
        owner_id=user.id,
        message=msg,
        target_groups=target_groups,
        db=db,
    )
    return {"message_id": msg_row.id, "status": final_status, "matched_targets": len(target_groups)}


@router.post("/logs/{log_id}/resend")
async def resend_delivery_log(
    log_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log_row = await db.get(DeliveryLog, log_id)
    if not log_row or log_row.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="投递日志不存在")
    if not log_row.channel_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原渠道已被删除，无法补发")

    msg_row = await db.get(Message, log_row.message_id)
    if not msg_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联消息不存在")

    try:
        tags = json.loads(msg_row.tags_json or "[]")
    except json.JSONDecodeError:
        tags = []

    msg = NormalizedMessage(
        title=msg_row.title,
        content=msg_row.content,
        level=msg_row.level,  # type: ignore[arg-type]
        format=msg_row.format,  # type: ignore[arg-type]
        tags=tags,
        url=msg_row.url,
        image_url=msg_row.image_url,
    )

    final_status = await dispatch_target_groups(
        message_id=msg_row.id,
        owner_id=user.id,
        message=msg,
        target_groups=[
            TargetGroup(
                rule_id=log_row.rule_id or 0,
                rule_name="manual_resend",
                primary_channel_id=log_row.channel_id,
                fallback_channel_ids=[],
                max_retries=1,
            )
        ],
        db=db,
    )
    return {"message_id": msg_row.id, "status": final_status}

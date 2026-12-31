from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_user_by_api_token
from app.channels import NormalizedMessage
from app.core.database import get_db
from app.models.message import Message
from app.models.rule import RoutingRule
from app.models.user import User
from app.schemas import PushRequest
from app.services.dispatcher import dispatch_target_groups
from app.services.router import TargetGroup, evaluate_routing_rules

router = APIRouter(prefix="/api/v1", tags=["push"])


async def _handle_push(
    *,
    body: PushRequest,
    user: User,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
    sync: bool,
):
    msg = NormalizedMessage(
        title=body.title,
        content=body.content,
        level=body.level,
        format=body.format,
        tags=body.tags,
        url=body.url,
        image_url=body.image_url,
        source_name="api",
        extra=body.extra,
    )

    msg_row = Message(
        owner_id=user.id,
        source_type="api",
        endpoint_id=None,
        raw_payload_json=json.dumps(body.model_dump(), ensure_ascii=False),
        title=msg.title,
        content=msg.content,
        level=msg.level,
        format=msg.format,
        tags_json=json.dumps(msg.tags, ensure_ascii=False),
        url=msg.url,
        image_url=msg.image_url,
        extra_json=json.dumps(msg.extra, ensure_ascii=False),
        status="pending",
    )
    db.add(msg_row)
    await db.commit()
    await db.refresh(msg_row)

    target_groups: list[TargetGroup] = []
    if body.channel_ids:
        for cid in body.channel_ids:
            target_groups.append(
                TargetGroup(
                    rule_id=0,
                    rule_name="direct",
                    primary_channel_id=cid,
                    fallback_channel_ids=[],
                    max_retries=3,
                )
            )
    else:
        rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == user.id))
        matched = evaluate_routing_rules(
            list(rules_res.scalars().all()),
            message=msg,
            source_type="api",
            endpoint_id=None,
        )
        for m in matched:
            target_groups.extend(m.target_groups)

    if sync:
        final_status = await dispatch_target_groups(
            message_id=msg_row.id,
            owner_id=user.id,
            message=msg,
            target_groups=target_groups,
            db=db,
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "message_id": msg_row.id,
                "status": final_status,
                "matched_targets": len(target_groups),
            },
        )

    background_tasks.add_task(
        dispatch_target_groups,
        message_id=msg_row.id,
        owner_id=user.id,
        message=msg,
        target_groups=target_groups,
        db=None,
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "message_id": msg_row.id,
            "status": "accepted" if target_groups else "no_route",
            "matched_targets": len(target_groups),
        },
    )


@router.post("/push")
async def push_post(
    body: PushRequest,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    user: User = Depends(get_user_by_api_token),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_push(body=body, user=user, db=db, background_tasks=background_tasks, sync=sync)


@router.get("/push")
async def push_get(
    background_tasks: BackgroundTasks,
    content: str = Query(..., min_length=1),
    title: str = Query(default=""),
    level: str = Query(default="info"),
    tags: str = Query(default=""),
    url: str | None = Query(default=None),
    channel_ids: str = Query(default=""),
    sync: bool = Query(default=False),
    user: User = Depends(get_user_by_api_token),
    db: AsyncSession = Depends(get_db),
):
    valid_level = level.lower() if level.lower() in {"debug", "info", "warning", "error", "critical"} else "info"
    parsed_tags = [t.strip() for t in tags.split(",") if t.strip()]
    parsed_cids = [int(c.strip()) for c in channel_ids.split(",") if c.strip().isdigit()] or None

    body = PushRequest(
        title=title,
        content=content,
        level=valid_level,  # type: ignore[arg-type]
        tags=parsed_tags,
        url=url,
        channel_ids=parsed_cids,
    )
    return await _handle_push(body=body, user=user, db=db, background_tasks=background_tasks, sync=sync)

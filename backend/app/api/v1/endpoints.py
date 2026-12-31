from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import (
    decrypt_str,
    encrypt_str,
    generate_endpoint_key,
    is_masked_placeholder,
    mask_secret_value,
)
from app.models.channel import Channel
from app.models.endpoint import InboundEndpoint
from app.models.message import DeliveryLog, Message
from app.models.rule import RoutingRule
from app.models.user import User
from app.presets import WEBHOOK_PRESETS, get_preset_by_type
from app.schemas import (
    DebugTemplateRequest,
    EndpointCreate,
    EndpointOut,
    EndpointTestSendRequest,
    EndpointUpdate,
)
from app.services.dispatcher import dispatch_target_groups
from app.services.parser import parse_webhook_payload
from app.services.router import TargetGroup, evaluate_routing_rules

router = APIRouter(prefix="/api/v1/endpoints", tags=["endpoints"])


def _serialize_endpoint(ep: InboundEndpoint) -> EndpointOut:
    raw_secret = decrypt_str(ep.auth_secret_encrypted)
    try:
        tpl = json.loads(ep.parse_template_json or "{}")
    except json.JSONDecodeError:
        tpl = {}
    try:
        tags = json.loads(ep.default_tags_json or "[]")
    except json.JSONDecodeError:
        tags = []

    return EndpointOut(
        id=ep.id,
        owner_id=ep.owner_id,
        name=ep.name,
        endpoint_key=ep.endpoint_key,
        auth_type=ep.auth_type,
        auth_secret=mask_secret_value(raw_secret) if raw_secret else None,
        preset_type=ep.preset_type,
        parse_template=tpl if isinstance(tpl, dict) else {},
        default_level=ep.default_level,
        default_tags=tags if isinstance(tags, list) else [],
        enabled=ep.enabled,
        description=ep.description,
        created_at=ep.created_at,
        updated_at=ep.updated_at,
    )


@router.get("/presets")
async def list_webhook_presets(_user: User = Depends(get_current_user)):
    return WEBHOOK_PRESETS


@router.get("", response_model=list[EndpointOut])
async def list_endpoints(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(InboundEndpoint)
        .where(InboundEndpoint.owner_id == user.id)
        .order_by(InboundEndpoint.id.desc())
    )
    return [_serialize_endpoint(ep) for ep in res.scalars().all()]


@router.post("", response_model=EndpointOut, status_code=status.HTTP_201_CREATED)
async def create_endpoint(
    body: EndpointCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    template = dict(body.parse_template)
    if not template:
        preset = get_preset_by_type(body.preset_type)
        if preset:
            template = dict(preset["template"])

    ep = InboundEndpoint(
        owner_id=user.id,
        name=body.name.strip(),
        endpoint_key=generate_endpoint_key(),
        auth_type=body.auth_type,
        auth_secret_encrypted=encrypt_str(body.auth_secret.strip()) if body.auth_secret else None,
        preset_type=body.preset_type,
        parse_template_json=json.dumps(template, ensure_ascii=False),
        default_level=body.default_level,
        default_tags_json=json.dumps(body.default_tags, ensure_ascii=False),
        enabled=body.enabled,
        description=body.description,
    )
    db.add(ep)
    await db.commit()
    await db.refresh(ep)
    return _serialize_endpoint(ep)


@router.put("/{endpoint_id}", response_model=EndpointOut)
async def update_endpoint(
    endpoint_id: int,
    body: EndpointUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ep = await db.get(InboundEndpoint, endpoint_id)
    if not ep or ep.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入站端点不存在")

    if body.name is not None:
        ep.name = body.name.strip()
    if body.auth_type is not None:
        ep.auth_type = body.auth_type
    if body.auth_secret is not None:
        if not is_masked_placeholder(body.auth_secret):
            ep.auth_secret_encrypted = encrypt_str(body.auth_secret.strip()) if body.auth_secret.strip() else None
    if body.preset_type is not None:
        ep.preset_type = body.preset_type
    if body.parse_template is not None:
        ep.parse_template_json = json.dumps(body.parse_template, ensure_ascii=False)
    if body.default_level is not None:
        ep.default_level = body.default_level
    if body.default_tags is not None:
        ep.default_tags_json = json.dumps(body.default_tags, ensure_ascii=False)
    if body.enabled is not None:
        ep.enabled = body.enabled
    if body.description is not None:
        ep.description = body.description
    if body.regenerate_key:
        ep.endpoint_key = generate_endpoint_key()

    await db.commit()
    await db.refresh(ep)
    return _serialize_endpoint(ep)


@router.delete("/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_endpoint(
    endpoint_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ep = await db.get(InboundEndpoint, endpoint_id)
    if not ep or ep.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入站端点不存在")
    await db.delete(ep)
    await db.commit()


@router.post("/debug-template")
async def debug_template(
    body: DebugTemplateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw_body = body.raw_body or (
        json.dumps(body.payload, ensure_ascii=False) if isinstance(body.payload, (dict, list)) else str(body.payload or "")
    )
    msg, filtered, err = parse_webhook_payload(
        payload=body.payload,
        raw_body=raw_body,
        headers=body.headers,
        query=body.query,
        template_config=body.parse_template,
        preset_type=body.preset_type,
        default_level=body.default_level,
        default_tags=body.default_tags,
        source_name="debugger",
    )

    if err:
        return {"ok": False, "filtered": False, "error": err, "message": None, "matched_rules": []}
    if filtered or msg is None:
        return {"ok": True, "filtered": True, "error": None, "message": None, "matched_rules": []}

    # Dry-run routing evaluation for the current user
    rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == user.id))
    matched = evaluate_routing_rules(
        list(rules_res.scalars().all()),
        message=msg,
        source_type="webhook",
        endpoint_id=body.endpoint_id,
    )

    ch_ids: set[int] = set()
    for m in matched:
        for tg in m.target_groups:
            ch_ids.add(tg.primary_channel_id)
            ch_ids.update(tg.fallback_channel_ids)
    ch_names: dict[int, str] = {}
    if ch_ids:
        ch_res = await db.execute(select(Channel).where(Channel.id.in_(ch_ids)))
        for ch in ch_res.scalars().all():
            ch_names[ch.id] = ch.name

    matched_summary = [
        {
            "rule_id": m.rule_id,
            "rule_name": m.rule_name,
            "priority": m.priority,
            "stop_on_match": m.stop_on_match,
            "target_groups": [
                {
                    "primary_channel_id": tg.primary_channel_id,
                    "primary_channel_name": ch_names.get(tg.primary_channel_id, f"#{tg.primary_channel_id}"),
                    "fallback_channels": [
                        {"id": fid, "name": ch_names.get(fid, f"#{fid}")} for fid in tg.fallback_channel_ids
                    ],
                    "max_retries": tg.max_retries,
                }
                for tg in m.target_groups
            ],
        }
        for m in matched
    ]

    return {
        "ok": True,
        "filtered": False,
        "error": None,
        "message": msg.model_dump(mode="json"),
        "matched_rules": matched_summary,
    }


@router.post("/{endpoint_id}/test-send")
async def test_send_endpoint(
    endpoint_id: int,
    body: EndpointTestSendRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ep = await db.get(InboundEndpoint, endpoint_id)
    if not ep or ep.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入站端点不存在")
    if not ep.enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该入站端点当前处于停用状态，请先启用")

    try:
        tpl_cfg = json.loads(ep.parse_template_json or "{}")
    except json.JSONDecodeError:
        tpl_cfg = {}
    try:
        default_tags = json.loads(ep.default_tags_json or "[]")
    except json.JSONDecodeError:
        default_tags = []

    raw_body = body.raw_body or (
        json.dumps(body.payload, ensure_ascii=False)
        if isinstance(body.payload, (dict, list))
        else str(body.payload or "")
    )
    msg, filtered, parse_err = parse_webhook_payload(
        payload=body.payload,
        raw_body=raw_body,
        headers=body.headers,
        query=body.query,
        template_config=tpl_cfg,
        preset_type=ep.preset_type,
        default_level=ep.default_level,
        default_tags=default_tags,
        source_name=ep.name,
    )
    if parse_err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=parse_err)

    if filtered or msg is None:
        return {
            "ok": True,
            "filtered": True,
            "message_id": None,
            "status": "ignored",
            "matched_targets": 0,
            "message": None,
            "deliveries": [],
        }

    msg_row = Message(
        owner_id=user.id,
        source_type="webhook",
        endpoint_id=ep.id,
        raw_payload_json=json.dumps(body.payload, ensure_ascii=False)[:16000],
        title=msg.title,
        content=msg.content,
        level=msg.level,
        format=msg.format,
        tags_json=json.dumps(msg.tags, ensure_ascii=False),
        url=msg.url,
        image_url=msg.image_url,
        extra_json="{}",
        status="pending",
    )
    db.add(msg_row)
    await db.commit()
    await db.refresh(msg_row)

    rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == user.id))
    matched = evaluate_routing_rules(
        list(rules_res.scalars().all()),
        message=msg,
        source_type="webhook",
        endpoint_id=ep.id,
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

    logs_res = await db.execute(
        select(DeliveryLog).where(DeliveryLog.message_id == msg_row.id).order_by(DeliveryLog.id.asc())
    )
    deliveries = []
    for d in logs_res.scalars().all():
        try:
            req_summary = json.loads(d.request_summary_json or "{}")
        except json.JSONDecodeError:
            req_summary = {}
        deliveries.append(
            {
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
        )

    return {
        "ok": final_status in ("success", "partial"),
        "filtered": False,
        "message_id": msg_row.id,
        "status": final_status,
        "matched_targets": len(target_groups),
        "message": msg.model_dump(mode="json"),
        "deliveries": deliveries,
    }

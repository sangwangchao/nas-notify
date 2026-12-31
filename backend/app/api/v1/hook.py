from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decrypt_str
from app.models.endpoint import InboundEndpoint
from app.models.message import Message
from app.models.rule import RoutingRule
from app.services.dispatcher import dispatch_target_groups
from app.services.parser import parse_webhook_payload
from app.services.router import TargetGroup, evaluate_routing_rules

router = APIRouter(tags=["webhook-inbound"])


def _verify_endpoint_auth(ep: InboundEndpoint, request: Request, raw_bytes: bytes) -> None:
    if ep.auth_type == "none":
        return
    secret = decrypt_str(ep.auth_secret_encrypted)
    if not secret:
        return

    if ep.auth_type == "token_header":
        header_val = request.headers.get("x-webhook-token") or request.headers.get("authorization") or ""
        if header_val.lower().startswith("bearer "):
            header_val = header_val[7:].strip()
        if not hmac.compare_digest(header_val.strip(), secret):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook Header Token 校验失败")

    elif ep.auth_type == "token_query":
        q_val = request.query_params.get("token") or ""
        if not hmac.compare_digest(q_val.strip(), secret):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook Query Token 校验失败")

    elif ep.auth_type == "hmac_sha256":
        sig = request.headers.get("x-hub-signature-256") or request.headers.get("x-signature-256") or ""
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
        if not sig or not hmac.compare_digest(sig.strip(), expected):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook HMAC-SHA256 签名校验失败")


async def _extract_payload(request: Request) -> tuple[Any, str, bytes]:
    raw_bytes = await request.body()
    raw_body = raw_bytes.decode("utf-8", errors="replace")
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type or raw_body.strip().startswith(("{", "[")):
        try:
            return json.loads(raw_body), raw_body, raw_bytes
        except json.JSONDecodeError:
            pass

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            form = await request.form()
            data: dict[str, Any] = {}
            for k, v in form.multi_items():
                val_str = str(v)
                if val_str.strip().startswith(("{", "[")):
                    try:
                        data[k] = json.loads(val_str)
                        continue
                    except json.JSONDecodeError:
                        pass
                data[k] = val_str
            return data, raw_body, raw_bytes
        except Exception:
            pass

    if not raw_body and request.query_params:
        return dict(request.query_params), raw_body, raw_bytes

    return {"text": raw_body} if raw_body else {}, raw_body, raw_bytes


@router.api_route("/hook/{endpoint_key}", methods=["POST", "GET"])
async def receive_webhook(
    endpoint_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(InboundEndpoint).where(InboundEndpoint.endpoint_key == endpoint_key))
    ep = res.scalar_one_or_none()
    if not ep or not ep.enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入站 Webhook 端点不存在或已禁用")

    payload, raw_body, raw_bytes = await _extract_payload(request)
    _verify_endpoint_auth(ep, request, raw_bytes)

    try:
        tpl_cfg = json.loads(ep.parse_template_json or "{}")
    except json.JSONDecodeError:
        tpl_cfg = {}
    try:
        default_tags = json.loads(ep.default_tags_json or "[]")
    except json.JSONDecodeError:
        default_tags = []

    msg, filtered, parse_err = parse_webhook_payload(
        payload=payload,
        raw_body=raw_body,
        headers=dict(request.headers),
        query=dict(request.query_params),
        template_config=tpl_cfg,
        preset_type=ep.preset_type,
        default_level=ep.default_level,
        default_tags=default_tags,
        source_name=ep.name,
    )

    if parse_err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=parse_err)

    if filtered or msg is None:
        return JSONResponse(status_code=status.HTTP_200_OK, content={"status": "ignored", "reason": "filtered"})

    msg_row = Message(
        owner_id=ep.owner_id,
        source_type="webhook",
        endpoint_id=ep.id,
        raw_payload_json=json.dumps(payload, ensure_ascii=False)[:16000],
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

    rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == ep.owner_id))
    matched = evaluate_routing_rules(
        list(rules_res.scalars().all()),
        message=msg,
        source_type="webhook",
        endpoint_id=ep.id,
    )
    target_groups: list[TargetGroup] = []
    for m in matched:
        target_groups.extend(m.target_groups)

    if sync:
        final_status = await dispatch_target_groups(
            message_id=msg_row.id,
            owner_id=ep.owner_id,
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
        owner_id=ep.owner_id,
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

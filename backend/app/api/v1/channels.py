from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.channels import NormalizedMessage, get_channel_provider, list_channel_metas
from app.core.database import get_db
from app.core.security import (
    decrypt_json,
    decrypt_str,
    encrypt_json,
    encrypt_str,
    is_masked_placeholder,
    mask_secret_value,
)
from app.models.channel import Channel
from app.models.user import User
from app.schemas import ChannelCreate, ChannelDraftTestRequest, ChannelOut, ChannelTestRequest, ChannelUpdate
from app.services.dispatcher import get_global_proxy_url, send_via_channel_once, send_with_provider_once

router = APIRouter(prefix="/api/v1/channels", tags=["channels"])


def _can_edit_channel(ch: Channel, user: User) -> bool:
    if ch.owner_id == user.id:
        return True
    if ch.is_public and user.role == "admin":
        return True
    return False


def _serialize_channel(ch: Channel, user: User) -> ChannelOut:
    can_edit = _can_edit_channel(ch, user)
    if not can_edit:
        # Public channel viewed by non-admin: hide all config secrets and proxy credentials
        return ChannelOut(
            id=ch.id,
            owner_id=ch.owner_id,
            name=ch.name,
            type=ch.type,
            is_public=ch.is_public,
            enabled=ch.enabled,
            config={},
            proxy_mode=ch.proxy_mode,
            proxy_url=None,
            custom_base_url=None,
            description=ch.description,
            can_edit=False,
            created_at=ch.created_at,
            updated_at=ch.updated_at,
        )

    provider = get_channel_provider(ch.type)
    secret_fields = provider.secret_fields if provider else set()
    raw_cfg = decrypt_json(ch.config_encrypted)
    masked_cfg: dict[str, Any] = {}
    for k, v in raw_cfg.items():
        if k in secret_fields and v not in (None, ""):
            masked_cfg[k] = mask_secret_value(v)
        else:
            masked_cfg[k] = v

    raw_proxy = decrypt_str(ch.proxy_url_encrypted)
    masked_proxy = mask_secret_value(raw_proxy) if raw_proxy else None

    return ChannelOut(
        id=ch.id,
        owner_id=ch.owner_id,
        name=ch.name,
        type=ch.type,
        is_public=ch.is_public,
        enabled=ch.enabled,
        config=masked_cfg,
        proxy_mode=ch.proxy_mode,
        proxy_url=masked_proxy,
        custom_base_url=ch.custom_base_url,
        description=ch.description,
        can_edit=True,
        created_at=ch.created_at,
        updated_at=ch.updated_at,
    )


@router.get("/types")
async def get_channel_types(_user: User = Depends(get_current_user)):
    return [meta.model_dump() for meta in list_channel_metas()]


@router.post("/test-draft")
async def test_draft_channel(
    body: ChannelDraftTestRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    provider = get_channel_provider(body.type)
    if not provider:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"不支持的渠道类型: {body.type}")

    merged_config: dict[str, Any] = dict(body.config)
    effective_proxy_url: str | None = body.proxy_url.strip() if body.proxy_url else None

    if body.channel_id is not None:
        ch = await db.get(Channel, body.channel_id)
        if not ch or (ch.owner_id != user.id and not ch.is_public):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="渠道不存在")
        if not _can_edit_channel(ch, user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权直接测试他人或管理员公共渠道配置")
        if ch.type != body.type:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="渠道类型与所选已有渠道不一致")

        existing_cfg = decrypt_json(ch.config_encrypted)
        merged_config = dict(existing_cfg)
        for k, v in body.config.items():
            if k in provider.secret_fields and is_masked_placeholder(v):
                continue
            merged_config[k] = v

        if body.proxy_url is not None and is_masked_placeholder(body.proxy_url):
            effective_proxy_url = decrypt_str(ch.proxy_url_encrypted)

    try:
        cleaned_config = provider.validate_config(merged_config)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    global_proxy_url = await get_global_proxy_url(db)
    msg = NormalizedMessage(
        title=body.title,
        content=body.content,
        level=body.level,
        format=body.format,
        tags=body.tags,
        url=body.url or None,
        image_url=body.image_url or None,
        source_name="quick_send_draft",
    )
    result, duration_ms = await send_with_provider_once(
        channel_type=body.type,
        config=cleaned_config,
        proxy_mode=body.proxy_mode,
        channel_proxy_url=effective_proxy_url,
        custom_base_url=body.custom_base_url.strip() if body.custom_base_url else None,
        message=msg,
        global_proxy_url=global_proxy_url,
    )
    return {
        "success": result.success,
        "status_code": result.status_code,
        "response_body": result.response_body,
        "error_message": result.error_message,
        "duration_ms": duration_ms,
        "request_summary": result.request_summary,
    }


@router.get("", response_model=list[ChannelOut])
async def list_channels(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Channel)
        .where(or_(Channel.owner_id == user.id, Channel.is_public.is_(True)))
        .order_by(Channel.is_public.desc(), Channel.id.desc())
    )
    res = await db.execute(stmt)
    return [_serialize_channel(ch, user) for ch in res.scalars().all()]


@router.post("", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
async def create_channel(
    body: ChannelCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    provider = get_channel_provider(body.type)
    if not provider:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"不支持的渠道类型: {body.type}")

    if body.is_public and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可创建公共渠道")

    try:
        cleaned_config = provider.validate_config(body.config)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    ch = Channel(
        owner_id=user.id,
        name=body.name.strip(),
        type=body.type,
        is_public=body.is_public if user.role == "admin" else False,
        enabled=body.enabled,
        config_encrypted=encrypt_json(cleaned_config),
        proxy_mode=body.proxy_mode,
        proxy_url_encrypted=encrypt_str(body.proxy_url.strip()) if body.proxy_url else None,
        custom_base_url=body.custom_base_url.strip() if body.custom_base_url else None,
        description=body.description,
    )
    db.add(ch)
    await db.commit()
    await db.refresh(ch)
    return _serialize_channel(ch, user)


@router.get("/{channel_id}", response_model=ChannelOut)
async def get_channel(
    channel_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ch = await db.get(Channel, channel_id)
    if not ch or (ch.owner_id != user.id and not ch.is_public):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="渠道不存在")
    return _serialize_channel(ch, user)


@router.put("/{channel_id}", response_model=ChannelOut)
async def update_channel(
    channel_id: int,
    body: ChannelUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ch = await db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="渠道不存在")
    if not _can_edit_channel(ch, user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权修改该渠道")

    if body.name is not None:
        ch.name = body.name.strip()
    if body.is_public is not None:
        if body.is_public and user.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可设为公共渠道")
        ch.is_public = body.is_public
    if body.enabled is not None:
        ch.enabled = body.enabled
    if body.proxy_mode is not None:
        ch.proxy_mode = body.proxy_mode
    if body.proxy_url is not None:
        if not is_masked_placeholder(body.proxy_url):
            ch.proxy_url_encrypted = encrypt_str(body.proxy_url.strip()) if body.proxy_url.strip() else None
    if body.custom_base_url is not None:
        ch.custom_base_url = body.custom_base_url.strip() or None
    if body.description is not None:
        ch.description = body.description

    if body.config is not None:
        provider = get_channel_provider(ch.type)
        secret_fields = provider.secret_fields if provider else set()
        existing_cfg = decrypt_json(ch.config_encrypted)
        merged = dict(existing_cfg)
        for k, v in body.config.items():
            if k in secret_fields and is_masked_placeholder(v):
                continue
            merged[k] = v
        if provider:
            try:
                merged = provider.validate_config(merged)
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        ch.config_encrypted = encrypt_json(merged)

    await db.commit()
    await db.refresh(ch)
    return _serialize_channel(ch, user)


@router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(
    channel_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ch = await db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="渠道不存在")
    if not _can_edit_channel(ch, user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权删除该渠道")
    await db.delete(ch)
    await db.commit()


@router.post("/{channel_id}/test")
async def test_channel(
    channel_id: int,
    body: ChannelTestRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ch = await db.get(Channel, channel_id)
    if not ch or (ch.owner_id != user.id and not ch.is_public):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="渠道不存在")
    if not _can_edit_channel(ch, user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权直接测试他人或管理员公共渠道配置")

    global_proxy_url = await get_global_proxy_url(db)
    msg = NormalizedMessage(
        title=body.title,
        content=body.content,
        level=body.level,
        format="markdown",
        tags=["test"],
        url=body.url,
        source_name="manual_test",
    )
    result, duration_ms = await send_via_channel_once(ch, msg, global_proxy_url)
    return {
        "success": result.success,
        "status_code": result.status_code,
        "response_body": result.response_body,
        "error_message": result.error_message,
        "duration_ms": duration_ms,
    }

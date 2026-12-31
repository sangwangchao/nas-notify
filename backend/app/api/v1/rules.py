from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.channel import Channel
from app.models.rule import RoutingRule
from app.models.user import User
from app.schemas import RuleCreate, RuleOut, RuleReorderItem, RuleUpdate

router = APIRouter(prefix="/api/v1/rules", tags=["rules"])


def _serialize_rule(rule: RoutingRule) -> RuleOut:
    try:
        conds = json.loads(rule.match_conditions_json or "{}")
    except json.JSONDecodeError:
        conds = {}
    try:
        targets = json.loads(rule.targets_json or "[]")
    except json.JSONDecodeError:
        targets = []

    return RuleOut(
        id=rule.id,
        owner_id=rule.owner_id,
        name=rule.name,
        priority=rule.priority,
        enabled=rule.enabled,
        stop_on_match=rule.stop_on_match,
        match_conditions=conds if isinstance(conds, dict) else {},
        targets=targets if isinstance(targets, list) else [],
        description=rule.description,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


async def _validate_accessible_channels(db: AsyncSession, user: User, targets: list) -> None:
    ids: set[int] = set()
    for t in targets:
        ids.add(t.primary_channel_id)
        ids.update(t.fallback_channel_ids)
    if not ids:
        return
    res = await db.execute(
        select(Channel.id).where(
            Channel.id.in_(ids),
            or_(Channel.owner_id == user.id, Channel.is_public.is_(True)),
        )
    )
    allowed = set(res.scalars().all())
    missing = ids - allowed
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"包含不存在或无权限引用的渠道 ID: {sorted(missing)}",
        )


@router.get("", response_model=list[RuleOut])
async def list_rules(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(RoutingRule)
        .where(RoutingRule.owner_id == user.id)
        .order_by(RoutingRule.priority.asc(), RoutingRule.id.asc())
    )
    return [_serialize_rule(r) for r in res.scalars().all()]


@router.post("", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(
    body: RuleCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _validate_accessible_channels(db, user, body.targets)
    rule = RoutingRule(
        owner_id=user.id,
        name=body.name.strip(),
        priority=body.priority,
        enabled=body.enabled,
        stop_on_match=body.stop_on_match,
        match_conditions_json=json.dumps(body.match_conditions.model_dump(), ensure_ascii=False),
        targets_json=json.dumps([t.model_dump() for t in body.targets], ensure_ascii=False),
        description=body.description,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return _serialize_rule(rule)


@router.put("/reorder")
async def reorder_rules(
    items: list[RuleReorderItem],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ids = [i.id for i in items]
    res = await db.execute(
        select(RoutingRule).where(RoutingRule.owner_id == user.id, RoutingRule.id.in_(ids))
    )
    rules_map = {r.id: r for r in res.scalars().all()}
    for item in items:
        if item.id in rules_map:
            rules_map[item.id].priority = item.priority
    await db.commit()
    return {"updated": len(rules_map)}


@router.put("/{rule_id}", response_model=RuleOut)
async def update_rule(
    rule_id: int,
    body: RuleUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rule = await db.get(RoutingRule, rule_id)
    if not rule or rule.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="路由规则不存在")

    if body.targets is not None:
        await _validate_accessible_channels(db, user, body.targets)
        rule.targets_json = json.dumps([t.model_dump() for t in body.targets], ensure_ascii=False)
    if body.name is not None:
        rule.name = body.name.strip()
    if body.priority is not None:
        rule.priority = body.priority
    if body.enabled is not None:
        rule.enabled = body.enabled
    if body.stop_on_match is not None:
        rule.stop_on_match = body.stop_on_match
    if body.match_conditions is not None:
        rule.match_conditions_json = json.dumps(body.match_conditions.model_dump(), ensure_ascii=False)
    if body.description is not None:
        rule.description = body.description

    await db.commit()
    await db.refresh(rule)
    return _serialize_rule(rule)


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rule = await db.get(RoutingRule, rule_id)
    if not rule or rule.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="路由规则不存在")
    await db.delete(rule)
    await db.commit()

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import generate_api_token
from app.models.token import ApiToken
from app.models.user import User
from app.schemas import TokenCreate, TokenCreateResponse, TokenOut

router = APIRouter(prefix="/api/v1/tokens", tags=["tokens"])


def _serialize_token(t: ApiToken) -> TokenOut:
    return TokenOut(
        id=t.id,
        name=t.name,
        token_prefix=t.token_prefix,
        enabled=t.enabled,
        last_used_at=t.last_used_at,
        expires_at=t.expires_at,
        created_at=t.created_at,
    )


@router.get("", response_model=list[TokenOut])
async def list_tokens(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiToken).where(ApiToken.owner_id == user.id).order_by(ApiToken.id.desc())
    )
    return [_serialize_token(t) for t in res.scalars().all()]


@router.post("", response_model=TokenCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_token(
    body: TokenCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw_token, prefix, token_hash = generate_api_token()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=body.expires_days)
        if body.expires_days
        else None
    )
    tok = ApiToken(
        owner_id=user.id,
        name=body.name.strip(),
        token_prefix=prefix,
        token_hash=token_hash,
        enabled=True,
        expires_at=expires_at,
    )
    db.add(tok)
    await db.commit()
    await db.refresh(tok)

    return TokenCreateResponse(
        **_serialize_token(tok).model_dump(),
        token=raw_token,
    )


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_token(
    token_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tok = await db.get(ApiToken, token_id)
    if not tok or tok.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API Token 不存在")
    await db.delete(tok)
    await db.commit()

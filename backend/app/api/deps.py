from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token, hash_token
from app.models.token import ApiToken
from app.models.user import User

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录已过期")

    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的访问令牌")

    user = await db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已被禁用")
    return user


async def get_current_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user


async def get_user_by_api_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    token_query: str | None = Query(default=None, alias="token"),
    db: AsyncSession = Depends(get_db),
) -> User:
    raw_token = None
    if credentials and credentials.credentials:
        raw_token = credentials.credentials.strip()
    elif x_api_key:
        raw_token = x_api_key.strip()
    elif token_query:
        raw_token = token_query.strip()

    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="缺少 API Token")

    # Support JWT as well for convenience when testing from Web UI
    if not raw_token.startswith("nn_"):
        jwt_payload = decode_access_token(raw_token)
        if jwt_payload and jwt_payload.get("sub"):
            user = await db.get(User, int(jwt_payload["sub"]))
            if user and user.is_active:
                return user

    token_hash = hash_token(raw_token)
    res = await db.execute(select(ApiToken).where(ApiToken.token_hash == token_hash))
    api_token = res.scalar_one_or_none()
    if not api_token or not api_token.enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效或已禁用的 API Token")

    now = datetime.now(timezone.utc)
    if api_token.expires_at:
        exp = api_token.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API Token 已过期")

    user = await db.get(User, api_token.owner_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token 所属用户不可用")

    api_token.last_used_at = now
    await db.commit()
    return user

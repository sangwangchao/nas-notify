from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.core.security import decrypt_str, encrypt_str, hash_password, is_masked_placeholder, mask_secret_value
from app.models.setting import SystemSetting
from app.models.user import User
from app.schemas import AdminUserCreate, AdminUserUpdate, SystemSettingsUpdate, UserOut
from app.services.cleanup import cleanup_expired_logs

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.get("/users", response_model=list[UserOut])
async def list_users(
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User).order_by(User.id.asc()))
    return [_to_user_out(u) for u in res.scalars().all()]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminUserCreate,
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(select(User).where(User.username == body.username.strip()))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户名已存在")

    u = User(
        username=body.username.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        is_active=body.is_active,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return _to_user_out(u)


@router.put("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: AdminUserUpdate,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if u.id == admin.id and body.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能禁用当前登录的管理员自身")
    if u.id == admin.id and body.role == "user":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能撤销当前登录管理员的管理员角色")

    if body.password:
        u.password_hash = hash_password(body.password)
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active

    await db.commit()
    await db.refresh(u)
    return _to_user_out(u)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能删除当前登录的管理员账号")
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    await db.delete(u)
    await db.commit()


async def _set_setting(db: AsyncSession, key: str, value: str, is_secret: bool = False) -> None:
    row = await db.get(SystemSetting, key)
    stored_val = (encrypt_str(value) or "") if (is_secret and value) else value
    if row:
        row.value_text = stored_val
        row.is_secret = is_secret
    else:
        db.add(SystemSetting(key=key, value_text=stored_val, is_secret=is_secret))


@router.get("/settings")
async def get_settings_admin(
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(SystemSetting))
    kv = {s.key: s for s in res.scalars().all()}

    proxy_row = kv.get("global_proxy_url")
    raw_proxy = ""
    if proxy_row and proxy_row.value_text:
        raw_proxy = (decrypt_str(proxy_row.value_text) or "") if proxy_row.is_secret else proxy_row.value_text

    return {
        "site_title": kv["site_title"].value_text if "site_title" in kv and kv["site_title"].value_text else "NAS 统一消息通知中心",
        "global_proxy_url": mask_secret_value(raw_proxy) if raw_proxy else "",
        "has_global_proxy": bool(raw_proxy),
        "log_retention_days": int(kv["log_retention_days"].value_text) if "log_retention_days" in kv else 30,
        "log_retention_max_count": int(kv["log_retention_max_count"].value_text) if "log_retention_max_count" in kv else 10000,
    }


@router.put("/settings")
async def update_settings_admin(
    body: SystemSettingsUpdate,
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    if body.site_title is not None:
        await _set_setting(db, "site_title", body.site_title.strip() or "NAS 统一消息通知中心", is_secret=False)
    if body.global_proxy_url is not None and not is_masked_placeholder(body.global_proxy_url):
        await _set_setting(db, "global_proxy_url", body.global_proxy_url.strip(), is_secret=True)
    if body.log_retention_days is not None:
        await _set_setting(db, "log_retention_days", str(body.log_retention_days), is_secret=False)
    if body.log_retention_max_count is not None:
        await _set_setting(db, "log_retention_max_count", str(body.log_retention_max_count), is_secret=False)

    await db.commit()
    return await get_settings_admin(_admin=_admin, db=db)


@router.post("/logs/cleanup")
async def trigger_log_cleanup(
    _admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    return await cleanup_expired_logs(db)

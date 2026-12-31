from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas import ChangePasswordRequest, LoginRequest, LoginResponse, SetupAdminRequest, UserOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/setup", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def setup_first_admin(body: SetupAdminRequest, db: AsyncSession = Depends(get_db)):
    count_res = await db.execute(select(func.count()).select_from(User))
    if (count_res.scalar_one() or 0) > 0:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="系统已完成初始化，禁止重复创建初始管理员")

    admin = User(
        username=body.username.strip(),
        password_hash=hash_password(body.password),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)

    token = create_access_token(admin.id, admin.username, admin.role)
    return LoginResponse(access_token=token, user=_to_user_out(admin))


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(User).where(User.username == body.username.strip()))
    user = res.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用，请联系管理员")

    token = create_access_token(user.id, user.username, user.role)
    return LoginResponse(access_token=token, user=_to_user_out(user))


@router.get("/me", response_model=UserOut)
async def get_me(user: User = Depends(get_current_user)):
    return _to_user_out(user)


@router.put("/password")
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    return {"message": "密码修改成功"}

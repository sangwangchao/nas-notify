from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.database import get_db
from app.models.setting import SystemSetting
from app.models.user import User

router = APIRouter(prefix="/api/v1/system", tags=["system"])


@router.get("/health")
async def health_check():
    settings = get_settings()
    return {"status": "ok", "app": settings.app_name, "version": settings.app_version}


@router.get("/status")
async def system_status(db: AsyncSession = Depends(get_db)):
    settings = get_settings()
    count_res = await db.execute(select(func.count()).select_from(User))
    user_count = count_res.scalar_one() or 0

    title_res = await db.execute(select(SystemSetting).where(SystemSetting.key == "site_title"))
    title_row = title_res.scalar_one_or_none()

    return {
        "initialized": user_count > 0,
        "version": settings.app_version,
        "site_title": title_row.value_text if title_row and title_row.value_text else "NAS 统一消息通知中心",
    }

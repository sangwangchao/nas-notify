from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from app.api.v1 import admin, auth, channels, compat, endpoints, hook, logs, push, rules, sdk_download, system, tokens
from app.config import get_settings
from app.core.database import create_all_tables, dispose_engine, get_session_factory, init_engine
from app.core.security import get_master_secret, hash_password
from app.models.user import User
from app.services.cleanup import run_cleanup_loop

logger = logging.getLogger(__name__)


async def _seed_initial_admin_if_configured() -> None:
    settings = get_settings()
    if not settings.initial_admin_user or not settings.initial_admin_password:
        return
    factory = get_session_factory()
    async with factory() as db:
        count_res = await db.execute(select(func.count()).select_from(User))
        if (count_res.scalar_one() or 0) == 0:
            db.add(
                User(
                    username=settings.initial_admin_user.strip(),
                    password_hash=hash_password(settings.initial_admin_password),
                    role="admin",
                    is_active=True,
                )
            )
            await db.commit()
            logger.info("Seeded initial admin user '%s' from environment", settings.initial_admin_user)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    get_master_secret()
    init_engine()
    await create_all_tables()
    await _seed_initial_admin_if_configured()

    stop_event = asyncio.Event()
    cleanup_task = asyncio.create_task(run_cleanup_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="NAS-Notify API",
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Nas-Notify-Message-Id", "X-Nas-Notify-Status"],
    )

    # Register API routers
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(channels.router)
    app.include_router(endpoints.router)
    app.include_router(rules.router)
    app.include_router(push.router)
    app.include_router(hook.router)
    app.include_router(compat.router)
    app.include_router(sdk_download.router)
    app.include_router(logs.router)
    app.include_router(tokens.router)
    app.include_router(admin.router)

    # Serve compiled Vue 3 SPA when static directory exists
    static_dir = settings.static_dir
    if static_dir.exists() and (static_dir / "index.html").exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith(("api/", "hook/", "compat/", "sdk/", "docs", "redoc", "openapi.json")):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(static_dir.resolve())):
                return FileResponse(str(candidate))
            return FileResponse(str(static_dir / "index.html"))

    return app


app = create_app()

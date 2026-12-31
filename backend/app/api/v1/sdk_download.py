from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import get_settings

router = APIRouter(prefix="/sdk", tags=["sdk-download"])


def _sdk_files() -> dict[str, tuple[Path, str, str]]:
    sdk_root = get_settings().resolved_sdk_dir
    return {
        "python/nas_notify_sdk.py": (
            sdk_root / "python" / "nas_notify_sdk.py",
            "text/x-python; charset=utf-8",
            "nas_notify_sdk.py",
        ),
        "js/nas-notify-sdk.mjs": (
            sdk_root / "js" / "dist" / "nas-notify-sdk.mjs",
            "application/javascript; charset=utf-8",
            "nas-notify-sdk.mjs",
        ),
        "js/nas-notify-sdk.cjs": (
            sdk_root / "js" / "dist" / "nas-notify-sdk.cjs",
            "application/javascript; charset=utf-8",
            "nas-notify-sdk.cjs",
        ),
        "js/nas-notify-sdk.d.ts": (
            sdk_root / "js" / "dist" / "nas-notify-sdk.d.ts",
            "text/plain; charset=utf-8",
            "nas-notify-sdk.d.ts",
        ),
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


@router.get("/manifest")
async def get_sdk_manifest():
    settings = get_settings()
    files_info = []
    for rel_url, (path, media_type, filename) in _sdk_files().items():
        if path.is_file():
            files_info.append(
                {
                    "path": f"/sdk/{rel_url}",
                    "filename": filename,
                    "media_type": media_type,
                    "size_bytes": path.stat().st_size,
                    "sha256": _sha256_file(path),
                }
            )
    return {
        "version": settings.app_version,
        "files": files_info,
    }


def _serve_sdk_file(key: str) -> FileResponse:
    mapping = _sdk_files()
    entry = mapping.get(key)
    if not entry:
        raise HTTPException(status_code=404, detail="SDK file not found")
    path, media_type, filename = entry
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"SDK artifact not built or missing: {filename}")
    return FileResponse(path=str(path), media_type=media_type, filename=filename)


@router.get("/python/nas_notify_sdk.py")
async def download_python_sdk():
    return _serve_sdk_file("python/nas_notify_sdk.py")


@router.get("/js/nas-notify-sdk.mjs")
async def download_js_esm_sdk():
    return _serve_sdk_file("js/nas-notify-sdk.mjs")


@router.get("/js/nas-notify-sdk.cjs")
async def download_js_cjs_sdk():
    return _serve_sdk_file("js/nas-notify-sdk.cjs")


@router.get("/js/nas-notify-sdk.d.ts")
async def download_js_dts_sdk():
    return _serve_sdk_file("js/nas-notify-sdk.d.ts")

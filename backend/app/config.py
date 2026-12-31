from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "nas-notify"
    app_version: str = "0.1.0"
    data_dir: Path = Path("./data")
    database_url: str | None = None
    app_secret_key: str | None = None
    initial_admin_user: str | None = None
    initial_admin_password: str | None = None
    jwt_expire_hours: int = 168  # 7 days
    log_level: str = "INFO"
    static_dir: Path = Path(__file__).resolve().parent.parent / "static"
    sdk_dir: Path | None = None

    @property
    def resolved_sdk_dir(self) -> Path:
        if self.sdk_dir:
            return self.sdk_dir.resolve()
        backend_sdk = Path(__file__).resolve().parent.parent / "sdk"
        if backend_sdk.exists():
            return backend_sdk
        return Path(__file__).resolve().parent.parent.parent / "sdk"

    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir.resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_path = (self.resolved_data_dir / "nas_notify.db").as_posix()
        return f"sqlite+aiosqlite:///{db_path}"


@lru_cache
def get_settings() -> Settings:
    return Settings()

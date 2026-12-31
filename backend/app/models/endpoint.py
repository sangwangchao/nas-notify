from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.user import utcnow


class InboundEndpoint(Base):
    __tablename__ = "inbound_endpoints"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    endpoint_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    auth_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="none"
    )  # none | token_header | token_query | hmac_sha256
    auth_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    preset_type: Mapped[str] = mapped_column(String(50), nullable=False, default="generic_json")
    parse_template_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    default_level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    default_tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# --- Auth & Users ---
class SetupAdminRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    role: Literal["admin", "user"] = "user"
    is_active: bool = True


class AdminUserUpdate(BaseModel):
    password: str | None = Field(default=None, min_length=6, max_length=128)
    role: Literal["admin", "user"] | None = None
    is_active: bool | None = None


# --- Channels ---
class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str
    is_public: bool = False
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    proxy_mode: Literal["inherit", "none", "custom"] = "inherit"
    proxy_url: str | None = None
    custom_base_url: str | None = None
    description: str | None = None


class ChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_public: bool | None = None
    enabled: bool | None = None
    config: dict[str, Any] | None = None
    proxy_mode: Literal["inherit", "none", "custom"] | None = None
    proxy_url: str | None = None
    custom_base_url: str | None = None
    description: str | None = None


class ChannelOut(BaseModel):
    id: int
    owner_id: int
    name: str
    type: str
    is_public: bool
    enabled: bool
    config: dict[str, Any]
    proxy_mode: str
    proxy_url: str | None = None
    custom_base_url: str | None = None
    description: str | None = None
    can_edit: bool = True
    created_at: datetime
    updated_at: datetime


class ChannelTestRequest(BaseModel):
    title: str = "NAS-Notify 连通性测试"
    content: str = "这是一条来自 **nas-notify** 的测试推送消息，说明该渠道配置正常。"
    level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    url: str | None = None


class ChannelDraftTestRequest(BaseModel):
    channel_id: int | None = None
    type: str
    config: dict[str, Any] = Field(default_factory=dict)
    proxy_mode: Literal["inherit", "none", "custom"] = "inherit"
    proxy_url: str | None = None
    custom_base_url: str | None = None
    title: str = "NAS-Notify 快速测试通知"
    content: str = Field(default="这是一条来自 **nas-notify** 快速配置页的测试消息。", min_length=1)
    level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    format: Literal["text", "markdown"] = "markdown"
    tags: list[str] = Field(default_factory=lambda: ["quick-test"])
    url: str | None = None
    image_url: str | None = None


# --- Endpoints ---
class EndpointCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    auth_type: Literal["none", "token_header", "token_query", "hmac_sha256"] = "none"
    auth_secret: str | None = None
    preset_type: str = "generic_json"
    parse_template: dict[str, Any] = Field(default_factory=dict)
    default_level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    default_tags: list[str] = Field(default_factory=list)
    enabled: bool = True
    description: str | None = None


class EndpointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    auth_type: Literal["none", "token_header", "token_query", "hmac_sha256"] | None = None
    auth_secret: str | None = None
    preset_type: str | None = None
    parse_template: dict[str, Any] | None = None
    default_level: Literal["debug", "info", "warning", "error", "critical"] | None = None
    default_tags: list[str] | None = None
    enabled: bool | None = None
    description: str | None = None
    regenerate_key: bool = False


class EndpointOut(BaseModel):
    id: int
    owner_id: int
    name: str
    endpoint_key: str
    auth_type: str
    auth_secret: str | None = None
    preset_type: str
    parse_template: dict[str, Any]
    default_level: str
    default_tags: list[str]
    enabled: bool
    description: str | None = None
    created_at: datetime
    updated_at: datetime


class DebugTemplateRequest(BaseModel):
    payload: Any = Field(default_factory=dict)
    raw_body: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str] = Field(default_factory=dict)
    preset_type: str = "generic_json"
    parse_template: dict[str, Any] = Field(default_factory=dict)
    default_level: str = "info"
    default_tags: list[str] = Field(default_factory=list)
    endpoint_id: int | None = None


class EndpointTestSendRequest(BaseModel):
    payload: Any = Field(default_factory=dict)
    raw_body: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str] = Field(default_factory=dict)


# --- Routing Rules ---
class RuleTargetGroupSchema(BaseModel):
    primary_channel_id: int
    fallback_channel_ids: list[int] = Field(default_factory=list)
    max_retries: int = Field(default=3, ge=1, le=5)


class RuleConditionsSchema(BaseModel):
    endpoint_ids: list[int] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    levels: list[str] = Field(default_factory=list)
    tags_any: list[str] = Field(default_factory=list)
    tags_all: list[str] = Field(default_factory=list)
    keyword_regex: str = ""


class RuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    priority: int = 100
    enabled: bool = True
    stop_on_match: bool = False
    match_conditions: RuleConditionsSchema = Field(default_factory=RuleConditionsSchema)
    targets: list[RuleTargetGroupSchema] = Field(default_factory=list)
    description: str | None = None


class RuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    priority: int | None = None
    enabled: bool | None = None
    stop_on_match: bool | None = None
    match_conditions: RuleConditionsSchema | None = None
    targets: list[RuleTargetGroupSchema] | None = None
    description: str | None = None


class RuleReorderItem(BaseModel):
    id: int
    priority: int


class RuleOut(BaseModel):
    id: int
    owner_id: int
    name: str
    priority: int
    enabled: bool
    stop_on_match: bool
    match_conditions: dict[str, Any]
    targets: list[dict[str, Any]]
    description: str | None = None
    created_at: datetime
    updated_at: datetime


# --- Push API ---
class PushRequest(BaseModel):
    title: str = ""
    content: str = Field(min_length=1)
    level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    format: Literal["text", "markdown"] = "markdown"
    tags: list[str] = Field(default_factory=list)
    url: str | None = None
    image_url: str | None = None
    channel_ids: list[int] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


# --- API Tokens ---
class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    expires_days: int | None = Field(default=None, ge=1, le=3650)


class TokenOut(BaseModel):
    id: int
    name: str
    token_prefix: str
    enabled: bool
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime


class TokenCreateResponse(TokenOut):
    token: str


# --- Admin Settings ---
class SystemSettingsUpdate(BaseModel):
    site_title: str | None = None
    global_proxy_url: str | None = None
    log_retention_days: int | None = Field(default=None, ge=1, le=3650)
    log_retention_max_count: int | None = Field(default=None, ge=100, le=500000)

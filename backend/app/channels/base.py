from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field


class NormalizedMessage(BaseModel):
    title: str = ""
    content: str
    level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    format: Literal["text", "markdown"] = "markdown"
    tags: list[str] = Field(default_factory=list)
    url: str | None = None
    image_url: str | None = None
    source_name: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    extra: dict[str, Any] = Field(default_factory=dict)

    def render_plain_text(self) -> str:
        parts: list[str] = []
        if self.title:
            parts.append(self.title)
        parts.append(self.content)
        if self.url:
            parts.append(f"链接: {self.url}")
        return "\n".join(parts)

    def render_markdown(self) -> str:
        parts: list[str] = []
        if self.title:
            parts.append(f"### {self.title}")
        parts.append(self.content)
        if self.image_url:
            parts.append(f"![image]({self.image_url})")
        if self.url:
            parts.append(f"[查看详情]({self.url})")
        return "\n\n".join(parts)


class SendResult(BaseModel):
    success: bool
    status_code: int | None = None
    response_body: str | None = None
    error_message: str | None = None
    retryable: bool = True
    request_summary: dict[str, Any] = Field(default_factory=dict)


class FieldSpec(BaseModel):
    name: str
    label: str
    type: Literal["text", "password", "textarea", "number", "boolean", "select"] = "text"
    required: bool = False
    secret: bool = False
    default: Any = None
    placeholder: str = ""
    help_text: str = ""
    options: list[dict[str, str]] = Field(default_factory=list)


class ChannelTypeMeta(BaseModel):
    type: str
    display_name: str
    category: Literal["domestic", "international", "generic"]
    description: str
    supports_custom_base_url: bool = False
    default_base_url: str | None = None
    fields: list[FieldSpec]


class BaseChannel(ABC):
    channel_type: str
    display_name: str
    category: Literal["domestic", "international", "generic"] = "domestic"
    description: str = ""
    supports_custom_base_url: bool = False
    default_base_url: str | None = None
    fields: list[FieldSpec] = []

    @property
    def secret_fields(self) -> set[str]:
        return {f.name for f in self.fields if f.secret}

    def get_meta(self) -> ChannelTypeMeta:
        return ChannelTypeMeta(
            type=self.channel_type,
            display_name=self.display_name,
            category=self.category,
            description=self.description,
            supports_custom_base_url=self.supports_custom_base_url,
            default_base_url=self.default_base_url,
            fields=self.fields,
        )

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        cleaned = dict(config)
        for field in self.fields:
            val = cleaned.get(field.name)
            if (val is None or val == "") and field.default is not None:
                cleaned[field.name] = field.default
                val = field.default
            if field.required and (val is None or str(val).strip() == ""):
                raise ValueError(f"渠道 [{self.display_name}] 缺少必填配置项：{field.label} ({field.name})")
        return cleaned

    @abstractmethod
    async def send(
        self,
        message: NormalizedMessage,
        config: dict[str, Any],
        http_client: httpx.AsyncClient,
        base_url: str | None = None,
    ) -> SendResult:
        raise NotImplementedError

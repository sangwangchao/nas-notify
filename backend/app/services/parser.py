from __future__ import annotations

import json
from typing import Any

from jinja2 import TemplateError
from jinja2.sandbox import SandboxedEnvironment
from jsonpath_ng import parse as jsonpath_parse

from app.channels.base import NormalizedMessage
from app.presets.webhook_presets import get_preset_by_type

VALID_LEVELS = {"debug", "info", "warning", "error", "critical"}
VALID_FORMATS = {"text", "markdown"}


def _filter_jsonpath(data: Any, expr: str, default: Any = "") -> Any:
    try:
        parsed = jsonpath_parse(expr)
        matches = parsed.find(data)
        if not matches:
            return default
        if len(matches) == 1:
            return matches[0].value
        return [m.value for m in matches]
    except Exception:
        return default


def _filter_fromjson(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except Exception:
        return {}


def _filter_truncate_text(value: Any, length: int = 300) -> str:
    text = str(value or "")
    if len(text) <= length:
        return text
    return text[:length] + "..."


def _create_jinja_env() -> SandboxedEnvironment:
    env = SandboxedEnvironment(autoescape=False)
    env.filters["jsonpath"] = _filter_jsonpath
    env.filters["fromjson"] = _filter_fromjson
    env.filters["truncate_text"] = _filter_truncate_text
    return env


_env = _create_jinja_env()


def _render_str(template_str: str | None, context: dict[str, Any]) -> str:
    if not template_str:
        return ""
    return _env.from_string(str(template_str)).render(**context).strip()


def _is_truthy_filter(rendered: str) -> bool:
    val = rendered.strip().lower()
    return val not in ("", "false", "0", "none", "null", "no")


def parse_webhook_payload(
    *,
    payload: Any,
    raw_body: str,
    headers: dict[str, str],
    query: dict[str, str],
    template_config: dict[str, Any] | None,
    preset_type: str = "generic_json",
    default_level: str = "info",
    default_tags: list[str] | None = None,
    source_name: str | None = None,
) -> tuple[NormalizedMessage | None, bool, str | None]:
    """
    Parse inbound payload using template_config (or fallback to preset).
    Returns: (message_or_none, filtered_out, error_message)
    """
    effective_tpl = dict(template_config or {})
    if not effective_tpl:
        preset = get_preset_by_type(preset_type) or get_preset_by_type("generic_json")
        if preset:
            effective_tpl = dict(preset["template"])

    normalized_headers = {k.lower(): v for k, v in (headers or {}).items()}
    ctx = {
        "payload": payload if payload is not None else {},
        "raw_body": raw_body or "",
        "headers": normalized_headers,
        "query": query or {},
        "default_level": default_level or "info",
    }

    try:
        filter_expr = (effective_tpl.get("filter_expr") or "").strip()
        if filter_expr:
            filter_val = _render_str(filter_expr, ctx)
            if not _is_truthy_filter(filter_val):
                return None, True, None

        title = _render_str(effective_tpl.get("title"), ctx)
        content = _render_str(effective_tpl.get("content"), ctx)
        if not content:
            content = raw_body or json.dumps(payload, ensure_ascii=False) if payload else "(空消息)"

        rendered_level = _render_str(effective_tpl.get("level"), ctx).lower()
        level = rendered_level if rendered_level in VALID_LEVELS else (default_level if default_level in VALID_LEVELS else "info")

        fmt = str(effective_tpl.get("format") or "markdown").lower()
        if fmt not in VALID_FORMATS:
            fmt = "markdown"

        tags: list[str] = list(default_tags or [])
        tpl_tags = effective_tpl.get("tags") or []
        if isinstance(tpl_tags, str):
            tpl_tags = [t.strip() for t in tpl_tags.split(",") if t.strip()]
        for raw_tag in tpl_tags:
            rendered_tag = _render_str(str(raw_tag), ctx)
            for piece in rendered_tag.split(","):
                piece = piece.strip()
                if piece and piece not in tags:
                    tags.append(piece)

        url = _render_str(effective_tpl.get("url"), ctx) or None
        image_url = _render_str(effective_tpl.get("image_url"), ctx) or None

        msg = NormalizedMessage(
            title=title[:250],
            content=content,
            level=level,  # type: ignore[arg-type]
            format=fmt,  # type: ignore[arg-type]
            tags=tags,
            url=url,
            image_url=image_url,
            source_name=source_name,
        )
        return msg, False, None
    except TemplateError as exc:
        return None, False, f"模板语法或渲染错误: {exc}"
    except Exception as exc:
        return None, False, f"消息解析异常: {exc}"

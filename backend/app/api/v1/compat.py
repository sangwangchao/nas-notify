from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels import NormalizedMessage
from app.core.database import get_db
from app.core.security import hash_token
from app.models.endpoint import InboundEndpoint
from app.models.message import Message
from app.models.rule import RoutingRule
from app.models.token import ApiToken
from app.models.user import User
from app.services.dispatcher import dispatch_target_groups
from app.services.router import TargetGroup, evaluate_routing_rules

router = APIRouter(prefix="/compat", tags=["compat-inbound"])


async def _resolve_compat_credential(
    credential: str | None,
    db: AsyncSession,
) -> tuple[int, InboundEndpoint | None]:
    """
    Resolve a third-party protocol token/key to (owner_id, endpoint_or_none).
    Priority:
      1. InboundEndpoint.endpoint_key (enabled endpoint, active owner) -> inherits endpoint routing/tags/level
      2. ApiToken (valid, enabled, non-expired, active owner) -> routes via user's general routing rules
    """
    raw = (credential or "").strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="缺少兼容接入凭证 (endpoint_key 或 API Token)")

    # 1. Try InboundEndpoint.endpoint_key
    ep_res = await db.execute(select(InboundEndpoint).where(InboundEndpoint.endpoint_key == raw))
    ep = ep_res.scalar_one_or_none()
    if ep is not None:
        if not ep.enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="该入站端点已被禁用")
        owner = await db.get(User, ep.owner_id)
        if not owner or not owner.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="端点所属用户不可用")
        return owner.id, ep

    # 2. Fallback to personal ApiToken
    tok_res = await db.execute(select(ApiToken).where(ApiToken.token_hash == hash_token(raw)))
    api_token = tok_res.scalar_one_or_none()
    if api_token is not None:
        if not api_token.enabled:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API Token 已被禁用")
        now = datetime.now(timezone.utc)
        if api_token.expires_at:
            exp = api_token.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API Token 已过期")
        owner = await db.get(User, api_token.owner_id)
        if not owner or not owner.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token 所属用户不可用")
        api_token.last_used_at = now
        await db.flush()
        return owner.id, None

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的接入凭证")


async def _parse_request_data(request: Request) -> tuple[dict[str, Any], str]:
    raw_bytes = await request.body()
    raw_body = raw_bytes.decode("utf-8", errors="replace")
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type or raw_body.strip().startswith("{"):
        try:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict):
                return parsed, raw_body
        except json.JSONDecodeError:
            pass

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            form = await request.form()
            return {k: str(v) for k, v in form.multi_items()}, raw_body
        except Exception:
            pass

    return dict(request.query_params), raw_body


async def _ingest_compat_message(
    *,
    owner_id: int,
    endpoint: InboundEndpoint | None,
    protocol: str,
    title: str,
    content: str,
    level: str | None = None,
    fmt: str = "markdown",
    tags: list[str] | None = None,
    url: str | None = None,
    image_url: str | None = None,
    raw_payload: Any = None,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
    sync: bool = False,
) -> tuple[Message, str, int]:
    default_level = endpoint.default_level if endpoint else "info"
    effective_level = (level or default_level or "info").lower()
    if effective_level not in {"debug", "info", "warning", "error", "critical"}:
        effective_level = "info"

    merged_tags: list[str] = []
    if endpoint:
        try:
            ep_tags = json.loads(endpoint.default_tags_json or "[]")
            if isinstance(ep_tags, list):
                merged_tags.extend(str(t).strip() for t in ep_tags if str(t).strip())
        except json.JSONDecodeError:
            pass
    for t in (tags or []):
        t_clean = str(t).strip()
        if t_clean and t_clean not in merged_tags:
            merged_tags.append(t_clean)
    if protocol not in merged_tags:
        merged_tags.append(protocol)

    clean_content = (content or "").strip() or (title or "").strip() or "(空消息)"
    clean_title = (title or "").strip()[:250]

    msg = NormalizedMessage(
        title=clean_title,
        content=clean_content,
        level=effective_level,  # type: ignore[arg-type]
        format="text" if fmt == "text" else "markdown",
        tags=merged_tags,
        url=url or None,
        image_url=image_url or None,
        source_name=endpoint.name if endpoint else f"compat:{protocol}",
        extra={"compat_protocol": protocol},
    )

    raw_json = (
        json.dumps(raw_payload, ensure_ascii=False)[:16000]
        if raw_payload is not None
        else json.dumps({"title": clean_title, "content": clean_content}, ensure_ascii=False)
    )

    msg_row = Message(
        owner_id=owner_id,
        source_type="compat",
        endpoint_id=endpoint.id if endpoint else None,
        raw_payload_json=raw_json,
        title=msg.title,
        content=msg.content,
        level=msg.level,
        format=msg.format,
        tags_json=json.dumps(msg.tags, ensure_ascii=False),
        url=msg.url,
        image_url=msg.image_url,
        extra_json=json.dumps({"compat_protocol": protocol}, ensure_ascii=False),
        status="pending",
    )
    db.add(msg_row)
    await db.commit()
    await db.refresh(msg_row)

    rules_res = await db.execute(select(RoutingRule).where(RoutingRule.owner_id == owner_id))
    matched = evaluate_routing_rules(
        list(rules_res.scalars().all()),
        message=msg,
        source_type="compat",
        endpoint_id=endpoint.id if endpoint else None,
    )
    target_groups: list[TargetGroup] = []
    for m in matched:
        target_groups.extend(m.target_groups)

    if sync:
        final_status = await dispatch_target_groups(
            message_id=msg_row.id,
            owner_id=owner_id,
            message=msg,
            target_groups=target_groups,
            db=db,
        )
        return msg_row, final_status, len(target_groups)

    background_tasks.add_task(
        dispatch_target_groups,
        message_id=msg_row.id,
        owner_id=owner_id,
        message=msg,
        target_groups=target_groups,
        db=None,
    )
    return msg_row, ("accepted" if target_groups else "no_route"), len(target_groups)


# ---------------------------------------------------------------------------
# 1. Gotify Compatible Endpoints
# ---------------------------------------------------------------------------
def _gotify_priority_to_level(priority: Any) -> str:
    try:
        p = int(priority)
    except (TypeError, ValueError):
        return "info"
    if p <= 3:
        return "debug"
    if p <= 5:
        return "info"
    if p <= 7:
        return "warning"
    if p <= 9:
        return "error"
    return "critical"


def _trace_headers(msg_row: Message, final_status: str) -> dict[str, str]:
    return {
        "X-Nas-Notify-Message-Id": str(msg_row.id),
        "X-Nas-Notify-Status": str(final_status),
    }


@router.get("/gotify/health")
async def compat_gotify_health():
    return {"health": "green", "database": "green"}


@router.get("/gotify/version")
async def compat_gotify_version():
    return {"version": "2.6.0", "commit": "nas-notify", "buildDate": "2026-01-01T00:00:00Z"}


@router.post("/gotify/message")
async def compat_gotify_message(
    request: Request,
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None),
    sync: bool = Query(default=False),
    x_gotify_key: str | None = Header(default=None, alias="X-Gotify-Key"),
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    cred = token or x_gotify_key
    if not cred and authorization:
        cred = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()

    owner_id, ep = await _resolve_compat_credential(cred, db)
    data, _raw = await _parse_request_data(request)

    title = str(data.get("title") or "Gotify 通知")
    message_text = str(data.get("message") or "")
    priority = data.get("priority", 5)
    level = _gotify_priority_to_level(priority) if "priority" in data else None

    url = None
    extras = data.get("extras")
    if isinstance(extras, dict):
        click_cfg = extras.get("client::notification", {}).get("click", {})
        if isinstance(click_cfg, dict) and click_cfg.get("url"):
            url = str(click_cfg["url"])

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="gotify",
        title=title,
        content=message_text,
        level=level,
        fmt="markdown",
        url=url,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )

    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={
            "id": msg_row.id,
            "appid": ep.id if ep else 1,
            "message": msg_row.content,
            "title": msg_row.title,
            "priority": int(priority) if str(priority).isdigit() else 5,
            "date": msg_row.created_at.isoformat() if msg_row.created_at else datetime.now(timezone.utc).isoformat(),
        },
    )


# ---------------------------------------------------------------------------
# 2. Bark Compatible Endpoints
# ---------------------------------------------------------------------------
def _bark_level_map(raw_level: str | None) -> str | None:
    if not raw_level:
        return None
    lv = raw_level.lower()
    if lv == "critical":
        return "critical"
    if lv in ("timesensitive", "time_sensitive"):
        return "warning"
    if lv == "passive":
        return "debug"
    return "info"


@router.post("/bark/push")
async def compat_bark_push(
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    data, _raw = await _parse_request_data(request)
    cred = str(data.get("device_key") or data.get("key") or request.query_params.get("device_key") or "")
    owner_id, ep = await _resolve_compat_credential(cred, db)

    title = str(data.get("title") or "")
    body = str(data.get("body") or data.get("content") or "")
    group = str(data.get("group") or "").strip()
    url = str(data.get("url") or "").strip() or None
    icon = str(data.get("icon") or "").strip() or None
    level = _bark_level_map(data.get("level"))

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="bark",
        title=title,
        content=body,
        level=level,
        tags=[group] if group else [],
        url=url,
        image_url=icon,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"code": 200, "message": "success", "timestamp": int(time.time())},
    )


@router.api_route("/bark/{device_key}/{title}/{body:path}", methods=["GET", "POST"])
async def compat_bark_title_body(
    device_key: str,
    title: str,
    body: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(device_key, db)
    q = dict(request.query_params)
    group = str(q.get("group") or "").strip()

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="bark",
        title=title,
        content=body,
        level=_bark_level_map(q.get("level")),
        tags=[group] if group else [],
        url=q.get("url") or None,
        image_url=q.get("icon") or None,
        raw_payload={"title": title, "body": body, "query": q},
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"code": 200, "message": "success", "timestamp": int(time.time())},
    )


@router.api_route("/bark/{device_key}/{body}", methods=["GET", "POST"])
async def compat_bark_body_only(
    device_key: str,
    body: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(device_key, db)
    q = dict(request.query_params)
    group = str(q.get("group") or "").strip()

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="bark",
        title=q.get("title") or "",
        content=body,
        level=_bark_level_map(q.get("level")),
        tags=[group] if group else [],
        url=q.get("url") or None,
        image_url=q.get("icon") or None,
        raw_payload={"body": body, "query": q},
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"code": 200, "message": "success", "timestamp": int(time.time())},
    )


# ---------------------------------------------------------------------------
# 3. ServerChan (Server酱) Compatible Endpoint
# ---------------------------------------------------------------------------
@router.api_route("/serverchan/{send_key}.send", methods=["GET", "POST"])
async def compat_serverchan(
    send_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(send_key, db)
    data, _raw = await _parse_request_data(request)
    # Merge query params as fallback (Server酱 supports both GET query & POST body)
    merged = {**dict(request.query_params), **data}

    title = str(merged.get("title") or merged.get("text") or "Server酱通知")
    desp = str(merged.get("desp") or merged.get("short") or merged.get("content") or title)

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="serverchan",
        title=title,
        content=desp,
        fmt="markdown",
        raw_payload=merged,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={
            "code": 0,
            "message": "",
            "data": {"pushid": str(msg_row.id), "readkey": "nas-notify", "error": "SUCCESS", "errno": 0},
        },
    )


# ---------------------------------------------------------------------------
# 4. DingTalk Robot Compatible Inbound Endpoint
# ---------------------------------------------------------------------------
@router.post("/dingtalk/robot/send")
async def compat_dingtalk_robot(
    request: Request,
    background_tasks: BackgroundTasks,
    access_token: str | None = Query(default=None),
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(access_token, db)
    data, raw_body = await _parse_request_data(request)
    msgtype = str(data.get("msgtype") or "text")

    title = ""
    content = ""
    url = None
    image_url = None

    if msgtype == "markdown" and isinstance(data.get("markdown"), dict):
        title = str(data["markdown"].get("title") or "")
        content = str(data["markdown"].get("text") or "")
    elif msgtype == "text" and isinstance(data.get("text"), dict):
        content = str(data["text"].get("content") or "")
    elif msgtype == "link" and isinstance(data.get("link"), dict):
        title = str(data["link"].get("title") or "")
        content = str(data["link"].get("text") or "")
        url = data["link"].get("messageUrl") or None
        image_url = data["link"].get("picUrl") or None
    elif msgtype == "actionCard" and isinstance(data.get("actionCard"), dict):
        title = str(data["actionCard"].get("title") or "")
        content = str(data["actionCard"].get("text") or "")
        url = data["actionCard"].get("singleURL") or None
    elif msgtype == "feedCard" and isinstance(data.get("feedCard"), dict):
        links = data["feedCard"].get("links") or []
        lines = [f"- [{lnk.get('title', '链接')}]({lnk.get('messageURL', '')})" for lnk in links if isinstance(lnk, dict)]
        title = "钉钉卡片消息"
        content = "\n".join(lines) or raw_body
    else:
        content = raw_body or json.dumps(data, ensure_ascii=False)

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="dingtalk",
        title=title or "钉钉协议消息",
        content=content,
        url=url,
        image_url=image_url,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"errcode": 0, "errmsg": "ok"},
    )


# ---------------------------------------------------------------------------
# 5. WeCom (企业微信) Robot Compatible Inbound Endpoint
# ---------------------------------------------------------------------------
@router.post("/wecom/cgi-bin/webhook/send")
async def compat_wecom_robot(
    request: Request,
    background_tasks: BackgroundTasks,
    key: str | None = Query(default=None),
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(key, db)
    data, raw_body = await _parse_request_data(request)
    msgtype = str(data.get("msgtype") or "text")

    title = ""
    content = ""
    url = None
    image_url = None

    if msgtype == "markdown" and isinstance(data.get("markdown"), dict):
        content = str(data["markdown"].get("content") or "")
    elif msgtype == "text" and isinstance(data.get("text"), dict):
        content = str(data["text"].get("content") or "")
    elif msgtype == "news" and isinstance(data.get("news"), dict):
        articles = data["news"].get("articles") or []
        if articles and isinstance(articles[0], dict):
            title = str(articles[0].get("title") or "")
            content = str(articles[0].get("description") or "")
            url = articles[0].get("url") or None
            image_url = articles[0].get("picurl") or None
        if len(articles) > 1:
            extra_lines = [f"- [{a.get('title', '')}]({a.get('url', '')})" for a in articles[1:] if isinstance(a, dict)]
            content = f"{content}\n" + "\n".join(extra_lines)
    elif msgtype == "template_card" and isinstance(data.get("template_card"), dict):
        card = data["template_card"]
        main_title = card.get("main_title") or {}
        title = str(main_title.get("title") or "企业微信卡片")
        content = str(card.get("sub_title_text") or main_title.get("desc") or json.dumps(card, ensure_ascii=False))
    else:
        content = raw_body or json.dumps(data, ensure_ascii=False)

    if not title and content:
        first_line = content.splitlines()[0].lstrip("#").strip()
        title = first_line[:80] if first_line else "企业微信协议消息"

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="wecom",
        title=title or "企业微信协议消息",
        content=content,
        url=url,
        image_url=image_url,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"errcode": 0, "errmsg": "ok"},
    )


# ---------------------------------------------------------------------------
# 6. Feishu (飞书) Robot Compatible Inbound Endpoint
# ---------------------------------------------------------------------------
def _extract_feishu_post_text(post_obj: dict[str, Any]) -> tuple[str, str]:
    lang_body = post_obj.get("zh_cn") or post_obj.get("en_us") or next(iter(post_obj.values()), {})
    if not isinstance(lang_body, dict):
        return "", ""
    title = str(lang_body.get("title") or "")
    lines: list[str] = []
    for paragraph in lang_body.get("content") or []:
        if not isinstance(paragraph, list):
            continue
        segs = []
        for elem in paragraph:
            if not isinstance(elem, dict):
                continue
            if elem.get("tag") == "a":
                segs.append(f"[{elem.get('text', '')}]({elem.get('href', '')})")
            elif elem.get("text"):
                segs.append(str(elem["text"]))
        if segs:
            lines.append("".join(segs))
    return title, "\n".join(lines)


@router.post("/feishu/open-apis/bot/v2/hook/{hook_key}")
async def compat_feishu_robot(
    hook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    owner_id, ep = await _resolve_compat_credential(hook_key, db)
    data, raw_body = await _parse_request_data(request)
    msg_type = str(data.get("msg_type") or "text")

    title = ""
    content = ""

    if msg_type == "text" and isinstance(data.get("content"), dict):
        content = str(data["content"].get("text") or "")
    elif msg_type == "post" and isinstance(data.get("content"), dict):
        post = data["content"].get("post")
        if isinstance(post, dict):
            title, content = _extract_feishu_post_text(post)
    elif msg_type == "interactive" and isinstance(data.get("card"), dict):
        card = data["card"]
        header = card.get("header") or {}
        header_title = header.get("title")
        if isinstance(header_title, dict):
            title = str(header_title.get("content") or "")
        elif isinstance(header_title, str):
            title = header_title
        parts: list[str] = []
        for el in card.get("elements") or []:
            if not isinstance(el, dict):
                continue
            if el.get("tag") == "markdown" and el.get("content"):
                parts.append(str(el["content"]))
            elif el.get("tag") == "div" and isinstance(el.get("text"), dict):
                parts.append(str(el["text"].get("content") or ""))
        content = "\n\n".join(parts) or json.dumps(card, ensure_ascii=False)
    else:
        content = raw_body or json.dumps(data, ensure_ascii=False)

    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="feishu",
        title=title or "飞书协议消息",
        content=content,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return JSONResponse(
        status_code=200,
        headers=_trace_headers(msg_row, final_status),
        content={"code": 0, "msg": "success", "StatusCode": 0, "StatusMessage": "success"},
    )


# ---------------------------------------------------------------------------
# 7. Discord Webhook Compatible Inbound Endpoint
# ---------------------------------------------------------------------------
async def _handle_discord_compat(
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    wait: bool,
    sync: bool,
    db: AsyncSession,
):
    owner_id, ep = await _resolve_compat_credential(webhook_key, db)
    data, raw_body = await _parse_request_data(request)

    title = ""
    parts: list[str] = []
    url = None
    image_url = None
    level = None

    if data.get("content"):
        parts.append(str(data["content"]))

    embeds = data.get("embeds")
    if isinstance(embeds, list) and embeds:
        first = embeds[0] if isinstance(embeds[0], dict) else {}
        title = str(first.get("title") or "")
        url = first.get("url") or None
        if isinstance(first.get("image"), dict):
            image_url = first["image"].get("url") or None
        color = first.get("color")
        if isinstance(color, int):
            if color in (0xEF4444, 0xFF0000, 0xE74C3C, 0xDC2626):
                level = "error"
            elif color in (0xF59E0B, 0xFFA500, 0xF1C40F):
                level = "warning"
        for emb in embeds:
            if not isinstance(emb, dict):
                continue
            seg = []
            if emb.get("title") and emb is not first:
                seg.append(f"**{emb['title']}**")
            if emb.get("description"):
                seg.append(str(emb["description"]))
            for field in emb.get("fields") or []:
                if isinstance(field, dict):
                    seg.append(f"**{field.get('name', '')}**: {field.get('value', '')}")
            if seg:
                parts.append("\n".join(seg))

    content = "\n\n".join(parts) or raw_body or "(空消息)"
    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="discord",
        title=title or str(data.get("username") or "Discord 协议消息"),
        content=content,
        level=level,
        url=url,
        image_url=image_url,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    hdrs = _trace_headers(msg_row, final_status)
    if wait or sync:
        return JSONResponse(status_code=200, headers=hdrs, content={"id": str(msg_row.id), "content": msg_row.content})
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=hdrs)


@router.post("/discord/api/webhooks/{webhook_id}/{webhook_key}")
async def compat_discord_two_segment(
    webhook_id: str,
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    wait: bool = Query(default=False),
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_discord_compat(webhook_key, request, background_tasks, wait, sync, db)


@router.post("/discord/api/webhooks/{webhook_key}")
async def compat_discord_single_segment(
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    wait: bool = Query(default=False),
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_discord_compat(webhook_key, request, background_tasks, wait, sync, db)


# ---------------------------------------------------------------------------
# 8. Slack Incoming Webhook Compatible Inbound Endpoint
# ---------------------------------------------------------------------------
async def _handle_slack_compat(
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool,
    db: AsyncSession,
):
    owner_id, ep = await _resolve_compat_credential(webhook_key, db)
    data, raw_body = await _parse_request_data(request)

    # Slack legacy form encoding puts JSON inside 'payload' field
    if isinstance(data.get("payload"), str):
        try:
            nested = json.loads(data["payload"])
            if isinstance(nested, dict):
                data = nested
        except json.JSONDecodeError:
            pass

    title = ""
    parts: list[str] = []
    if data.get("text"):
        parts.append(str(data["text"]))

    for blk in data.get("blocks") or []:
        if not isinstance(blk, dict):
            continue
        txt = blk.get("text")
        if isinstance(txt, dict) and txt.get("text"):
            if blk.get("type") == "header" and not title:
                title = str(txt["text"])
            else:
                parts.append(str(txt["text"]))

    for att in data.get("attachments") or []:
        if not isinstance(att, dict):
            continue
        if att.get("title") and not title:
            title = str(att["title"])
        if att.get("text"):
            parts.append(str(att["text"]))
        elif att.get("fallback") and not parts:
            parts.append(str(att["fallback"]))

    content = "\n\n".join(parts) or raw_body or "(空消息)"
    msg_row, final_status, _cnt = await _ingest_compat_message(
        owner_id=owner_id,
        endpoint=ep,
        protocol="slack",
        title=title or "Slack 协议消息",
        content=content,
        raw_payload=data,
        db=db,
        background_tasks=background_tasks,
        sync=sync,
    )
    return PlainTextResponse("ok", status_code=200, headers=_trace_headers(msg_row, final_status))


@router.post("/slack/services/{part1}/{part2}/{webhook_key}")
async def compat_slack_three_segment(
    part1: str,
    part2: str,
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_slack_compat(webhook_key, request, background_tasks, sync, db)


@router.post("/slack/services/{webhook_key}")
async def compat_slack_single_segment(
    webhook_key: str,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
):
    return await _handle_slack_compat(webhook_key, request, background_tasks, sync, db)

from __future__ import annotations

from typing import Any

WEBHOOK_PRESETS: list[dict[str, Any]] = [
    {
        "type": "generic_json",
        "name": "通用 JSON Webhook",
        "description": "自动适配常见 JSON 字段（title/subject、content/message/text、level/severity、tags、url）",
        "template": {
            "filter_expr": "",
            "title": "{{ payload.title or payload.subject or payload.name or 'NAS 通知' }}",
            "content": "{{ payload.content or payload.message or payload.text or payload.body or (payload | tojson) }}",
            "level": "{{ (payload.level or payload.severity or default_level) | lower }}",
            "format": "markdown",
            "tags": ["{{ payload.tag or '' }}"],
            "url": "{{ payload.url or payload.link or '' }}",
            "image_url": "{{ payload.image_url or payload.image or '' }}",
        },
        "sample_payload": {
            "title": "NAS 磁盘空间告警",
            "content": "存储池 1 剩余空间不足 10%，请及时清理。",
            "level": "warning",
            "tag": "disk",
            "url": "https://nas.local:5001",
        },
    },
    {
        "type": "synology_dsm",
        "name": "群晖 DSM Webhook",
        "description": "适配群晖 DSM 通知设置中的自定义 Webhook（表单或 JSON 文本参数）",
        "template": {
            "filter_expr": "",
            "title": "[群晖 DSM] {{ payload.title or query.title or '系统事件通知' }}",
            "content": "{{ payload.text or payload.message or query.text or raw_body }}",
            "level": "{{ 'error' if ('失败' in (raw_body or '') or '异常' in (raw_body or '') or 'fail' in (raw_body | lower)) else 'info' }}",
            "format": "markdown",
            "tags": ["synology", "dsm"],
            "url": "{{ payload.url or '' }}",
            "image_url": "",
        },
        "sample_payload": {
            "title": "UPS 切换至电池供电",
            "text": "DiskStation 检测到市电中断，已切换至 UPS 电池模式，预计剩余供电 25 分钟。",
        },
    },
    {
        "type": "emby_jellyfin",
        "name": "Emby / Jellyfin 媒体通知",
        "description": "适配 Emby / Jellyfin Webhook 插件事件（新片入库、用户登录、播放开始），自动过滤高频进度事件",
        "template": {
            "filter_expr": "{{ (payload.Event or payload.NotificationType or '') not in ['playback.progress', 'PlaybackProgress'] }}",
            "title": "[媒体库] {{ payload.Title or payload.Name or payload.Event or payload.NotificationType or '媒体事件' }}",
            "content": "**事件**: {{ payload.Event or payload.NotificationType or 'unknown' }}\n{% if payload.User %}**用户**: {{ payload.User.Name }}\n{% endif %}{% if payload.Item %}**条目**: {{ payload.Item.Name }}{% if payload.Item.ProductionYear %} ({{ payload.Item.ProductionYear }}){% endif %}\n{% endif %}{% if payload.Description %}{{ payload.Description }}{% elif payload.Overview %}{{ payload.Overview | truncate_text(200) }}{% endif %}",
            "level": "info",
            "format": "markdown",
            "tags": ["media", "{{ (payload.Server.Name if payload.Server else 'emby') | lower }}"],
            "url": "{{ payload.Item.Url if payload.Item and payload.Item.Url else '' }}",
            "image_url": "{{ payload.Item.ImageUrl if payload.Item and payload.Item.ImageUrl else '' }}",
        },
        "sample_payload": {
            "Event": "library.new",
            "Title": "新影片入库：星际穿越",
            "Description": "电影《星际穿越 (2014)》4K HDR 已添加到电影库。",
            "Server": {"Name": "MyEmby"},
            "Item": {"Name": "星际穿越", "ProductionYear": 2014},
        },
    },
    {
        "type": "uptime_kuma",
        "name": "Uptime Kuma 监控告警",
        "description": "适配 Uptime Kuma Webhook 回调，自动区分服务宕机（error）与恢复（info）",
        "template": {
            "filter_expr": "",
            "title": "[Uptime Kuma] {{ payload.monitor.name if payload.monitor else '监控项' }} - {{ '已恢复' if payload.heartbeat and payload.heartbeat.status == 1 else '服务异常' }}",
            "content": "**状态**: {{ 'UP (正常)' if payload.heartbeat and payload.heartbeat.status == 1 else 'DOWN (故障)' }}\n**消息**: {{ payload.msg or (payload.heartbeat.msg if payload.heartbeat else '') }}\n{% if payload.monitor and payload.monitor.url %}**目标**: {{ payload.monitor.url }}{% endif %}",
            "level": "{{ 'info' if payload.heartbeat and payload.heartbeat.status == 1 else 'error' }}",
            "format": "markdown",
            "tags": ["uptime-kuma", "monitor"],
            "url": "{{ payload.monitor.url if payload.monitor and payload.monitor.url else '' }}",
            "image_url": "",
        },
        "sample_payload": {
            "heartbeat": {"status": 0, "msg": "connect ECONNREFUSED 192.168.1.10:8096"},
            "monitor": {"name": "Jellyfin 内网服务", "url": "http://192.168.1.10:8096"},
            "msg": "[Jellyfin 内网服务] [DOWN] connect ECONNREFUSED",
        },
    },
    {
        "type": "alertmanager",
        "name": "Prometheus Alertmanager",
        "description": "适配 Prometheus Alertmanager Webhook，批量汇总 Firing / Resolved 告警条目",
        "template": {
            "filter_expr": "",
            "title": "[Alertmanager][{{ (payload.status or 'firing') | upper }}] {{ payload.commonLabels.alertname if payload.commonLabels else '告警通知' }}",
            "content": "**状态**: {{ payload.status or 'firing' }}（共 {{ (payload.alerts or []) | length }} 条）\n{% for a in (payload.alerts or [])[:5] %}- **{{ a.labels.alertname or 'Alert' }}** ({{ a.labels.instance or '-' }}): {{ a.annotations.summary or a.annotations.description or a.status }}\n{% endfor %}",
            "level": "{{ 'info' if payload.status == 'resolved' else (payload.commonLabels.severity if payload.commonLabels and payload.commonLabels.severity in ['warning','error','critical'] else 'error') }}",
            "format": "markdown",
            "tags": ["prometheus", "alertmanager"],
            "url": "{{ payload.externalURL or '' }}",
            "image_url": "",
        },
        "sample_payload": {
            "status": "firing",
            "commonLabels": {"alertname": "HighDiskUsage", "severity": "critical"},
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "HighDiskUsage", "instance": "nas-node:9100"},
                    "annotations": {"summary": "/volume1 使用率达到 94%"},
                }
            ],
            "externalURL": "http://nas.local:9093",
        },
    },
    {
        "type": "watchtower",
        "name": "Watchtower 容器更新",
        "description": "适配 Watchtower 容器自动更新通知",
        "template": {
            "filter_expr": "",
            "title": "[Watchtower] {{ payload.title or 'Docker 容器更新摘要' }}",
            "content": "{{ payload.message or payload.text or raw_body }}",
            "level": "info",
            "format": "markdown",
            "tags": ["docker", "watchtower"],
            "url": "",
            "image_url": "",
        },
        "sample_payload": {
            "title": "Watchtower updates on nas-main",
            "message": "Found new jellyfin/jellyfin:latest image; Updated /jellyfin successfully.",
        },
    },
    {
        "type": "github_gitea",
        "name": "GitHub / Gitea 仓库事件",
        "description": "适配 GitHub 与自建 Gitea 的 Push、Release、Issue 事件推送",
        "template": {
            "filter_expr": "",
            "title": "[Git] {{ payload.repository.full_name if payload.repository else '仓库事件' }} - {{ headers['x-github-event'] or headers['x-gitea-event'] or 'event' }}",
            "content": "{% if payload.release %}**发布版本**: {{ payload.release.tag_name }} ({{ payload.release.name }})\n{{ payload.release.body | truncate_text(300) }}{% elif payload.issue %}**Issue #{{ payload.issue.number }}**: {{ payload.issue.title }}\n动作: {{ payload.action }}{% elif payload.commits %}**推送分支**: {{ payload.ref }}\n**提交数**: {{ payload.commits | length }}\n{% for c in payload.commits[:5] %}- {{ c.message.splitlines()[0] }} ({{ c.author.name if c.author else '' }})\n{% endfor %}{% else %}{{ payload | tojson | truncate_text(500) }}{% endif %}",
            "level": "info",
            "format": "markdown",
            "tags": ["git", "{{ headers['x-github-event'] or headers['x-gitea-event'] or 'webhook' }}"],
            "url": "{{ (payload.release.html_url if payload.release else '') or (payload.issue.html_url if payload.issue else '') or (payload.compare or '') or (payload.repository.html_url if payload.repository else '') }}",
            "image_url": "",
        },
        "sample_payload": {
            "ref": "refs/heads/main",
            "repository": {"full_name": "admin/nas-scripts", "html_url": "https://git.local/admin/nas-scripts"},
            "commits": [{"message": "feat: add nightly zfs snapshot script", "author": {"name": "admin"}}],
        },
    },
]


def get_preset_by_type(preset_type: str) -> dict[str, Any] | None:
    for item in WEBHOOK_PRESETS:
        if item["type"] == preset_type:
            return item
    return None

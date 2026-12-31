from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.channels.base import NormalizedMessage
from app.models.rule import RoutingRule


@dataclass
class TargetGroup:
    rule_id: int
    rule_name: str
    primary_channel_id: int
    fallback_channel_ids: list[int] = field(default_factory=list)
    max_retries: int = 3


@dataclass
class MatchedRuleResult:
    rule_id: int
    rule_name: str
    priority: int
    stop_on_match: bool
    target_groups: list[TargetGroup]


def _safe_json_load(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def rule_matches(
    conditions: dict[str, Any],
    *,
    message: NormalizedMessage,
    source_type: str,
    endpoint_id: int | None,
) -> bool:
    if not conditions:
        return True

    source_types = conditions.get("source_types") or []
    if source_types and source_type not in source_types:
        return False

    endpoint_ids = conditions.get("endpoint_ids") or []
    if endpoint_ids:
        int_ids = {int(x) for x in endpoint_ids if str(x).isdigit()}
        if endpoint_id is None or endpoint_id not in int_ids:
            return False

    levels = conditions.get("levels") or []
    if levels:
        lower_levels = {str(lv).lower() for lv in levels}
        if message.level.lower() not in lower_levels:
            return False

    msg_tags = {t.lower() for t in message.tags}

    tags_any = conditions.get("tags_any") or []
    if tags_any:
        want_any = {str(t).lower() for t in tags_any if str(t).strip()}
        if want_any and not (msg_tags & want_any):
            return False

    tags_all = conditions.get("tags_all") or []
    if tags_all:
        want_all = {str(t).lower() for t in tags_all if str(t).strip()}
        if want_all and not want_all.issubset(msg_tags):
            return False

    keyword_regex = (conditions.get("keyword_regex") or "").strip()
    if keyword_regex:
        haystack = f"{message.title}\n{message.content}"
        try:
            if not re.search(keyword_regex, haystack, re.IGNORECASE):
                return False
        except re.error:
            if keyword_regex.lower() not in haystack.lower():
                return False

    return True


def evaluate_routing_rules(
    rules: list[RoutingRule],
    *,
    message: NormalizedMessage,
    source_type: str,
    endpoint_id: int | None,
) -> list[MatchedRuleResult]:
    ordered = sorted((r for r in rules if r.enabled), key=lambda r: (r.priority, r.id))
    matched: list[MatchedRuleResult] = []

    for rule in ordered:
        conditions = _safe_json_load(rule.match_conditions_json, {})
        if not isinstance(conditions, dict):
            conditions = {}

        if not rule_matches(
            conditions,
            message=message,
            source_type=source_type,
            endpoint_id=endpoint_id,
        ):
            continue

        raw_targets = _safe_json_load(rule.targets_json, [])
        groups: list[TargetGroup] = []
        if isinstance(raw_targets, list):
            for item in raw_targets:
                if not isinstance(item, dict):
                    continue
                primary_id = item.get("primary_channel_id")
                if not primary_id:
                    continue
                fallbacks = [
                    int(fid)
                    for fid in (item.get("fallback_channel_ids") or [])
                    if str(fid).isdigit() and int(fid) != int(primary_id)
                ]
                retries = max(1, min(int(item.get("max_retries", 3)), 5))
                groups.append(
                    TargetGroup(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        primary_channel_id=int(primary_id),
                        fallback_channel_ids=fallbacks,
                        max_retries=retries,
                    )
                )

        if groups:
            matched.append(
                MatchedRuleResult(
                    rule_id=rule.id,
                    rule_name=rule.name,
                    priority=rule.priority,
                    stop_on_match=rule.stop_on_match,
                    target_groups=groups,
                )
            )
            if rule.stop_on_match:
                break

    return matched

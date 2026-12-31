from __future__ import annotations

import json

from app.channels import NormalizedMessage
from app.models.rule import RoutingRule
from app.presets import WEBHOOK_PRESETS
from app.services.parser import parse_webhook_payload
from app.services.router import evaluate_routing_rules


def test_all_webhook_presets_parse_their_samples():
    for preset in WEBHOOK_PRESETS:
        sample = preset["sample_payload"]
        msg, filtered, err = parse_webhook_payload(
            payload=sample,
            raw_body=json.dumps(sample, ensure_ascii=False),
            headers={"x-github-event": "push"},
            query={},
            template_config=preset["template"],
            preset_type=preset["type"],
            default_level="info",
            default_tags=[],
        )
        assert err is None, f"Preset {preset['type']} failed: {err}"
        assert filtered is False
        assert msg is not None
        assert msg.title
        assert msg.content


def test_emby_preset_filters_playback_progress():
    msg, filtered, err = parse_webhook_payload(
        payload={"Event": "playback.progress", "Title": "Progress"},
        raw_body="{}",
        headers={},
        query={},
        template_config=None,
        preset_type="emby_jellyfin",
    )
    assert err is None
    assert filtered is True
    assert msg is None


def test_jsonpath_filter_in_custom_template():
    payload = {"nested": {"items": [{"name": "pool1", "usage": 95}]}}
    tpl = {
        "title": "磁盘 {{ payload | jsonpath('$.nested.items[0].name') }} 告警",
        "content": "使用率 {{ payload | jsonpath('$.nested.items[0].usage') }}%",
        "level": "critical",
    }
    msg, filtered, err = parse_webhook_payload(
        payload=payload,
        raw_body="",
        headers={},
        query={},
        template_config=tpl,
    )
    assert err is None
    assert filtered is False
    assert msg is not None
    assert msg.title == "磁盘 pool1 告警"
    assert msg.content == "使用率 95%"
    assert msg.level == "critical"


def test_routing_rules_priority_and_stop_on_match():
    r1 = RoutingRule(
        id=1,
        owner_id=1,
        name="紧急告警优先",
        priority=10,
        enabled=True,
        stop_on_match=True,
        match_conditions_json=json.dumps({"levels": ["error", "critical"], "keyword_regex": "RAID|磁盘"}),
        targets_json=json.dumps([{"primary_channel_id": 10, "fallback_channel_ids": [11], "max_retries": 3}]),
    )
    r2 = RoutingRule(
        id=2,
        owner_id=1,
        name="兜底所有消息",
        priority=100,
        enabled=True,
        stop_on_match=False,
        match_conditions_json="{}",
        targets_json=json.dumps([{"primary_channel_id": 20, "fallback_channel_ids": [], "max_retries": 2}]),
    )

    critical_msg = NormalizedMessage(title="RAID 降级", content="磁盘 2 异常", level="critical", tags=["disk"])
    matched = evaluate_routing_rules([r2, r1], message=critical_msg, source_type="webhook", endpoint_id=1)
    assert len(matched) == 1
    assert matched[0].rule_id == 1
    assert matched[0].target_groups[0].fallback_channel_ids == [11]

    info_msg = NormalizedMessage(title="定时备份完成", content="一切正常", level="info")
    matched2 = evaluate_routing_rules([r2, r1], message=info_msg, source_type="api", endpoint_id=None)
    assert len(matched2) == 1
    assert matched2[0].rule_id == 2

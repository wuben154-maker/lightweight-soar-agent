"""降噪模块单元测试。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.denoise.decision import DecisionEngine
from app.denoise.engine import DenoiseEngine
from app.denoise.metrics_recorder import MetricsRecorder
from app.denoise._tmp_schemas import (
    ActionType,
    AssetImportance,
    NormalizedAlert,
    Severity,
)
from app.denoise.rule_loader import RuleLoader
from app.denoise.rules.base import RuleContext
from app.denoise.rules.dedup import DeduplicationRule, compute_dedupe_key
from app.denoise.rules.noise import NoiseSuppressionRule
from app.denoise.rules.severity_recalc import SeverityRecalcRule
from app.denoise.rules.whitelist import WhitelistRule


RULES_YAML = Path(__file__).resolve().parents[2] / "app" / "denoise" / "baseline_rules.yaml"


def _alert(**overrides) -> NormalizedAlert:
    """构造默认告警。"""
    base = dict(
        alert_id="a1",
        trace_id="t1",
        source_type="EDR",
        occurred_at=datetime(2026, 4, 24, 10, 0, 0),
        hostname="srv-web-01",
        username="alice",
        src_ip="10.20.30.40",
        dst_ip="10.20.30.50",
        dst_domain="",
        process_name="",
        threat_category="exploit",
        rule_name="EDR_Exploit_Demo",
        severity=Severity.MEDIUM,
        confidence=0.7,
        asset_importance=AssetImportance.MEDIUM,
        attack_stage="exploitation",
    )
    base.update(overrides)
    return NormalizedAlert(**base)


def _ctx(now: datetime | None = None) -> RuleContext:
    return RuleContext(now=now or datetime(2026, 4, 24, 10, 0, 0), state={})


def test_whitelist_scanner_ip_suppresses() -> None:
    rule = WhitelistRule(
        rule_id="R001",
        name="扫描器",
        params={"scanner_ips": ["10.0.100.0/24"]},
    )
    outcome = rule.apply(_alert(src_ip="10.0.100.55"), _ctx())
    assert outcome.suppress is True
    assert outcome.hits
    assert "扫描器" in outcome.hits[0].reason or "scanner" in outcome.hits[0].reason.lower()


def test_whitelist_hostname_keyword() -> None:
    rule = WhitelistRule(
        rule_id="R007",
        name="测试环境",
        params={"hostname_keywords": ["test"]},
    )
    assert rule.apply(_alert(hostname="web-test-01"), _ctx()).suppress is True
    assert rule.apply(_alert(hostname="web-prod-01"), _ctx()).suppress is False


def test_dedup_within_window() -> None:
    rule = DeduplicationRule(rule_id="R004", name="5分钟去重", params={"window_minutes": 5})
    ctx = _ctx()
    a1 = _alert(alert_id="a1", occurred_at=datetime(2026, 4, 24, 10, 0, 0))
    a2 = _alert(alert_id="a2", occurred_at=datetime(2026, 4, 24, 10, 0, 30))
    assert rule.apply(a1, ctx).is_duplicate is False
    second = rule.apply(a2, ctx)
    assert second.is_duplicate is True
    assert second.suppress is True


def test_dedup_different_windows() -> None:
    rule = DeduplicationRule(rule_id="R004", name="dedup", params={"window_minutes": 5})
    ctx = _ctx()
    a1 = _alert(occurred_at=datetime(2026, 4, 24, 10, 0, 0))
    a2 = _alert(occurred_at=datetime(2026, 4, 24, 10, 6, 0))
    rule.apply(a1, ctx)
    out = rule.apply(a2, ctx)
    assert out.is_duplicate is False


def test_dedupe_key_stable() -> None:
    a = _alert()
    assert compute_dedupe_key(a) == compute_dedupe_key(a)


def test_noise_low_confidence() -> None:
    rule = NoiseSuppressionRule(
        rule_id="R006",
        name="低置信度",
        params={"mode": "low_confidence", "confidence_below": 0.3},
    )
    assert rule.apply(_alert(confidence=0.1), _ctx()).suppress is True
    assert rule.apply(_alert(confidence=0.5), _ctx()).suppress is False


def test_severity_recalc_critical_asset_upgrades() -> None:
    rule = SeverityRecalcRule(
        rule_id="R010",
        name="核心资产升级",
        params={"mode": "asset_upgrade", "delta": 1, "target_asset": ["Critical"]},
    )
    out = rule.apply(
        _alert(severity=Severity.HIGH, asset_importance=AssetImportance.CRITICAL),
        _ctx(),
    )
    assert out.severity_override == Severity.CRITICAL


def test_severity_recalc_off_hours_downgrade() -> None:
    rule = SeverityRecalcRule(
        rule_id="R009",
        name="非工作时段降级",
        params={"mode": "off_hours_downgrade", "delta": 1},
    )
    alert = _alert(
        occurred_at=datetime(2026, 4, 24, 23, 0, 0),
        severity=Severity.MEDIUM,
        asset_importance=AssetImportance.LOW,
    )
    ctx = _ctx()
    out = rule.apply(alert, ctx)
    assert out.severity_override == Severity.LOW


def test_rule_loader_loads_twenty_plus_baseline_rules() -> None:
    loader = RuleLoader(RULES_YAML)
    snap = loader.load()
    assert len(snap.rules) >= 20
    types = {r.rule_type for r in snap.rules}
    assert {"whitelist", "dedup", "aggregation", "noise", "severity_recalc"} <= types


def test_rule_loader_export_roundtrip(tmp_path: Path) -> None:
    loader = RuleLoader(RULES_YAML)
    snap = loader.load()
    dst = tmp_path / "dump.yaml"
    RuleLoader.export(snap, dst)
    snap2 = RuleLoader(dst).load()
    assert len(snap2.rules) == len(snap.rules)


def test_engine_pipeline_suppressed_by_whitelist() -> None:
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    alert = _alert(src_ip="10.0.100.5")
    result = engine.process(alert)
    assert result.action == ActionType.SUPPRESSED
    assert any(h.rule_type == "whitelist" for h in result.matched_rules)


def test_engine_auto_remediation_low_severity() -> None:
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    alert = _alert(
        alert_id="low-1",
        severity=Severity.LOW,
        confidence=0.9,
        asset_importance=AssetImportance.LOW,
        occurred_at=datetime(2026, 4, 24, 12, 30, 0),
        src_ip="172.16.1.1",
        rule_name="some_custom_rule",
        threat_category="misc",
    )
    result = engine.process(alert)
    assert result.action == ActionType.AUTO_REMEDIATED
    assert result.confidence_score >= 0.8


def test_engine_escalated_for_critical() -> None:
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    alert = _alert(
        alert_id="crit-1",
        severity=Severity.CRITICAL,
        asset_importance=AssetImportance.HIGH,
        src_ip="172.16.2.2",
        rule_name="custom_rule_crit",
        threat_category="exploit",
    )
    result = engine.process(alert)
    assert result.action == ActionType.ESCALATED
    assert result.severity_after == Severity.CRITICAL


def test_engine_pipeline_p95_under_200ms() -> None:
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    durations: list[float] = []
    for i in range(50):
        alert = _alert(
            alert_id=f"perf-{i}",
            src_ip=f"192.168.10.{i}",
            occurred_at=datetime(2026, 4, 24, 10, 0, 0) + timedelta(seconds=i),
            rule_name=f"rule_{i}",
        )
        r = engine.process(alert)
        durations.append(r.processing_ms)
    durations.sort()
    p95 = durations[int(0.95 * len(durations)) - 1]
    assert p95 < 200.0


def test_metrics_recorder_tracks_hits_and_fp() -> None:
    rec = MetricsRecorder()
    rec.record_hit("R001", "白名单", 1.0)
    rec.record_hit("R001", "白名单", 1.0)
    rec.record_false_positive("R001")
    snap = rec.snapshot()[0]
    assert snap["hit_count"] == 2
    assert snap["false_positive_count"] == 1
    assert snap["false_positive_rate"] == 0.5


def test_decision_queued_for_medium() -> None:
    engine = DecisionEngine()
    d = engine.decide(
        alert=_alert(),
        severity_after=Severity.MEDIUM,
        confidence_score=0.8,
        is_suppressed=False,
        ctx=_ctx(),
    )
    assert d.action == ActionType.QUEUED


def test_duplicate_action_is_suppressed() -> None:
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    a1 = _alert(alert_id="dup1", src_ip="172.16.50.1", rule_name="Z", threat_category="X")
    a2 = _alert(
        alert_id="dup2",
        src_ip="172.16.50.1",
        rule_name="Z",
        threat_category="X",
        occurred_at=a1.occurred_at + timedelta(seconds=30),
    )
    engine.process(a1)
    r2 = engine.process(a2)
    assert r2.action == ActionType.SUPPRESSED
    assert r2.is_suppressed is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

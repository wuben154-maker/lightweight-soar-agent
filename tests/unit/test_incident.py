"""事件关联模块单元测试。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.denoise._tmp_schemas import AssetImportance, NormalizedAlert, Severity
from app.incident.attack_patterns import ATTACK_PATTERNS, match_patterns
from app.incident.correlation_engine import (
    CorrelationEngine,
    compute_correlation_key,
)
from app.incident.service import IncidentService


def _alert(
    alert_id: str,
    stage: str,
    hostname: str = "srv-1",
    severity: Severity = Severity.MEDIUM,
    minutes_offset: int = 0,
) -> NormalizedAlert:
    """构造带攻击阶段的告警。"""
    return NormalizedAlert(
        alert_id=alert_id,
        trace_id=f"t-{alert_id}",
        source_type="EDR",
        occurred_at=datetime(2026, 4, 24, 10, 0, 0) + timedelta(minutes=minutes_offset),
        hostname=hostname,
        username="",
        src_ip="10.1.1.1",
        dst_ip="10.1.1.2",
        rule_name=f"r-{stage}",
        threat_category=stage,
        severity=severity,
        confidence=0.7,
        asset_importance=AssetImportance.MEDIUM,
        attack_stage=stage,
    )


def test_correlation_key_stable() -> None:
    a = _alert("1", "exploitation")
    assert compute_correlation_key(a) == compute_correlation_key(a)


def test_full_kill_chain_detected() -> None:
    engine = CorrelationEngine()
    stages = [
        "reconnaissance",
        "exploitation",
        "privilege_escalation",
        "lateral_movement",
        "exfiltration",
    ]
    latest = None
    for i, s in enumerate(stages):
        latest = engine.correlate(_alert(f"a{i}", s, minutes_offset=i))
    assert latest is not None
    assert any(m.pattern_id == "AP001" for m in latest.attack_chain)
    assert len(latest.related_alerts) == 5


def test_max_severity_is_kept() -> None:
    engine = CorrelationEngine()
    engine.correlate(_alert("a1", "exploitation", severity=Severity.LOW))
    inc = engine.correlate(_alert("a2", "exploitation", severity=Severity.CRITICAL, minutes_offset=1))
    assert inc.severity == "Critical"


def test_incident_alerts_capped_at_100() -> None:
    engine = CorrelationEngine()
    latest = None
    for i in range(120):
        latest = engine.correlate(_alert(f"b{i}", "exploitation", minutes_offset=0))
    assert latest is not None
    assert len(latest.related_alerts) <= 100


def test_partial_chain_matches_subpattern() -> None:
    stages = ["reconnaissance", "exploitation", "privilege_escalation"]
    matches = match_patterns(stages)
    ids = [p.pattern_id for p, _ in matches]
    assert "AP002" in ids


def test_incident_service_query() -> None:
    svc = IncidentService()
    svc.ingest(_alert("s1", "exploitation", hostname="host-a"))
    svc.ingest(_alert("s2", "lateral_movement", hostname="host-b"))
    all_incidents = svc.list_incidents()
    assert len(all_incidents) == 2
    filtered = svc.list_incidents(severity="Medium")
    assert len(filtered) == 2


def test_correlation_perf_under_500ms() -> None:
    engine = CorrelationEngine()
    import time

    durations: list[float] = []
    for i in range(50):
        start = time.perf_counter()
        engine.correlate(_alert(f"p{i}", "exploitation", hostname=f"h{i}", minutes_offset=i % 14))
        durations.append((time.perf_counter() - start) * 1000.0)
    durations.sort()
    p95 = durations[int(0.95 * len(durations)) - 1]
    assert p95 < 500.0


def test_attack_pattern_library_has_five() -> None:
    assert len(ATTACK_PATTERNS) >= 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

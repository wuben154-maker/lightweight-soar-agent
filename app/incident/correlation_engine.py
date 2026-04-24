"""事件关联引擎。

【降噪Agent·降噪与事件关联】

- correlation_key = hash(hostname/username + attack_stage + 15 分钟时间窗)
- 单个事件最多 100 条告警
- 关联计算 P95 < 500ms
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock
from typing import Iterable, Optional

from app.denoise._compat import get_logger, observe_duration
from app.denoise._tmp_schemas import NormalizedAlert, Severity
from app.incident.attack_patterns import match_patterns
from app.incident.schemas import (
    AttackChainMatch,
    IncidentAlertRef,
    SecurityIncident,
)


_SEV_RANK = {
    "Info": 0,
    "Low": 1,
    "Medium": 2,
    "High": 3,
    "Critical": 4,
}

_MAX_ALERTS_PER_INCIDENT = 100


def compute_correlation_key(
    alert: NormalizedAlert, window_minutes: int = 15
) -> str:
    """主机/用户 + 攻击阶段 + 15 分钟时间桶 哈希。"""
    ts = alert.occurred_at
    bucket_minute = (ts.minute // window_minutes) * window_minutes
    bucket = ts.replace(minute=bucket_minute, second=0, microsecond=0).isoformat()
    ident = alert.hostname or alert.username or "unknown"
    stage = alert.attack_stage or alert.threat_category or "generic"
    raw = f"{ident}|{stage}|{bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _host_bucket_key(alert: NormalizedAlert, window_minutes: int) -> str:
    """只包含主机/用户 + 时间桶，用于跨攻击阶段聚合同一主机的事件。"""
    ts = alert.occurred_at
    bucket_minute = (ts.minute // window_minutes) * window_minutes
    bucket = ts.replace(minute=bucket_minute, second=0, microsecond=0).isoformat()
    ident = alert.hostname or alert.username or "unknown"
    return hashlib.sha256(f"{ident}|{bucket}".encode("utf-8")).hexdigest()[:32]


@dataclass
class _IncidentDraft:
    """在窗口期内累积的事件草稿。"""

    incident_id: str
    correlation_key: str
    hostname: str
    username: str
    window_start: datetime
    window_end: datetime
    alerts: list[NormalizedAlert] = field(default_factory=list)

    def add(self, alert: NormalizedAlert) -> None:
        if len(self.alerts) >= _MAX_ALERTS_PER_INCIDENT:
            return
        self.alerts.append(alert)
        if alert.occurred_at > self.window_end:
            self.window_end = alert.occurred_at


class CorrelationEngine:
    """事件关联引擎。

    通过主机/用户 + 15 分钟时间窗维护 _IncidentDraft；当新告警进入时并入
    现有草稿或新建草稿，返回持续更新的 SecurityIncident。
    """

    def __init__(self, window_minutes: int = 15) -> None:
        self.window_minutes = window_minutes
        self._drafts: dict[str, _IncidentDraft] = {}
        self._lock = Lock()
        self._logger = get_logger("incident.correlation")

    def correlate(self, alert: NormalizedAlert) -> SecurityIncident:
        """处理一条告警，返回其所在的 SecurityIncident 快照。"""
        start = time.perf_counter()
        labels = {"trace_id": alert.trace_id}
        with observe_duration("incident.correlation.duration_ms", labels):
            with self._lock:
                self._evict_expired(alert.occurred_at)
                host_key = _host_bucket_key(alert, self.window_minutes)
                draft = self._drafts.get(host_key)
                if draft is None:
                    draft = _IncidentDraft(
                        incident_id=str(uuid.uuid4()),
                        correlation_key=compute_correlation_key(
                            alert, self.window_minutes
                        ),
                        hostname=alert.hostname,
                        username=alert.username,
                        window_start=alert.occurred_at,
                        window_end=alert.occurred_at
                        + timedelta(minutes=self.window_minutes),
                    )
                    self._drafts[host_key] = draft
                draft.add(alert)
                incident = self._build_incident(draft)
        elapsed = (time.perf_counter() - start) * 1000.0
        self._logger.info(
            "incident.correlate incident_id=%s alerts=%d duration_ms=%.2f trace_id=%s",
            incident.incident_id,
            len(incident.related_alerts),
            elapsed,
            alert.trace_id,
        )
        return incident

    def correlate_many(
        self, alerts: Iterable[NormalizedAlert]
    ) -> list[SecurityIncident]:
        """批量关联，返回各事件的最终快照（按 incident_id 去重）。"""
        latest: dict[str, SecurityIncident] = {}
        for a in alerts:
            inc = self.correlate(a)
            latest[inc.incident_id] = inc
        return list(latest.values())

    def active_incidents(self) -> list[SecurityIncident]:
        """返回当前活跃窗口内的所有事件。"""
        with self._lock:
            return [self._build_incident(d) for d in self._drafts.values()]

    def _evict_expired(self, now: datetime) -> None:
        """移除窗口已关闭的草稿。"""
        cutoff = now - timedelta(minutes=self.window_minutes)
        expired = [k for k, d in self._drafts.items() if d.window_end < cutoff]
        for k in expired:
            self._drafts.pop(k, None)

    def _build_incident(self, draft: _IncidentDraft) -> SecurityIncident:
        """把草稿物化为 SecurityIncident。"""
        alerts = sorted(draft.alerts, key=lambda a: a.occurred_at)
        severity_val = "Info"
        sev_rank = -1
        stages_seq: list[str] = []
        refs: list[IncidentAlertRef] = []
        for a in alerts:
            sv = a.severity.value if isinstance(a.severity, Severity) else str(a.severity)
            if _SEV_RANK.get(sv, 0) > sev_rank:
                sev_rank = _SEV_RANK.get(sv, 0)
                severity_val = sv
            if a.attack_stage:
                stages_seq.append(a.attack_stage)
            refs.append(
                IncidentAlertRef(
                    alert_id=a.alert_id,
                    severity=sv,
                    attack_stage=a.attack_stage,
                    occurred_at=a.occurred_at,
                )
            )

        chain: list[AttackChainMatch] = []
        for pattern, score in match_patterns(stages_seq):
            chain.append(
                AttackChainMatch(
                    pattern_id=pattern.pattern_id,
                    pattern_name=pattern.name,
                    matched_stages=list(pattern.stages),
                    score=score,
                    description=pattern.description,
                )
            )

        confidence = chain[0].score if chain else _confidence_from_severity(sev_rank)

        return SecurityIncident(
            incident_id=draft.incident_id,
            correlation_key=draft.correlation_key,
            hostname=draft.hostname,
            username=draft.username,
            time_window_start=draft.window_start,
            time_window_end=draft.window_end,
            severity=severity_val,
            confidence_score=confidence,
            attack_chain=chain,
            related_alerts=refs,
            metadata={"alerts_count": len(refs)},
        )


def _confidence_from_severity(sev_rank: int) -> float:
    """严重级→默认置信度的粗略映射（无攻击链匹配时使用）。"""
    if sev_rank < 0:
        return 0.3
    mapping = {0: 0.3, 1: 0.4, 2: 0.55, 3: 0.7, 4: 0.85}
    return mapping.get(sev_rank, 0.5)

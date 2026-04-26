"""事件关联引擎。

【降噪Agent·降噪与事件关联】

- correlation_key = hash(hostname/username + attack_stage + 15 分钟时间窗)
- 单个事件最多 100 条告警
- 关联计算 P95 < 500ms
- Redis 持久化：draft 写入 Redis，TTL=30min，进程重启从 Redis 恢复
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from threading import Lock
from typing import Any

import redis.asyncio as redis

from app.denoise._compat import get_logger, observe_duration
from app.incident.attack_patterns import match_patterns
from app.incident.schemas import (
    AttackChainMatch,
    IncidentAlertRef,
    SecurityIncident,
)
from core.config import get_settings
from core.models import NormalizedAlert, SeverityEnum

_SEV_RANK = {
    "Info": 0,
    "Low": 1,
    "Medium": 2,
    "High": 3,
    "Critical": 4,
}

_MAX_ALERTS_PER_INCIDENT = 100

_DRAFT_TTL_SECONDS = 30 * 60  # 30 minutes
_DRAFT_KEY_PREFIX = "_correlation_drafts:"


def compute_correlation_key(alert: NormalizedAlert, window_minutes: int = 15) -> str:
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
    return hashlib.sha256(f"{ident}|{bucket}".encode()).hexdigest()[:32]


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

    def to_json(self) -> dict[str, Any]:
        """序列化用于 Redis 存储。"""
        return {
            "incident_id": self.incident_id,
            "correlation_key": self.correlation_key,
            "hostname": self.hostname or "",
            "username": self.username or "",
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
            "alerts": [
                {
                    "alert_id": a.alert_id,
                    "trace_id": a.trace_id,
                    "source_type": a.source_type,
                    "vendor": a.vendor or "",
                    "occurred_at": a.occurred_at.isoformat(),
                    "hostname": a.hostname or "",
                    "username": a.username or "",
                    "src_ip": a.src_ip or "",
                    "dst_ip": a.dst_ip or "",
                    "dst_domain": a.dst_domain or "",
                    "process_name": a.process_name or "",
                    "threat_category": a.threat_category or "",
                    "rule_name": a.rule_name or "",
                    "severity": a.severity.value if hasattr(a.severity, "value") else str(a.severity),
                    "confidence": a.confidence,
                    "asset_importance": a.asset_importance.value if hasattr(a.asset_importance, "value") else "medium",
                    "attack_stage": a.attack_stage or "",
                    "raw_payload": a.raw_payload or {},
                }
                for a in self.alerts
            ],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "_IncidentDraft":
        """从 Redis JSON 反序列化。"""
        alerts = []
        for a in data.get("alerts", []):
            sev = a.get("severity", "medium")
            sev_enum = SeverityEnum(sev) if sev in [e.value for e in SeverityEnum] else SeverityEnum.MEDIUM
            imp = a.get("asset_importance", "medium")
            imp_enum = AssetImportanceEnum(imp) if imp in [e.value for e in AssetImportanceEnum] else AssetImportanceEnum.MEDIUM
            alerts.append(
                NormalizedAlert(
                    alert_id=a["alert_id"],
                    trace_id=a.get("trace_id", ""),
                    source_type=a["source_type"],
                    vendor=a.get("vendor"),
                    occurred_at=datetime.fromisoformat(a["occurred_at"]),
                    hostname=a.get("hostname") or None,
                    username=a.get("username") or None,
                    src_ip=a.get("src_ip") or None,
                    dst_ip=a.get("dst_ip") or None,
                    dst_domain=a.get("dst_domain") or None,
                    process_name=a.get("process_name") or None,
                    threat_category=a.get("threat_category") or None,
                    rule_name=a.get("rule_name") or None,
                    severity=sev_enum,
                    confidence=a.get("confidence", 0.5),
                    asset_importance=imp_enum,
                    attack_stage=a.get("attack_stage") or None,
                    raw_payload=a.get("raw_payload", {}),
                )
            )
        return cls(
            incident_id=data["incident_id"],
            correlation_key=data["correlation_key"],
            hostname=data.get("hostname", ""),
            username=data.get("username", ""),
            window_start=datetime.fromisoformat(data["window_start"]),
            window_end=datetime.fromisoformat(data["window_end"]),
            alerts=alerts,
        )


# Import here to avoid circular import
from core.models import AssetImportanceEnum


class CorrelationEngine:
    """事件关联引擎。

    通过主机/用户 + 15 分钟时间窗维护 _IncidentDraft；当新告警进入时并入
    现有草稿或新建草稿，返回持续更新的 SecurityIncident。

    Redis 持久化：
    - drafts 写入 Redis，TTL=30min
    - 进程重启时从 Redis 恢复 active drafts
    - 使用 ThreadLock 保护内存索引，Redis 操作在 lock 内异步完成
    """

    def __init__(
        self,
        window_minutes: int = 15,
        redis_url: str | None = None,
    ) -> None:
        self.window_minutes = window_minutes
        self._drafts: dict[str, _IncidentDraft] = {}
        self._lock = Lock()
        self._logger = get_logger("incident.correlation")
        self._redis_url = redis_url or get_settings().redis_url
        self._redis: redis.Redis | None = None
        self._redis_ready = False

    async def _ensure_redis(self) -> redis.Redis:
        """延迟初始化 Redis 连接。"""
        if self._redis is None:
            self._redis = redis.from_url(
                self._redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._redis

    async def _save_draft(self, key: str, draft: _IncidentDraft) -> None:
        """异步将 draft 写入 Redis。"""
        if not self._redis_ready:
            return
        try:
            r = await self._ensure_redis()
            await r.setex(
                f"{_DRAFT_KEY_PREFIX}{key}",
                _DRAFT_TTL_SECONDS,
                json.dumps(draft.to_json()),
            )
        except Exception as exc:
            self._logger.warning("redis save draft failed key=%s error=%s", key, exc)

    async def _load_draft(self, key: str) -> _IncidentDraft | None:
        """从 Redis 加载单个 draft。"""
        try:
            r = await self._ensure_redis()
            data = await r.get(f"{_DRAFT_KEY_PREFIX}{key}")
            if data:
                return _IncidentDraft.from_json(json.loads(data))
        except Exception as exc:
            self._logger.warning("redis load draft failed key=%s error=%s", key, exc)
        return None

    async def _evict_redis_draft(self, key: str) -> None:
        """从 Redis 删除过期 draft。"""
        if not self._redis_ready:
            return
        try:
            r = await self._ensure_redis()
            await r.delete(f"{_DRAFT_KEY_PREFIX}{key}")
        except Exception as exc:
            self._logger.warning("redis delete draft failed key=%s error=%s", key, exc)

    async def _restore_from_redis(self) -> None:
        """启动时从 Redis 恢复所有未过期的 drafts。"""
        try:
            r = await self._ensure_redis()
            cursor = 0
            restored = 0
            while True:
                cursor, keys = await r.scan(
                    cursor=cursor,
                    match=f"{_DRAFT_KEY_PREFIX}*",
                    count=100,
                )
                for key in keys:
                    raw_key = key[len(_DRAFT_KEY_PREFIX):]
                    data = await r.get(key)
                    if data:
                        draft = _IncidentDraft.from_json(json.loads(data))
                        # 只恢复窗口期内的 draft
                        cutoff = datetime.utcnow() - timedelta(minutes=self.window_minutes)
                        if draft.window_end >= cutoff:
                            self._drafts[raw_key] = draft
                            restored += 1
                if cursor == 0:
                    break
            if restored > 0:
                self._logger.info("restored %d drafts from redis", restored)
            self._redis_ready = True
        except Exception as exc:
            self._logger.warning("redis restore failed, running in-memory only: %s", exc)
            self._redis_ready = False

    async def initialize(self) -> None:
        """初始化入口：从 Redis 恢复 drafts，标记 Redis 就绪。"""
        await self._restore_from_redis()

    def correlate(self, alert: NormalizedAlert) -> SecurityIncident:
        """处理一条告警，返回其所在的 SecurityIncident 快照（同步版本）。"""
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
                        correlation_key=compute_correlation_key(alert, self.window_minutes),
                        hostname=alert.hostname,
                        username=alert.username,
                        window_start=alert.occurred_at,
                        window_end=alert.occurred_at + timedelta(minutes=self.window_minutes),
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
        # 异步保存 draft 到 Redis（不阻塞主流程）
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._save_draft(host_key, draft))
        except RuntimeError:
            pass  # no running loop
        return incident

    def correlate_many(self, alerts: Iterable[NormalizedAlert]) -> list[SecurityIncident]:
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
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._evict_redis_draft(k))
            except RuntimeError:
                pass

    def _build_incident(self, draft: _IncidentDraft) -> SecurityIncident:
        """把草稿物化为 SecurityIncident。"""
        alerts = sorted(draft.alerts, key=lambda a: a.occurred_at)
        severity_val = "Info"
        sev_rank = -1
        stages_seq: list[str] = []
        refs: list[IncidentAlertRef] = []
        for a in alerts:
            sv = a.severity.value if isinstance(a.severity, SeverityEnum) else str(a.severity)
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
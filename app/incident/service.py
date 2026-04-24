"""事件管理服务。

【降噪Agent·降噪与事件关联】

提供对 CorrelationEngine 的薄封装 + 查询/过滤能力。后续可接入持久层。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.denoise._tmp_schemas import NormalizedAlert
from app.incident.correlation_engine import CorrelationEngine
from app.incident.schemas import SecurityIncident


class IncidentService:
    """事件管理服务（内存实现）。"""

    def __init__(self, engine: Optional[CorrelationEngine] = None) -> None:
        self.engine = engine or CorrelationEngine()
        self._history: dict[str, SecurityIncident] = {}

    def ingest(self, alert: NormalizedAlert) -> SecurityIncident:
        """把告警送入关联引擎并持久化最新快照。"""
        inc = self.engine.correlate(alert)
        self._history[inc.incident_id] = inc
        return inc

    def list_incidents(
        self,
        severity: Optional[str] = None,
        since: Optional[datetime] = None,
        limit: int = 50,
    ) -> list[SecurityIncident]:
        """按条件过滤事件列表。"""
        items = list(self._history.values())
        if severity:
            items = [i for i in items if i.severity == severity]
        if since:
            items = [i for i in items if i.time_window_end >= since]
        items.sort(key=lambda i: i.time_window_end, reverse=True)
        return items[:limit]

    def get_incident(self, incident_id: str) -> Optional[SecurityIncident]:
        """按 ID 查询事件。"""
        return self._history.get(incident_id)

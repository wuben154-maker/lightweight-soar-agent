"""事件查询 API。

【降噪Agent·降噪与事件关联】

路由:
    GET /api/v1/incidents            列出事件
    GET /api/v1/incidents/{id}       查询单个事件
    GET /api/v1/incidents/patterns   列出已注册攻击链模式
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.incident.attack_patterns import ATTACK_PATTERNS
from app.incident.schemas import SecurityIncident
from app.incident.service import IncidentService


router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])


_service_singleton: Optional[IncidentService] = None


def configure_service(service: IncidentService) -> None:
    """由应用启动入口注入服务实例。"""
    global _service_singleton
    _service_singleton = service


def get_service() -> IncidentService:
    """FastAPI 依赖：返回已配置的 IncidentService。"""
    if _service_singleton is None:
        raise HTTPException(status_code=503, detail="事件服务未初始化")
    return _service_singleton


@router.get("", response_model=list[SecurityIncident])
def list_incidents(
    severity: Optional[str] = None,
    since: Optional[datetime] = None,
    limit: int = Query(default=50, ge=1, le=500),
    service: IncidentService = Depends(get_service),
) -> list[SecurityIncident]:
    """过滤并返回事件列表。"""
    return service.list_incidents(severity=severity, since=since, limit=limit)


@router.get("/patterns")
def list_patterns() -> list[dict[str, Any]]:
    """列出所有已注册的攻击链模式。"""
    return [
        {
            "pattern_id": p.pattern_id,
            "name": p.name,
            "stages": [s.value for s in p.stages],
            "description": p.description,
            "base_confidence": p.base_confidence,
        }
        for p in ATTACK_PATTERNS
    ]


@router.get("/{incident_id}", response_model=SecurityIncident)
def get_incident(
    incident_id: str,
    service: IncidentService = Depends(get_service),
) -> SecurityIncident:
    """按 ID 查询事件详情。"""
    incident = service.get_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="事件不存在")
    return incident

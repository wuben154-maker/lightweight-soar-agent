"""【处置Agent·自动化处置】审计查询 API 路由。"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from .schemas import AuditActionType, AuditExportFormat, AuditQuery
from .service import AuditService, get_audit_service

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


def _build_query(
    start_time: datetime | None = Query(None),
    end_time: datetime | None = Query(None),
    action_type: AuditActionType | None = Query(None),
    incident_id: str | None = Query(None),
    requester: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> AuditQuery:
    return AuditQuery(
        start_time=start_time,
        end_time=end_time,
        action_type=action_type,
        incident_id=incident_id,
        requester=requester,
        limit=limit,
        offset=offset,
    )


@router.get("")
async def list_audit(
    q: AuditQuery = Depends(_build_query),
    svc: AuditService = Depends(get_audit_service),
):
    records = await svc.query(q)
    return {
        "code": 200,
        "msg": "ok",
        "data": {"items": [r.model_dump(mode="json") for r in records], "count": len(records)},
    }


@router.get("/export")
async def export_audit(
    fmt: AuditExportFormat = Query(AuditExportFormat.CSV),
    q: AuditQuery = Depends(_build_query),
    svc: AuditService = Depends(get_audit_service),
) -> PlainTextResponse:
    body = await svc.export(q, fmt)
    media = "text/csv" if fmt == AuditExportFormat.CSV else "application/json"
    filename = f"audit_export.{fmt.value}"
    return PlainTextResponse(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )

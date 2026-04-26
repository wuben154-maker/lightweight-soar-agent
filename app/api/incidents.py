"""事件 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import err, get_trace_id, ok, paginated, require_auth

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("")
async def list_incidents_api(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status: str | None = None,
    severity: str | None = None,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    items, total = await dao.list_incidents(
        session, page=page, page_size=page_size, status=status, severity=severity
    )
    return ok(paginated(items, total, page, page_size), trace_id=get_trace_id(request))


@router.get("/{incident_id}")
async def get_incident_api(
    incident_id: str,
    request: Request,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    item = await dao.get_incident_detail(session, incident_id)
    if not item:
        return err(40401, "事件不存在", trace_id=get_trace_id(request))
    return ok(item, trace_id=get_trace_id(request))

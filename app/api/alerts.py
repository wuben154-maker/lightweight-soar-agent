"""告警 API：列表/详情。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import err, get_trace_id, ok, paginated, require_auth

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("")
async def list_alerts(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    severity: str | None = None,
    source: str | None = None,
    disposition: str | None = None,
    start_ts: int | None = None,
    end_ts: int | None = None,
    q: str | None = None,
    sort: str = Query("timestamp", pattern="^(timestamp|severity|confidence)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    items, total = await dao.query_alerts(
        session,
        page=page,
        page_size=page_size,
        severity=severity,
        source=source,
        disposition=disposition,
        start_ts=start_ts,
        end_ts=end_ts,
        q=q,
        sort=sort,
        order=order,
    )
    return ok(paginated(items, total, page, page_size), trace_id=get_trace_id(request))


@router.get("/{alert_id}")
async def get_alert(
    alert_id: str,
    request: Request,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    item = await dao.get_alert_detail(session, alert_id)
    if not item:
        return err(40401, "告警不存在", trace_id=get_trace_id(request))
    return ok(item, trace_id=get_trace_id(request))

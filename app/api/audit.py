"""处置审计 API。"""
from __future__ import annotations

import csv
import io
import json as _json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import get_trace_id, ok, paginated, require_auth

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    action: str | None = None,
    result: str | None = None,
    start_ts: int | None = None,
    end_ts: int | None = None,
    q: str | None = None,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    items, total = await dao.query_audit(
        session,
        page=page,
        page_size=page_size,
        action=action,
        result=result,
        start_ts=start_ts,
        end_ts=end_ts,
        q=q,
    )
    return ok(paginated(items, total, page, page_size), trace_id=get_trace_id(request))


@router.get("/export")
async def export_audit(
    request: Request,
    action: str | None = None,
    result: str | None = None,
    start_ts: int | None = None,
    end_ts: int | None = None,
    q: str | None = None,
    format: str = Query("csv", pattern="^(csv|json)$"),
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    items, _total = await dao.query_audit(
        session,
        page=1,
        page_size=10000,
        action=action,
        result=result,
        start_ts=start_ts,
        end_ts=end_ts,
        q=q,
    )
    if format == "json":
        body = _json.dumps(items, ensure_ascii=False, indent=2)
        return StreamingResponse(
            iter([body]),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="audit_export.json"'},
        )
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["id", "timestamp", "actor", "action", "target", "result", "alert_id", "detail"],
    )
    writer.writeheader()
    for r in items:
        writer.writerow(r)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit_export.csv"'},
    )

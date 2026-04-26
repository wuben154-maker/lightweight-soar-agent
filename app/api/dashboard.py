"""概览看板 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import get_trace_id, ok, require_auth

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
async def summary(
    request: Request,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    data = await dao.dashboard_summary(session)
    return ok(data, trace_id=get_trace_id(request))


@router.get("/top-categories")
async def top_categories(
    request: Request,
    limit: int = Query(5, ge=1, le=20),
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    data = await dao.top_categories(session, limit)
    return ok(data, trace_id=get_trace_id(request))


@router.get("/trend")
async def trend_api(
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    data = await dao.trend(session, hours)
    return ok(data, trace_id=get_trace_id(request))

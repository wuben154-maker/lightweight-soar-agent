"""连接器状态 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import get_trace_id, ok, require_auth

router = APIRouter(prefix="/connectors", tags=["connectors"])


@router.get("")
async def list_connectors_api(
    request: Request,
    _=Depends(require_auth),
    session: AsyncSession = Depends(get_session),
):
    data = await dao.list_connectors(session)
    return ok(data, trace_id=get_trace_id(request))

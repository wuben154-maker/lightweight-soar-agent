"""首次部署配置向导 API。

配置持久化到 SystemConfigORM（key=ui.setup_wizard）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session

from . import _dao as dao
from ._common import get_trace_id, ok, require_admin

router = APIRouter(prefix="/config-wizard", tags=["config-wizard"])


class DataSource(BaseModel):
    name: str
    type: str
    endpoint: str
    token: str | None = None
    enabled: bool = True


class DenoiseRule(BaseModel):
    name: str
    expression: str
    action: str = Field(default="suppress", pattern="^(suppress|promote|route)$")
    confidence: float = 0.8
    enabled: bool = True


class NotificationChannel(BaseModel):
    name: str
    type: str
    target: str
    severity_min: str = "medium"


class ApprovalThresholds(BaseModel):
    auto_threshold: float = 0.85
    approve_severity: list[str] = Field(default_factory=lambda: ["critical", "high"])


@router.get("/state")
async def get_state(
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await dao.get_wizard_state(session)
    return ok(state, trace_id=get_trace_id(request))


async def _mark(session: AsyncSession, step: str, patch: dict) -> dict:
    state = await dao.get_wizard_state(session)
    state.update(patch)
    if step not in state["completed_steps"]:
        state["completed_steps"].append(step)
    await dao.save_wizard_state(session, state)
    return state


@router.post("/step/data-sources")
async def set_data_sources(
    items: list[DataSource],
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await _mark(session, "data_sources", {"data_sources": [i.model_dump() for i in items]})
    return ok(state, trace_id=get_trace_id(request))


@router.post("/step/denoise-rules")
async def set_rules(
    items: list[DenoiseRule],
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await _mark(
        session, "denoise_rules", {"denoise_rules": [i.model_dump() for i in items]}
    )
    return ok(state, trace_id=get_trace_id(request))


@router.post("/step/notifications")
async def set_notifications(
    items: list[NotificationChannel],
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await _mark(
        session, "notification_channels", {"notification_channels": [i.model_dump() for i in items]}
    )
    return ok(state, trace_id=get_trace_id(request))


@router.post("/step/thresholds")
async def set_thresholds(
    body: ApprovalThresholds,
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await _mark(session, "thresholds", {"approval_thresholds": body.model_dump()})
    return ok(state, trace_id=get_trace_id(request))


@router.post("/finish")
async def finish(
    request: Request,
    _=Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    state = await dao.get_wizard_state(session)
    state["finished"] = True
    await dao.save_wizard_state(session, state)
    return ok(state, trace_id=get_trace_id(request))

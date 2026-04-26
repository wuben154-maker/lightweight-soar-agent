"""审批队列 API。

列表委托给 app.response.approval_service.ApprovalService；单/批审批亦走该服务，
从而与处置 Agent 的审计日志写入、自动审批规则学习等副作用保持一致。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.response.router import get_approval_service
from core.models import ApprovalStatusEnum

from ._common import err, get_trace_id, ok, paginated, require_admin, require_auth

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ApprovalDecision(BaseModel):
    ids: list[str] = Field(default_factory=list)
    decision: str  # approve | reject
    comment: str = ""


@router.get("")
async def list_approvals(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status: str | None = "pending",
    _=Depends(require_auth),
):
    svc = get_approval_service()
    s = ApprovalStatusEnum(status) if status else None
    items = svc.list(s)
    rows = [t.model_dump(mode="json") for t in items]
    total = len(rows)
    start = (page - 1) * page_size
    return ok(
        paginated(rows[start : start + page_size], total, page, page_size),
        trace_id=get_trace_id(request),
    )


@router.post("/decide")
async def decide(
    body: ApprovalDecision,
    request: Request,
    user=Depends(require_admin),
):
    if body.decision not in ("approve", "reject"):
        return err(40001, "decision 必须为 approve 或 reject", trace_id=get_trace_id(request))
    svc = get_approval_service()
    target = (
        ApprovalStatusEnum.APPROVED if body.decision == "approve" else ApprovalStatusEnum.REJECTED
    )
    updated = []
    for apv_id in body.ids:
        try:
            r = await svc.decide(apv_id, target, getattr(user, "username", "admin"), body.comment)
            updated.append(r.model_dump(mode="json"))
        except (KeyError, ValueError) as e:
            updated.append({"approval_id": apv_id, "error": str(e)})
    return ok({"updated": len(updated), "items": updated}, trace_id=get_trace_id(request))

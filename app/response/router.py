"""【处置Agent·自动化处置】处置模块 API 路由。

- POST /api/v1/incidents/{id}/approve
- POST /api/v1/approvals/batch
- POST /api/v1/config/execution_mode
- GET  /api/v1/approvals
- GET  /api/v1/approvals/templates
- POST /api/v1/executions/{execution_id}/rollback
- GET  /api/v1/suggested_actions
- POST /api/v1/actions/execute
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.audit.service import AuditService, get_audit_service
from core.models import (
    ApproveRequest,
    BatchApprovalRequest,
    ExecutionModeRequest,
    ActionTypeEnum,
)
from executors.base import Action

from .approval_service import ApprovalService
from .dry_run import DryRunManager
from .rollback_manager import RollbackManager
from .service import ResponseService

# ── 单例容器 ──
# 生产环境由 FastAPI Depends 注入；此处保留默认访问器便于单测。
_APPROVAL_SERVICE: ApprovalService | None = None
_DRY_RUN: DryRunManager | None = None
_ROLLBACK: RollbackManager | None = None
_RESPONSE_SERVICE: ResponseService | None = None


def set_singletons(
    approval: ApprovalService,
    dry_run: DryRunManager,
    rollback: RollbackManager,
    response_service: ResponseService | None = None,
) -> None:
    global _APPROVAL_SERVICE, _DRY_RUN, _ROLLBACK, _RESPONSE_SERVICE
    _APPROVAL_SERVICE = approval
    _DRY_RUN = dry_run
    _ROLLBACK = rollback
    _RESPONSE_SERVICE = response_service


def get_approval_service() -> ApprovalService:
    if _APPROVAL_SERVICE is None:
        raise HTTPException(status_code=503, detail="approval service not ready")
    return _APPROVAL_SERVICE


def get_dry_run() -> DryRunManager:
    if _DRY_RUN is None:
        raise HTTPException(status_code=503, detail="dry_run manager not ready")
    return _DRY_RUN


def get_rollback() -> RollbackManager:
    if _ROLLBACK is None:
        raise HTTPException(status_code=503, detail="rollback manager not ready")
    return _ROLLBACK


def get_response_service() -> ResponseService:
    if _RESPONSE_SERVICE is None:
        raise HTTPException(status_code=503, detail="response service not ready")
    return _RESPONSE_SERVICE


router = APIRouter(prefix="/api/v1", tags=["response"])


@router.post("/incidents/{incident_id}/approve")
async def approve_incident(
    req: ApproveRequest,
    incident_id: str = Path(...),
    svc: ApprovalService = Depends(get_approval_service),
):
    # incident 下的 pending 审批任务
    tasks = [t for t in svc.list() if t.incident_id == incident_id and t.status.value == "pending"]
    if not tasks:
        raise HTTPException(404, detail="no pending approval for incident")
    results = []
    for t in tasks:
        try:
            r = await svc.decide(t.approval_id, req.decision, req.approver, req.comment)
            results.append(r.model_dump(mode="json"))
        except Exception as e:  # noqa: BLE001
            results.append({"approval_id": t.approval_id, "error": str(e)})
    return {"code": 200, "msg": "ok", "data": results}


@router.post("/approvals/batch")
async def batch_approve(
    req: BatchApprovalRequest,
    svc: ApprovalService = Depends(get_approval_service),
):
    if len(req.approval_ids) > 50:
        raise HTTPException(400, detail="batch size exceeds 50")
    out = await svc.batch_decide(req.approval_ids, req.decision, req.approver, req.comment)
    return {"code": 200, "msg": "ok", "data": out.model_dump(mode="json")}


@router.get("/approvals")
async def list_approvals(
    status: str | None = Query(None),
    svc: ApprovalService = Depends(get_approval_service),
):
    from core.models import ApprovalStatusEnum

    s = ApprovalStatusEnum(status) if status else None
    items = svc.list(s)
    return {"code": 200, "msg": "ok", "data": [t.model_dump(mode="json") for t in items]}


@router.get("/approvals/templates")
async def list_templates(svc: ApprovalService = Depends(get_approval_service)):
    return {"code": 200, "msg": "ok", "data": [t.model_dump() for t in svc.list_templates()]}


@router.post("/config/execution_mode")
async def switch_execution_mode(
    req: ExecutionModeRequest,
    dry: DryRunManager = Depends(get_dry_run),
    audit: AuditService = Depends(get_audit_service),
):
    from app.audit.schemas import AuditActionType

    # Audit write must succeed BEFORE mode change to block action on failure
    previous = dry.mode
    await audit.write(
        action_type=AuditActionType.MODE_SWITCH,
        requester=req.operator,
        execution_result=req.mode.value,
        extra={"previous_mode": previous.value, "new_mode": req.mode.value},
    )
    dry.set_mode(req.mode)
    return {
        "code": 200,
        "msg": "ok",
        "data": {"previous_mode": previous.value, "current_mode": req.mode.value},
    }


@router.post("/executions/{execution_id}/rollback")
async def rollback_execution(
    execution_id: str = Path(...),
    reason: str = Query("manual"),
    mgr: RollbackManager = Depends(get_rollback),
):
    try:
        rec = await mgr.rollback_now(execution_id, reason=reason)
    except KeyError as e:
        raise HTTPException(404, detail=str(e)) from e
    return {"code": 200, "msg": "ok", "data": rec.model_dump(mode="json")}


@router.get("/suggested_actions")
async def list_suggested(
    incident_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    dry: DryRunManager = Depends(get_dry_run),
):
    items = dry.list_suggestions(incident_id=incident_id, limit=limit)
    return {"code": 200, "msg": "ok", "data": [s.model_dump(mode="json") for s in items]}


class ExecuteActionRequest:
    """动作执行请求（内部构造，不走 schema 避免循环依赖）。"""
    def __init__(
        self,
        action_type: str,
        target: str,
        incident_id: str | None = None,
        suggestion_id: str | None = None,
        requester: str = "ui",
    ):
        self.action_type = action_type
        self.target = target
        self.incident_id = incident_id
        self.suggestion_id = suggestion_id
        self.requester = requester


@router.post("/actions/execute")
async def execute_action(
    req: ExecuteActionRequest,
    svc: ResponseService = Depends(get_response_service),
):
    """UI 触发动作执行入口。"""
    try:
        action_type = ActionTypeEnum(req.action_type)
    except ValueError:
        raise HTTPException(400, detail=f"unknown action_type: {req.action_type}")

    action = Action(
        action_id=f"ui-{req.suggestion_id or ''}",
        action_type=action_type,
        target=req.target,
        incident_id=req.incident_id,
        requester=req.requester,
        severity="medium",
        destructive=False,
    )

    result = await svc.dispatch(action)
    status = result.get("status", "unknown")

    if status == "blocked":
        raise HTTPException(422, detail=result.get("reason", "action blocked"))
    if status == "pending_approval":
        task = result["approval"]
        return {
            "code": 200,
            "msg": "pending_approval",
            "data": {"approval_id": task.approval_id, "status": "pending_approval"},
        }

    # dry_run or success
    exec_result = result.get("result")
    return {
        "code": 200,
        "msg": "ok",
        "data": {
            "status": status,
            "execution_id": exec_result.execution_id if exec_result else None,
        },
    }

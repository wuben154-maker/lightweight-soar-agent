"""【处置Agent·自动化处置】审批流服务。

- 生成条件：severity ≥ Medium + 含破坏性操作 + 影响范围 ≥ Medium
- 审批接口：单个 / 批量（≤50）
- 审批模板：至少 5 个
- 自动审批规则：同类低风险事件连续 3 次人工通过后自动降级为自动审批
- 超时 24 小时自动拒绝
- 审批决策不可撤销
"""

from __future__ import annotations

import builtins
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.audit.schemas import AuditActionType
from app.audit.service import AuditService
from core.models import (
    ApprovalStatusEnum,
    ApprovalTaskResponse,
    ApprovalTemplateResponse,
    BatchApprovalResult,
    SeverityEnum,
)
from executors.base import Action, ActionType

APPROVAL_TIMEOUT_HOURS = 24
AUTO_APPROVE_THRESHOLD = 3


DEFAULT_TEMPLATES: list[ApprovalTemplateResponse] = [
    ApprovalTemplateResponse(
        template_id="tpl-firewall-block",
        name="防火墙封禁外部IP",
        description="封禁公网可疑IP，默认需要审批",
        action_types=[ActionType.FIREWALL_BLOCK_IP.value],
        auto_approve=False,
    ),
    ApprovalTemplateResponse(
        template_id="tpl-edr-disable-account",
        name="EDR 禁用账号",
        description="禁用疑似被盗账号",
        action_types=[ActionType.EDR_DISABLE_ACCOUNT.value],
        auto_approve=False,
    ),
    ApprovalTemplateResponse(
        template_id="tpl-edr-kill-process",
        name="EDR 结束进程",
        description="结束恶意进程",
        action_types=[ActionType.EDR_KILL_PROCESS.value],
        auto_approve=False,
    ),
    ApprovalTemplateResponse(
        template_id="tpl-edr-isolate-file",
        name="EDR 隔离文件",
        description="隔离恶意文件",
        action_types=[ActionType.EDR_ISOLATE_FILE.value],
        auto_approve=False,
    ),
    ApprovalTemplateResponse(
        template_id="tpl-notify",
        name="安全通知",
        description="邮件/企业微信通知，低风险自动放行",
        action_types=[ActionType.NOTIFY_EMAIL.value, ActionType.NOTIFY_WECHAT.value],
        auto_approve=True,
    ),
]


@dataclass
class _AutoRuleKey:
    """(action_type, risk_level) 作为自动审批规则分组键。"""

    action_type: str
    risk_level: str

    def tuple(self) -> builtins.tuple[str, str]:
        return (self.action_type, self.risk_level)


class ApprovalService:
    def __init__(self, audit: AuditService, timeout_hours: int = APPROVAL_TIMEOUT_HOURS) -> None:
        self.audit = audit
        self.timeout = timedelta(hours=timeout_hours)
        self._tasks: dict[str, ApprovalTaskResponse] = {}
        self._templates: list[ApprovalTemplateResponse] = list(DEFAULT_TEMPLATES)
        # 统计人工连续通过次数，用于自动降级
        self._approval_streaks: dict[tuple[str, str], int] = {}
        self._auto_approved_rules: set[tuple[str, str]] = set()

    # ── 模板 ──

    def list_templates(self) -> builtins.list[ApprovalTemplateResponse]:
        return list(self._templates)

    def match_template(self, action_type: str) -> ApprovalTemplateResponse | None:
        for tpl in self._templates:
            if action_type in tpl.action_types:
                return tpl
        return None

    def is_auto_approved(self, action_type: str, risk_level: str) -> bool:
        return (action_type, risk_level) in self._auto_approved_rules

    # ── 生成 ──

    async def create_task(
        self,
        action: Action,
        risk_level: str,
        severity: SeverityEnum = SeverityEnum.MEDIUM,
    ) -> ApprovalTaskResponse:
        template = self.match_template(action.action_type.value)
        task = ApprovalTaskResponse(
            approval_id=uuid.uuid4().hex,
            incident_id=action.incident_id or "",
            action_type=action.action_type.value,
            target=action.target,
            severity=severity,
            risk_level=risk_level,
            status=ApprovalStatusEnum.PENDING,
            requester=action.requester or "",
            template_id=template.template_id if template else None,
            timeout_at=datetime.utcnow() + self.timeout,
        )
        self._tasks[task.approval_id] = task
        await self.audit.write(
            action_type=AuditActionType.APPROVAL_REQUEST,
            incident_id=task.incident_id,
            requester=task.requester,
            trace_id=action.trace_id,
            extra={
                "approval_id": task.approval_id,
                "action_type": task.action_type,
                "target": task.target,
                "risk_level": risk_level,
            },
        )
        return task

    # ── 决策 ──

    async def decide(
        self,
        approval_id: str,
        decision: ApprovalStatusEnum,
        approver: str,
        comment: str | None = None,
    ) -> ApprovalTaskResponse:
        if decision not in (ApprovalStatusEnum.APPROVED, ApprovalStatusEnum.REJECTED):
            raise ValueError("decision must be approved or rejected")
        task = self._tasks.get(approval_id)
        if task is None:
            raise KeyError(f"approval {approval_id} not found")
        # 审批决策不可撤销
        if task.status != ApprovalStatusEnum.PENDING:
            raise ValueError(f"approval {approval_id} already decided: {task.status}")
        if task.timeout_at and datetime.utcnow() > task.timeout_at:
            task.status = ApprovalStatusEnum.EXPIRED
            task.decided_at = datetime.utcnow()
            raise ValueError(f"approval {approval_id} has expired")

        task.status = decision
        task.approver = approver
        task.comment = comment
        task.decided_at = datetime.utcnow()

        await self.audit.write(
            action_type=AuditActionType.APPROVAL_DECISION,
            incident_id=task.incident_id,
            requester=task.requester,
            approver=approver,
            execution_result=decision.value,
            extra={
                "approval_id": approval_id,
                "action_type": task.action_type,
                "target": task.target,
                "comment": comment or "",
            },
        )

        # 自动审批规则：连续 3 次人工 APPROVED 的 (action_type,risk_level) 低风险项降级
        if decision == ApprovalStatusEnum.APPROVED and task.risk_level.lower() == "low":
            key = (task.action_type, task.risk_level)
            self._approval_streaks[key] = self._approval_streaks.get(key, 0) + 1
            if self._approval_streaks[key] >= AUTO_APPROVE_THRESHOLD:
                self._auto_approved_rules.add(key)
        elif decision == ApprovalStatusEnum.REJECTED:
            # 拒绝打断连续计数
            key = (task.action_type, task.risk_level)
            self._approval_streaks[key] = 0

        return task

    async def batch_decide(
        self,
        approval_ids: builtins.list[str],
        decision: ApprovalStatusEnum,
        approver: str,
        comment: str | None = None,
    ) -> BatchApprovalResult:
        if len(approval_ids) > 50:
            raise ValueError("batch approve supports at most 50 ids")
        result = BatchApprovalResult()
        for aid in approval_ids:
            try:
                await self.decide(aid, decision, approver, comment)
                result.succeeded.append(aid)
            except Exception as e:  # noqa: BLE001
                result.failed.append({"approval_id": aid, "reason": str(e)})
        return result

    # ── 超时扫描 ──

    async def expire_overdue(self) -> builtins.list[str]:
        now = datetime.utcnow()
        expired: list[str] = []
        for task in self._tasks.values():
            if (
                task.status == ApprovalStatusEnum.PENDING
                and task.timeout_at
                and now > task.timeout_at
            ):
                task.status = ApprovalStatusEnum.EXPIRED
                task.decided_at = now
                expired.append(task.approval_id)
                await self.audit.write(
                    action_type=AuditActionType.APPROVAL_DECISION,
                    incident_id=task.incident_id,
                    execution_result=ApprovalStatusEnum.EXPIRED.value,
                    failure_reason="timeout 24h auto-reject",
                    extra={"approval_id": task.approval_id},
                )
        return expired

    # ── 查询 ──

    def get(self, approval_id: str) -> ApprovalTaskResponse | None:
        return self._tasks.get(approval_id)

    def list(self, status: ApprovalStatus | None = None) -> builtins.list[ApprovalTaskResponse]:
        items = list(self._tasks.values())
        if status:
            items = [t for t in items if t.status == status]
        return sorted(items, key=lambda t: t.created_at, reverse=True)

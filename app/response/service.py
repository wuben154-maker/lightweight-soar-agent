"""【处置Agent·自动化处置】处置业务核心服务。

编排流程：决策 → 审计预写 → 影响检查 → 试运行判断 → 审批判断 → 执行 → 审计 → 回滚登记。

强制规则（不可绕过）：
1. 所有处置动作必须写审计；审计写失败 → 阻止动作执行
2. 高风险 check_impact 失败 → 阻止；中风险 → 生成审批任务
3. 试运行模式下只记录 suggested_actions，不调用真实执行器
4. 回滚机制强制启用
"""

from __future__ import annotations

from typing import Any

from app.audit.schemas import AuditActionType
from app.audit.service import AuditService, AuditWriteError
from core.models import SeverityEnum
from executors.base import (
    Action,
    ExecutionResult,
    ExecutionStatus,
    ImpactAssessment,
)
from executors.registry import ExecutorRegistry

from .approval_service import ApprovalService
from .dry_run import DryRunManager
from .impact_checker import ImpactChecker
from .rollback_manager import RollbackManager


class ResponseService:
    def __init__(
        self,
        registry: ExecutorRegistry,
        audit: AuditService,
        approval: ApprovalService,
        rollback: RollbackManager,
        dry_run: DryRunManager,
    ) -> None:
        self.registry = registry
        self.audit = audit
        self.approval = approval
        self.rollback = rollback
        self.dry_run = dry_run
        self.impact = ImpactChecker(registry)

    async def dispatch(
        self,
        action: Action,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """主入口。返回 dict(status, result|approval|suggestion)。"""
        context = context or {}

        # 1) 决策落审计（写失败直接阻止）
        try:
            await self.audit.write(
                action_type=AuditActionType.DECISION,
                incident_id=action.incident_id,
                requester=action.requester,
                trace_id=action.trace_id,
                extra={
                    "action_id": action.action_id,
                    "action_type": action.action_type.value,
                    "target": action.target,
                    "severity": action.severity,
                    "destructive": action.destructive,
                },
            )
        except AuditWriteError as e:
            return {"status": "blocked", "reason": f"audit_write_failed: {e}"}

        # 2) 影响范围检查
        impact = await self.impact.check(action)
        await self.audit.write(
            action_type=AuditActionType.IMPACT_CHECK,
            incident_id=action.incident_id,
            requester=action.requester,
            trace_id=action.trace_id,
            execution_result=impact.recommendation.value,
            extra={
                "risk_level": impact.risk_level.value,
                "reasons": impact.reasons,
                "affected": impact.affected_resources,
                "action_type": action.action_type.value,
                "target": action.target,
            },
        )
        if impact.should_block:
            await self.audit.write(
                action_type=AuditActionType.BLOCKED,
                incident_id=action.incident_id,
                requester=action.requester,
                trace_id=action.trace_id,
                failure_reason="impact_check_abort",
                extra={"reasons": impact.reasons},
            )
            return {"status": "blocked", "reason": "impact_check_abort", "impact": impact}

        # 3) 审批判断
        needs_approval = ImpactChecker.should_require_approval(
            severity=action.severity,
            destructive=action.destructive,
            impact=impact,
        )
        auto_approved = self.approval.is_auto_approved(
            action.action_type.value,
            impact.risk_level.value,
        )
        if needs_approval and not auto_approved:
            severity_enum = _to_severity(action.severity)
            task = await self.approval.create_task(action, impact.risk_level.value, severity_enum)
            await self.audit.write(
                action_type=AuditActionType.APPROVAL_REQUEST,
                incident_id=action.incident_id,
                requester=action.requester,
                trace_id=action.trace_id,
                execution_result="pending",
                extra={
                    "approval_id": task.approval_id,
                    "action_type": action.action_type.value,
                    "target": action.target,
                    "risk_level": impact.risk_level.value,
                    "severity": action.severity,
                },
            )
            return {"status": "pending_approval", "approval": task, "impact": impact}

        # 4) 试运行模式
        if self.dry_run.is_dry_run:
            sug = self.dry_run.record_suggestion(
                action,
                risk_level=impact.risk_level.value,
                reason=";".join(impact.reasons),
            )
            await self.audit.write(
                action_type=AuditActionType.DRY_RUN,
                incident_id=action.incident_id,
                requester=action.requester,
                trace_id=action.trace_id,
                execution_result="suggested",
                extra={"suggestion_id": sug.suggestion_id, "action_type": action.action_type.value},
            )
            result = self.dry_run.make_dry_run_result(action)
            return {"status": "dry_run", "result": result, "suggestion": sug}

        # 5) 执行
        return await self._execute(action, context, impact)

    async def approve_and_execute(
        self,
        approval_id: str,
        action: Action,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """审批通过后由调用方重放动作执行。"""
        task = self.approval.get(approval_id)
        if task is None:
            return {"status": "blocked", "reason": "approval_not_found"}
        # 审批通过后若仍在 dry_run 模式，亦记录建议
        impact = await self.impact.check(action)
        if self.dry_run.is_dry_run:
            sug = self.dry_run.record_suggestion(action, risk_level=impact.risk_level.value)
            result = self.dry_run.make_dry_run_result(action)
            return {"status": "dry_run", "result": result, "suggestion": sug}
        return await self._execute(action, context or {}, impact)

    async def _execute(
        self,
        action: Action,
        context: dict[str, Any],
        impact: ImpactAssessment,
    ) -> dict[str, Any]:
        executor = self.registry.require(action.action_type)
        result = await executor.execute(action, context)

        # 记录 metrics
        _record_metric(action, result)

        try:
            await self.audit.write(
                action_type=AuditActionType.EXECUTION,
                incident_id=action.incident_id,
                requester=action.requester,
                trace_id=action.trace_id,
                execution_result=result.status.value,
                failure_reason=result.failure_reason,
                rollback_suggestion="auto_rollback" if result.rollback_available else None,
                extra={
                    "execution_id": result.execution_id,
                    "action_type": action.action_type.value,
                    "target": action.target,
                    "attempts": result.attempts,
                    "risk_level": impact.risk_level.value,
                },
            )
        except AuditWriteError as e:
            # 审计写入失败：回滚已执行的动作以保持一致性
            try:
                await executor.rollback(result.execution_id)
            except Exception as rollback_err:  # noqa: BLE001
                import logging

                logger = logging.getLogger(__name__)
                logger.warning("rollback_failed_after_audit_error: %s", rollback_err)
            return {"status": "blocked", "reason": f"audit_write_failed_post_exec: {e}"}

        # 登记自动回滚候选
        if result.status == ExecutionStatus.SUCCESS:
            await self.rollback.register(action, result)

        return {"status": result.status.value, "result": result, "impact": impact}


def _to_severity(sev: str) -> SeverityEnum:
    try:
        return SeverityEnum(sev)
    except ValueError:
        return SeverityEnum.MEDIUM


def _record_metric(action: Action, result: ExecutionResult) -> None:
    """写 Prometheus 指标：remediation_success_rate{action_type, executor}。
    此处为弱耦合包装：core.metrics 未就绪时不抛异常。
    """
    try:
        from core import metrics  # type: ignore

        if hasattr(metrics, "remediation_success_rate"):
            labels = {
                "action_type": action.action_type.value,
                "executor": action.action_type.value.split("_", 1)[0],
            }
            is_success = 1 if result.status == ExecutionStatus.SUCCESS else 0
            metrics.remediation_success_rate.labels(**labels).set(is_success)  # type: ignore[attr-defined]
    except (ImportError, AttributeError, TypeError):
        pass  # metrics failure is non-fatal

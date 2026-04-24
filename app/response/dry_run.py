"""【处置Agent·自动化处置】试运行模式处理器。

默认启用。试运行模式下只记录建议动作到 suggested_actions，不调用实际执行器。
切换接口：POST /api/v1/config/execution_mode（需 admin 权限）。
试运行数据保留 7 天。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from executors.base import Action, ExecutionResult, ExecutionStatus

from core.models import ExecutionModeEnum, SuggestedActionResponse


class DryRunManager:
    def __init__(self) -> None:
        self._mode: ExecutionModeEnum = ExecutionModeEnum.DRY_RUN
        self._suggestions: list[SuggestedActionResponse] = []
        self._retention_days: int = 7

    @property
    def is_dry_run(self) -> bool:
        return self._mode == ExecutionModeEnum.DRY_RUN

    @property
    def mode(self) -> ExecutionModeEnum:
        return self._mode

    def set_mode(self, mode: ExecutionModeEnum) -> None:
        self._mode = mode

    def record_suggestion(
        self,
        action: Action,
        risk_level: str = "Low",
        reason: str = "",
    ) -> SuggestedActionResponse:
        suggestion = SuggestedActionResponse(
            suggestion_id=uuid.uuid4().hex,
            incident_id=action.incident_id or "",
            action_type=action.action_type.value,
            target=action.target,
            severity=action.severity,
            risk_level=risk_level,
            reason=reason,
            created_at=datetime.utcnow(),
        )
        self._suggestions.append(suggestion)
        return suggestion

    def make_dry_run_result(self, action: Action) -> ExecutionResult:
        return ExecutionResult(
            execution_id=ExecutionResult.new_id(),
            action_id=action.action_id,
            action_type=action.action_type,
            status=ExecutionStatus.DRY_RUN,
            message=f"[DRY_RUN] would execute {action.action_type.value} on {action.target}",
            rollback_available=False,
        )

    def list_suggestions(
        self,
        incident_id: str | None = None,
        limit: int = 100,
    ) -> list[SuggestedActionResponse]:
        cutoff = datetime.utcnow() - timedelta(days=self._retention_days)
        results = [s for s in self._suggestions if s.created_at >= cutoff]
        if incident_id:
            results = [s for s in results if s.incident_id == incident_id]
        return results[:limit]

    def purge_expired(self) -> int:
        cutoff = datetime.utcnow() - timedelta(days=self._retention_days)
        before = len(self._suggestions)
        self._suggestions = [s for s in self._suggestions if s.created_at >= cutoff]
        return before - len(self._suggestions)

"""【处置Agent·自动化处置】自动回滚管理器。

- 支持回滚：防火墙封禁→解封、账号禁用→启用、阻断名单→移除
- 触发条件：封禁后 30 分钟内无新告警 + 无人工确认 + 未触发关联事件
- 回滚记录写入 rollback_history（此处为内存抽象，生产由 ORM 实现）
- APScheduler 每 5 分钟检查一次
- 人工确认后不再自动回滚；回滚失败发送告警
- 本机制强制开启，不可关闭
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.audit.schemas import AuditActionType
from app.audit.service import AuditService
from executors.base import Action, ActionType, ExecutionResult
from executors.registry import ExecutorRegistry

from ._tmp_schemas import RollbackRecordOut

ROLLBACK_WINDOW_MINUTES = 30
SCHEDULER_INTERVAL_MINUTES = 5

ROLLBACKABLE_ACTIONS = {
    ActionType.FIREWALL_BLOCK_IP,
    ActionType.EDR_DISABLE_ACCOUNT,
}


@dataclass
class RollbackCandidate:
    execution_id: str
    action: Action
    executed_at: datetime
    human_confirmed: bool = False
    last_alert_at: datetime = field(default_factory=datetime.utcnow)
    correlated_incident: bool = False
    rolled_back: bool = False


class RollbackManager:
    def __init__(
        self,
        registry: ExecutorRegistry,
        audit: AuditService,
        window_minutes: int = ROLLBACK_WINDOW_MINUTES,
        alert_callback: Callable[[str], None] | None = None,
    ) -> None:
        self.registry = registry
        self.audit = audit
        self.window_minutes = window_minutes
        self._candidates: dict[str, RollbackCandidate] = {}
        self._history: list[RollbackRecordOut] = []
        self._lock = asyncio.Lock()
        self._alert_callback = alert_callback or (lambda msg: None)

    async def register(self, action: Action, result: ExecutionResult) -> None:
        """处置成功后登记候选项。仅对可回滚动作生效。"""
        if action.action_type not in ROLLBACKABLE_ACTIONS:
            return
        if not result.rollback_available:
            return
        async with self._lock:
            self._candidates[result.execution_id] = RollbackCandidate(
                execution_id=result.execution_id,
                action=action,
                executed_at=datetime.utcnow(),
                last_alert_at=datetime.utcnow(),
            )

    async def mark_human_confirmed(self, execution_id: str) -> None:
        async with self._lock:
            cand = self._candidates.get(execution_id)
            if cand:
                cand.human_confirmed = True

    async def note_new_alert(self, target: str) -> None:
        """当新告警到达时更新关联候选项的 last_alert_at，重置回滚窗口。"""
        async with self._lock:
            for cand in self._candidates.values():
                if cand.action.target == target:
                    cand.last_alert_at = datetime.utcnow()

    async def note_incident_correlated(self, execution_id: str) -> None:
        async with self._lock:
            cand = self._candidates.get(execution_id)
            if cand:
                cand.correlated_incident = True

    async def tick(self) -> list[RollbackRecordOut]:
        """供 APScheduler 每 5 分钟调用。扫描候选项并执行到期回滚。"""
        now = datetime.utcnow()
        due: list[RollbackCandidate] = []
        async with self._lock:
            for cand in list(self._candidates.values()):
                if cand.rolled_back:
                    continue
                if cand.human_confirmed or cand.correlated_incident:
                    continue
                if (now - cand.last_alert_at) >= timedelta(minutes=self.window_minutes):
                    due.append(cand)

        records: list[RollbackRecordOut] = []
        for cand in due:
            records.append(await self._do_rollback(cand, reason="auto-rollback: window expired"))
        return records

    async def rollback_now(self, execution_id: str, reason: str = "manual") -> RollbackRecordOut:
        async with self._lock:
            cand = self._candidates.get(execution_id)
        if not cand:
            raise KeyError(f"no rollback candidate for execution_id={execution_id}")
        return await self._do_rollback(cand, reason=reason)

    async def _do_rollback(self, cand: RollbackCandidate, reason: str) -> RollbackRecordOut:
        executor = self.registry.get(cand.action.action_type)
        triggered_at = datetime.utcnow()
        ok = False
        err: str | None = None
        try:
            if executor is None:
                raise RuntimeError(f"no executor for {cand.action.action_type}")
            ok = await executor.rollback(cand.execution_id)
        except Exception as e:  # noqa: BLE001
            err = repr(e)

        record = RollbackRecordOut(
            rollback_id=uuid.uuid4().hex,
            execution_id=cand.execution_id,
            action_type=cand.action.action_type.value,
            target=cand.action.target,
            status="success" if ok else "failed",
            triggered_at=triggered_at,
            completed_at=datetime.utcnow(),
            reason=reason if ok else (err or "rollback returned false"),
        )
        self._history.append(record)

        try:
            await self.audit.write(
                action_type=AuditActionType.ROLLBACK,
                incident_id=cand.action.incident_id,
                requester=cand.action.requester,
                execution_result=record.status,
                failure_reason=None if ok else record.reason,
                trace_id=cand.action.trace_id,
                extra={
                    "rollback_id": record.rollback_id,
                    "execution_id": cand.execution_id,
                    "action_type": cand.action.action_type.value,
                    "target": cand.action.target,
                    "trigger_reason": reason,
                },
            )
        except Exception as e:  # noqa: BLE001
            # 审计失败必须触发告警，但回滚记录已生成（rollback 本身是安全动作）
            self._alert_callback(f"audit write failed for rollback: {e}")

        async with self._lock:
            cand.rolled_back = ok
            if ok:
                self._candidates.pop(cand.execution_id, None)

        if not ok:
            self._alert_callback(
                f"rollback FAILED execution_id={cand.execution_id} "
                f"action={cand.action.action_type.value} target={cand.action.target} "
                f"reason={record.reason}"
            )
        return record

    def history(self) -> list[RollbackRecordOut]:
        return list(self._history)

    def pending(self) -> list[str]:
        return [eid for eid, c in self._candidates.items() if not c.rolled_back]

"""【处置Agent·自动化处置】EDR 主机处置执行器。

支持：禁用账号 / 启用账号 / 结束进程 / 隔离文件
影响范围检查：服务账号 / 管理员账号 / 活跃会话 / 系统关键进程 / 签名可信
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from .base import (
    Action,
    ActionType,
    BaseExecutor,
    ExecutionResult,
    ExecutionStatus,
    ImpactAssessment,
    ImpactRecommendation,
    RiskLevel,
)

# 命名规则：服务账号通常以 svc_ / sa_ 开头或 _svc 结尾
SERVICE_ACCOUNT_PATTERN = re.compile(r"^(svc|sa)[_-]|[_-]svc$", re.IGNORECASE)

DEFAULT_CRITICAL_PROCESSES: set[str] = {
    "systemd",
    "init",
    "svchost.exe",
    "lsass.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "smss.exe",
    "explorer.exe",
    "sshd",
    "postgres",
}

DEFAULT_ADMIN_ACCOUNTS: set[str] = {"root", "administrator", "admin"}


class EDRClient:
    """EDR 抽象客户端。"""

    async def disable_account(self, username: str) -> bool:
        return True

    async def enable_account(self, username: str) -> bool:
        return True

    async def kill_process(self, host: str, pid: int) -> bool:
        return True

    async def isolate_file(self, host: str, path: str) -> bool:
        return True

    async def has_active_session(self, username: str, within_minutes: int = 5) -> bool:
        return False

    async def process_signature_trusted(self, host: str, pid: int) -> bool:
        return False


class EDRExecutor(BaseExecutor):
    action_types = (
        ActionType.EDR_DISABLE_ACCOUNT,
        ActionType.EDR_ENABLE_ACCOUNT,
        ActionType.EDR_KILL_PROCESS,
        ActionType.EDR_ISOLATE_FILE,
    )

    def __init__(
        self,
        client: EDRClient | None = None,
        critical_processes: Iterable[str] | None = None,
        admin_accounts: Iterable[str] | None = None,
    ) -> None:
        self.client = client or EDRClient()
        self.critical_processes: set[str] = set(critical_processes or DEFAULT_CRITICAL_PROCESSES)
        self.admin_accounts: set[str] = {
            a.lower() for a in (admin_accounts or DEFAULT_ADMIN_ACCOUNTS)
        }
        self._history: dict[str, Action] = {}

    async def check_impact(self, action: Action) -> ImpactAssessment:
        at = action.action_type
        reasons: list[str] = []
        risk = RiskLevel.LOW
        rec = ImpactRecommendation.PROCEED

        if at == ActionType.EDR_DISABLE_ACCOUNT:
            username = action.target
            if username.lower() in self.admin_accounts:
                reasons.append(f"{username} 是管理员账号，禁用将引发高危影响")
                risk = RiskLevel.HIGH
                rec = ImpactRecommendation.ABORT
            if SERVICE_ACCOUNT_PATTERN.search(username):
                reasons.append(f"{username} 命中服务账号命名规则 (svc_*/sa_*/*_svc)")
                if risk != RiskLevel.HIGH:
                    risk = RiskLevel.HIGH
                    rec = ImpactRecommendation.ABORT
            if await self.client.has_active_session(username):
                reasons.append(f"{username} 近5分钟存在活跃会话，禁用将中断用户")
                if risk == RiskLevel.LOW:
                    risk = RiskLevel.MEDIUM
                    rec = ImpactRecommendation.REVIEW

        elif at == ActionType.EDR_KILL_PROCESS:
            proc_name = action.params.get("process_name", "")
            if proc_name in self.critical_processes:
                reasons.append(f"{proc_name} 为系统关键进程")
                risk = RiskLevel.HIGH
                rec = ImpactRecommendation.ABORT
            host = action.params.get("host", "")
            pid = int(action.params.get("pid", 0) or 0)
            if host and pid and await self.client.process_signature_trusted(host, pid):
                reasons.append("进程签名可信，默认转人工审批")
                if risk == RiskLevel.LOW:
                    risk = RiskLevel.MEDIUM
                    rec = ImpactRecommendation.REVIEW

        elif at == ActionType.EDR_ISOLATE_FILE:
            risk = RiskLevel.MEDIUM
            rec = ImpactRecommendation.PROCEED

        return ImpactAssessment(
            risk_level=risk,
            affected_resources=[action.target],
            reasons=reasons,
            recommendation=rec,
        )

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        at = action.action_type

        async def _do() -> ExecutionResult:
            ok = False
            if at == ActionType.EDR_DISABLE_ACCOUNT:
                ok = await self.client.disable_account(action.target)
            elif at == ActionType.EDR_ENABLE_ACCOUNT:
                ok = await self.client.enable_account(action.target)
            elif at == ActionType.EDR_KILL_PROCESS:
                host = action.params.get("host", "")
                pid = int(action.params.get("pid", 0) or 0)
                ok = await self.client.kill_process(host, pid)
            elif at == ActionType.EDR_ISOLATE_FILE:
                host = action.params.get("host", "")
                ok = await self.client.isolate_file(host, action.target)
            exec_id = ExecutionResult.new_id()
            if ok and at == ActionType.EDR_DISABLE_ACCOUNT:
                self._history[exec_id] = action  # 仅账号禁用支持回滚
            return ExecutionResult(
                execution_id=exec_id,
                action_id=action.action_id,
                action_type=at,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"{at.value} target={action.target} ok={ok}",
                rollback_available=(at == ActionType.EDR_DISABLE_ACCOUNT and ok),
                failure_reason=None if ok else "executor returned false",
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        action = self._history.get(execution_id)
        if not action:
            return False
        if action.action_type == ActionType.EDR_DISABLE_ACCOUNT:
            ok = await self.client.enable_account(action.target)
            if ok:
                self._history.pop(execution_id, None)
            return ok
        return False

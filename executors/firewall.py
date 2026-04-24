"""【处置Agent·自动化处置】防火墙封禁执行器。

- 封禁源IP / 解封；支持自动回滚（由 rollback_manager 调度，30min 无新告警自动解封）
- 影响范围检查：内部网段 / 连接数热点 / 业务白名单 IP
"""

from __future__ import annotations

import ipaddress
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

# 业务白名单，实际部署从 system_config 读取
DEFAULT_WHITELIST: set[str] = set()


class FirewallClient:
    """防火墙抽象客户端。测试时可 Mock。"""

    async def block(self, ip: str, reason: str) -> str:
        return f"fw-rule-{ip}"

    async def unblock(self, rule_id: str) -> bool:
        return True

    async def active_connections(self, ip: str) -> int:
        return 0


class FirewallBlockExecutor(BaseExecutor):
    action_types = (ActionType.FIREWALL_BLOCK_IP, ActionType.FIREWALL_UNBLOCK_IP)

    def __init__(
        self,
        client: FirewallClient | None = None,
        whitelist: Iterable[str] | None = None,
        connection_hot_threshold: int = 100,
    ) -> None:
        self.client = client or FirewallClient()
        self.whitelist: set[str] = set(whitelist or DEFAULT_WHITELIST)
        self.connection_hot_threshold = connection_hot_threshold
        # execution_id -> rule_id 用于回滚
        self._rule_index: dict[str, str] = {}

    async def check_impact(self, action: Action) -> ImpactAssessment:
        ip = action.target
        reasons = []
        risk = RiskLevel.LOW
        rec = ImpactRecommendation.PROCEED

        if ip in self.whitelist:
            reasons.append(f"{ip} 在业务白名单中")
            risk = RiskLevel.HIGH
            rec = ImpactRecommendation.ABORT

        try:
            ip_obj = ipaddress.ip_address(ip)
            if ip_obj.is_private:
                reasons.append(f"{ip} 属于内部网段 (RFC1918)")
                # 内部IP封禁风险高，默认需要人工审批
                if risk != RiskLevel.HIGH:
                    risk = RiskLevel.HIGH
                    rec = ImpactRecommendation.REVIEW
        except ValueError:
            reasons.append(f"非法 IP 格式: {ip}")
            return ImpactAssessment(
                risk_level=RiskLevel.HIGH,
                reasons=reasons,
                recommendation=ImpactRecommendation.ABORT,
            )

        conns = await self.client.active_connections(ip)
        if conns > self.connection_hot_threshold:
            reasons.append(f"{ip} 最近1h活跃连接数 {conns} 超阈值 {self.connection_hot_threshold}")
            if risk == RiskLevel.LOW:
                risk = RiskLevel.MEDIUM
                rec = ImpactRecommendation.REVIEW

        return ImpactAssessment(
            risk_level=risk,
            affected_resources=[ip],
            reasons=reasons,
            recommendation=rec,
        )

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        if action.action_type == ActionType.FIREWALL_UNBLOCK_IP:
            return await self._execute_unblock(action)
        return await self._execute_block(action)

    async def _execute_block(self, action: Action) -> ExecutionResult:
        async def _do() -> ExecutionResult:
            rule_id = await self.client.block(
                action.target, reason=f"incident={action.incident_id}"
            )
            exec_id = ExecutionResult.new_id()
            self._rule_index[exec_id] = rule_id
            return ExecutionResult(
                execution_id=exec_id,
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.SUCCESS,
                message=f"blocked {action.target}",
                rollback_available=True,
                extra={"rule_id": rule_id},
            )

        return await self._run_with_retry(_do, action)

    async def _execute_unblock(self, action: Action) -> ExecutionResult:
        async def _do() -> ExecutionResult:
            rule_id = action.params.get("rule_id") or action.target
            ok = await self.client.unblock(rule_id)
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"unblocked rule {rule_id}" if ok else "unblock returned false",
                rollback_available=False,
                extra={"rule_id": rule_id},
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        rule_id = self._rule_index.get(execution_id)
        if not rule_id:
            return False
        ok = await self.client.unblock(rule_id)
        if ok:
            self._rule_index.pop(execution_id, None)
        return ok

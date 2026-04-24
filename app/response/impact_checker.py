"""【处置Agent·自动化处置】影响范围检查逻辑。

所有高风险动作执行前强制调用。检查失败默认阻止执行。
"""

from __future__ import annotations

from executors.base import Action, ImpactAssessment, ImpactRecommendation, RiskLevel
from executors.registry import ExecutorRegistry


class ImpactChecker:
    def __init__(self, registry: ExecutorRegistry) -> None:
        self.registry = registry

    async def check(self, action: Action) -> ImpactAssessment:
        executor = self.registry.get(action.action_type)
        if executor is None:
            return ImpactAssessment(
                risk_level=RiskLevel.HIGH,
                reasons=[f"no executor for {action.action_type}"],
                recommendation=ImpactRecommendation.ABORT,
            )
        return await executor.check_impact(action)

    @staticmethod
    def should_require_approval(
        severity: str,
        destructive: bool,
        impact: ImpactAssessment,
    ) -> bool:
        sev_order = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
        sev_val = sev_order.get(severity, 0)
        if sev_val >= 1 and destructive and impact.risk_level != RiskLevel.LOW:
            return True
        if impact.needs_approval:
            return True
        return False

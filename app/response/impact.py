"""【处置Agent·自动化处置】影响范围检查服务.

统一导出 ImpactChecker，所有高风险动作执行前必须调用 check_impact。
"""

from __future__ import annotations

from executors.base import Action, ImpactAssessment, RiskLevel
from executors.registry import ExecutorRegistry

from .impact_checker import ImpactChecker

__all__ = [
    "ImpactChecker",
    "check_action_impact",
]


def check_action_impact(
    registry: ExecutorRegistry,
    action: Action,
) -> ImpactAssessment:
    """快捷函数：对指定动作执行影响范围检查。

    Args:
        registry: 执行器注册表
        action: 待检查的处置动作

    Returns:
        ImpactAssessment: 影响范围评估结果
    """
    checker = ImpactChecker(registry)
    return ImpactChecker.check(checker, action)  # type: ignore[arg-type]

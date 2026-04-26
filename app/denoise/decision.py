"""处置决策引擎。

【降噪Agent·降噪与事件关联】

根据降噪流水线结果生成四种处置动作之一：
    - suppressed           命中白名单/噪声规则
    - queued               中高危需人工审批
    - escalated            Critical，立即通知
    - auto_remediated      低危自动化（Low + conf≥0.8 + 资产≤Medium + 非核心业务时段）
"""

from __future__ import annotations

from dataclasses import dataclass

from app.denoise.rules.base import RuleContext
from core.models import (
    AssetImportanceEnum,
    DenoiseActionEnum,
    NormalizedAlert,
    SeverityEnum,
)

_CORE_HOURS = {9, 10, 11, 14, 15, 16}


@dataclass
class Decision:
    """处置决策结果。"""

    action: DenoiseActionEnum
    reason: str
    confidence_score: float
    suggested_actions: list[str]


class DecisionEngine:
    """根据告警与降噪结果生成处置动作。"""

    def decide(
        self,
        alert: NormalizedAlert,
        severity_after: SeverityEnum,
        confidence_score: float,
        is_suppressed: bool,
        ctx: RuleContext,
        suppress_reason: str | None = None,
    ) -> Decision:
        """生成处置决策。

        参数:
            alert: 归一化告警
            severity_after: 严重级重算后的等级
            confidence_score: 降噪后综合置信度
            is_suppressed: 是否已被流水线标记为应抑制
            ctx: 规则上下文（用于读取工作时段）
            suppress_reason: 抑制原因（白名单/噪声命中文本）
        """
        if is_suppressed:
            return Decision(
                action=DenoiseActionEnum.SUPPRESSED,
                reason=suppress_reason or "命中白名单或噪声规则",
                confidence_score=confidence_score,
                suggested_actions=["忽略", "记录审计"],
            )

        if severity_after == SeverityEnum.CRITICAL:
            return Decision(
                action=DenoiseActionEnum.ESCALATED,
                reason="Critical 严重级，立即通知值班人员",
                confidence_score=confidence_score,
                suggested_actions=[
                    "立即通知",
                    "生成工单",
                    "准备应急处置预案",
                ],
            )

        if self._auto_remediable(alert, severity_after, confidence_score, ctx):
            return Decision(
                action=DenoiseActionEnum.AUTO_REMEDIATED,
                reason=("低危+高置信度+非核心时段+资产非关键，满足自动化条件"),
                confidence_score=confidence_score,
                suggested_actions=[
                    "封禁源 IP",
                    "工单通知",
                    "30 分钟后自动回滚检查",
                ],
            )

        sev_val = severity_after.value if hasattr(severity_after, "value") else str(severity_after)
        return Decision(
            action=DenoiseActionEnum.QUEUED,
            reason=f"{sev_val} 严重级，进入人工审批队列",
            confidence_score=confidence_score,
            suggested_actions=["审批封禁", "审批禁用账号", "审批结束进程"],
        )

    @staticmethod
    def _auto_remediable(
        alert: NormalizedAlert,
        severity_after: SeverityEnum,
        confidence_score: float,
        ctx: RuleContext,
    ) -> bool:
        """判断是否满足自动化处置的硬性门槛。"""
        if severity_after != SeverityEnum.LOW:
            return False
        if confidence_score < 0.8:
            return False
        if alert.asset_importance in (
            AssetImportanceEnum.CRITICAL,
            AssetImportanceEnum.HIGH,
        ):
            return False
        return alert.occurred_at.hour not in _CORE_HOURS

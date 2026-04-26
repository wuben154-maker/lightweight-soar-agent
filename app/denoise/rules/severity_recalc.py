"""严重级重算规则。

【降噪Agent·降噪与事件关联】

依据资产重要性、业务时段、历史误报率等因素微调严重级，
确保 Critical<5%、High<15% 的分布目标可通过规则控制。
"""

from __future__ import annotations

from typing import Any

from app.denoise.rules.base import BaseRule, RuleContext, RuleOutcome
from core.models import AssetImportanceEnum, NormalizedAlert, SeverityEnum

_SEV_ORDER = [
    SeverityEnum.INFO,
    SeverityEnum.LOW,
    SeverityEnum.MEDIUM,
    SeverityEnum.HIGH,
    SeverityEnum.CRITICAL,
]


def _shift(sev: SeverityEnum, delta: int) -> SeverityEnum:
    """在严重级序列上按 delta 上调或下调。"""
    idx = _SEV_ORDER.index(sev)
    new_idx = max(0, min(len(_SEV_ORDER) - 1, idx + delta))
    return _SEV_ORDER[new_idx]


class SeverityRecalcRule(BaseRule):
    """严重级重算。

    params::

        mode: "asset_upgrade" | "off_hours_downgrade" | "fp_history_downgrade"
        delta: int = 1                  # 上下调等级数，正值升级，负值降级
        target_asset: list[str] = []    # asset_upgrade 模式匹配资产重要性
        fp_rate_above: float = 0.5      # fp_history_downgrade 模式阈值
    """

    rule_type = "severity_recalc"

    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        mode: str = str(self.params.get("mode", "asset_upgrade"))
        delta: int = int(self.params.get("delta", 1))

        if mode == "asset_upgrade":
            targets = {a.lower() for a in self.params.get("target_asset", ["critical"])}
            asset_val = (
                alert.asset_importance.value
                if hasattr(alert.asset_importance, "value")
                else str(alert.asset_importance)
            )
            if asset_val.lower() in targets:
                new_sev = _shift(alert.severity, delta)
                if new_sev != alert.severity:
                    sev_before = (
                        alert.severity.value
                        if hasattr(alert.severity, "value")
                        else str(alert.severity)
                    )
                    sev_after = new_sev.value if hasattr(new_sev, "value") else str(new_sev)
                    return RuleOutcome(
                        hits=[
                            self.make_hit(
                                f"资产重要性={asset_val}，严重级 " f"{sev_before}→{sev_after}",
                                delta=delta,
                            )
                        ],
                        severity_override=new_sev,
                    )
            return RuleOutcome()

        if mode == "off_hours_downgrade":
            h = alert.occurred_at.hour
            start, end = ctx.working_hours
            off_hours = h < start or h >= end
            low_asset = alert.asset_importance in (
                AssetImportanceEnum.LOW,
                AssetImportanceEnum.MEDIUM,
            )
            if off_hours and low_asset:
                new_sev = _shift(alert.severity, -abs(delta))
                if new_sev != alert.severity:
                    sev_before = (
                        alert.severity.value
                        if hasattr(alert.severity, "value")
                        else str(alert.severity)
                    )
                    sev_after = new_sev.value if hasattr(new_sev, "value") else str(new_sev)
                    return RuleOutcome(
                        hits=[
                            self.make_hit(
                                f"非工作时段(h={h}) + 低资产，严重级 " f"{sev_before}→{sev_after}"
                            )
                        ],
                        severity_override=new_sev,
                    )
            return RuleOutcome()

        if mode == "fp_history_downgrade":
            threshold = float(self.params.get("fp_rate_above", 0.5))
            rule_metrics: dict[str, Any] = ctx.state.get("rule_metrics", {})
            metric = rule_metrics.get(alert.rule_name)
            if metric and metric.get("false_positive_rate", 0.0) >= threshold:
                new_sev = _shift(alert.severity, -abs(delta))
                return RuleOutcome(
                    hits=[
                        self.make_hit(
                            f"规则 {alert.rule_name} 历史误报率 "
                            f"{metric['false_positive_rate']:.2f}≥{threshold}，降级"
                        )
                    ],
                    severity_override=new_sev,
                )
        return RuleOutcome()

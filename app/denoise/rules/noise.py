"""噪声抑制规则。

【降噪Agent·降噪与事件关联】

涵盖：1 小时内超过 N 次相同告警的高频噪声、低置信度告警、已知误报规则签名。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.denoise._tmp_schemas import NormalizedAlert
from app.denoise.rules.base import BaseRule, RuleContext, RuleOutcome


class NoiseSuppressionRule(BaseRule):
    """噪声抑制。

    params::

        mode: "high_freq" | "low_confidence" | "known_fp"
        window_minutes: int = 60       # high_freq 模式使用
        threshold: int = 100           # high_freq 模式使用
        confidence_below: float = 0.3  # low_confidence 模式使用
        fp_rule_names: list[str] = []  # known_fp 模式使用
    """

    rule_type = "noise"

    _STATE_KEY = "__noise_counter__"

    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        mode: str = str(self.params.get("mode", "low_confidence"))

        if mode == "high_freq":
            return self._apply_high_freq(alert, ctx)
        if mode == "low_confidence":
            return self._apply_low_confidence(alert)
        if mode == "known_fp":
            return self._apply_known_fp(alert)
        return RuleOutcome()

    def _apply_high_freq(
        self, alert: NormalizedAlert, ctx: RuleContext
    ) -> RuleOutcome:
        window: int = int(self.params.get("window_minutes", 60))
        threshold: int = int(self.params.get("threshold", 100))
        counter: dict[str, Any] = ctx.state.setdefault(self._STATE_KEY, {})

        key = f"{alert.rule_name}|{alert.hostname}"
        bucket = counter.get(key)
        cutoff = ctx.now - timedelta(minutes=window)

        if bucket is None or bucket["window_start"] < cutoff:
            counter[key] = {"window_start": alert.occurred_at, "count": 1}
            return RuleOutcome()

        bucket["count"] += 1
        if bucket["count"] > threshold:
            return RuleOutcome(
                hits=[
                    self.make_hit(
                        f"{window} 分钟内出现 {bucket['count']} 次同类告警，超过阈值 {threshold}",
                        count=bucket["count"],
                        threshold=threshold,
                    )
                ],
                suppress=True,
            )
        return RuleOutcome()

    def _apply_low_confidence(self, alert: NormalizedAlert) -> RuleOutcome:
        threshold = float(self.params.get("confidence_below", 0.3))
        if alert.confidence < threshold:
            return RuleOutcome(
                hits=[
                    self.make_hit(
                        f"告警置信度 {alert.confidence:.2f} 低于阈值 {threshold:.2f}",
                        confidence=alert.confidence,
                    )
                ],
                suppress=True,
            )
        return RuleOutcome()

    def _apply_known_fp(self, alert: NormalizedAlert) -> RuleOutcome:
        fp = {r.lower() for r in self.params.get("fp_rule_names", [])}
        if alert.rule_name and alert.rule_name.lower() in fp:
            return RuleOutcome(
                hits=[
                    self.make_hit(
                        f"命中规则 {alert.rule_name} 已登记为已知误报签名"
                    )
                ],
                suppress=True,
            )
        return RuleOutcome()

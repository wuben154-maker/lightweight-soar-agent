"""聚合规则。

【降噪Agent·降噪与事件关联】

15 分钟内相同主机/用户 + 攻击阶段的告警聚合为同一批次。聚合后提供
aggregated_into 批次 ID，由事件关联模块进一步生成 SecurityIncident。
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from app.denoise._tmp_schemas import NormalizedAlert
from app.denoise.rules.base import BaseRule, RuleContext, RuleOutcome


def compute_aggregation_key(
    alert: NormalizedAlert, window_minutes: int = 15
) -> str:
    """主机/用户 + 攻击阶段 + 时间窗。"""
    ts = alert.occurred_at
    bucket_minute = (ts.minute // window_minutes) * window_minutes
    bucket = ts.replace(minute=bucket_minute, second=0, microsecond=0).isoformat()
    ident = alert.hostname or alert.username or "unknown"
    stage = alert.attack_stage or alert.threat_category or "generic"
    raw = f"{ident}|{stage}|{bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class AggregationRule(BaseRule):
    """时间窗聚合规则。

    params::

        window_minutes: int = 15
        min_batch_size: int = 1      # 聚合批次起算阈值
    """

    rule_type = "aggregation"

    _STATE_KEY = "__agg_cache__"

    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        window: int = int(self.params.get("window_minutes", 15))
        key = compute_aggregation_key(alert, window)
        cache: dict[str, Any] = ctx.state.setdefault(self._STATE_KEY, {})

        cutoff = ctx.now - timedelta(minutes=window)
        expired = [k for k, v in cache.items() if v["first_seen"] < cutoff]
        for k in expired:
            cache.pop(k, None)

        batch = cache.get(key)
        if batch is None:
            batch = {"first_seen": alert.occurred_at, "members": [alert.alert_id]}
            cache[key] = batch
            return RuleOutcome(
                aggregated_into=key,
                hits=[self.make_hit("聚合批次首条告警", aggregation_key=key)],
            )

        batch["members"].append(alert.alert_id)
        return RuleOutcome(
            aggregated_into=key,
            hits=[
                self.make_hit(
                    f"并入 {window} 分钟聚合批次 (size={len(batch['members'])})",
                    aggregation_key=key,
                    batch_size=len(batch["members"]),
                )
            ],
        )

"""去重规则。

【降噪Agent·降噪与事件关联】

5 分钟滑动时间窗内，相同 dedupe_key 只保留第一条，其余标记为重复并 suppressed。
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from app.denoise.rules.base import BaseRule, RuleContext, RuleOutcome
from core.models import NormalizedAlert


def compute_dedupe_key(alert: NormalizedAlert, window_minutes: int = 5) -> str:
    """计算 dedupe_key。

    公式：hash(src_ip + dst_ip + threat_category + rule_name + time_window)
    time_window 为 occurred_at 向下取整到 window_minutes 的时间桶，保证同一窗口
    内 key 相同。
    """
    ts = alert.occurred_at
    bucket_minute = (ts.minute // window_minutes) * window_minutes
    bucket = ts.replace(minute=bucket_minute, second=0, microsecond=0).isoformat()
    raw = "|".join(
        [
            alert.src_ip or "",
            alert.dst_ip or "",
            alert.threat_category or "",
            alert.rule_name or "",
            bucket,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class DeduplicationRule(BaseRule):
    """5 分钟窗内去重。

    params::

        window_minutes: int = 5
    """

    rule_type = "dedup"

    _STATE_KEY = "__dedup_cache__"

    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        window: int = int(self.params.get("window_minutes", 5))
        key = compute_dedupe_key(alert, window)
        cache: dict[str, Any] = ctx.state.setdefault(self._STATE_KEY, {})

        # Use alert.occurred_at for expiry calculation to avoid false expiration
        # when wall-clock time (ctx.now) is far ahead of alert timestamps
        alert_time = alert.occurred_at
        cutoff = alert_time - timedelta(minutes=window)
        expired = [k for k, v in cache.items() if v["first_seen"] < cutoff]
        for k in expired:
            cache.pop(k, None)

        if key in cache:
            cache[key]["count"] += 1
            return RuleOutcome(
                hits=[
                    self.make_hit(
                        f"{window} 分钟内重复告警 (dedupe_key={key[:8]})",
                        dedupe_key=key,
                        count=cache[key]["count"],
                    )
                ],
                is_duplicate=True,
                suppress=True,
            )

        cache[key] = {"first_seen": alert.occurred_at, "count": 1}
        return RuleOutcome(hits=[self.make_hit("首次出现，登记 dedupe_key", dedupe_key=key)])

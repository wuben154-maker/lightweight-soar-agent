"""规则效果指标记录器。

【降噪Agent·降噪与事件关联】

对接 rule_metrics 表/内存结构，累计每条规则的：
    - hit_count 命中次数
    - false_positive_count 人工修正次数
    - average_confidence 平均置信度
保留最近 90 天数据，每日由外部调度器调用 rollover() 归档。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock
from typing import Any


@dataclass
class RuleMetric:
    """单条规则的累计指标。"""

    rule_id: str
    rule_name: str
    hit_count: int = 0
    false_positive_count: int = 0
    sum_confidence: float = 0.0
    last_hit_at: datetime | None = None

    @property
    def average_confidence(self) -> float:
        """平均置信度。"""
        return self.sum_confidence / self.hit_count if self.hit_count else 0.0

    @property
    def false_positive_rate(self) -> float:
        """误报率 = 人工修正次数 / 命中次数。"""
        return (
            self.false_positive_count / self.hit_count if self.hit_count else 0.0
        )

    def as_dict(self) -> dict[str, Any]:
        """序列化为字典（供 API/持久化使用）。"""
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "hit_count": self.hit_count,
            "false_positive_count": self.false_positive_count,
            "average_confidence": round(self.average_confidence, 4),
            "false_positive_rate": round(self.false_positive_rate, 4),
            "last_hit_at": self.last_hit_at.isoformat()
            if self.last_hit_at
            else None,
        }


class MetricsRecorder:
    """线程安全的规则指标记录器。

    对接持久层可通过 flush_to_db 回调函数注入。
    """

    def __init__(self, retention_days: int = 90) -> None:
        self._metrics: dict[str, RuleMetric] = {}
        self._archive: list[dict[str, Any]] = []
        self._lock = Lock()
        self.retention_days = retention_days

    def record_hit(
        self,
        rule_id: str,
        rule_name: str,
        confidence: float,
        at: datetime | None = None,
    ) -> None:
        """记录一次规则命中。"""
        with self._lock:
            m = self._metrics.get(rule_id)
            if m is None:
                m = RuleMetric(rule_id=rule_id, rule_name=rule_name)
                self._metrics[rule_id] = m
            m.hit_count += 1
            m.sum_confidence += confidence
            m.last_hit_at = at or datetime.utcnow()

    def record_false_positive(self, rule_id: str) -> None:
        """记录一次人工标注的误报修正。"""
        with self._lock:
            m = self._metrics.get(rule_id)
            if m is not None:
                m.false_positive_count += 1

    def snapshot(self) -> list[dict[str, Any]]:
        """导出当前指标视图。"""
        with self._lock:
            return [m.as_dict() for m in self._metrics.values()]

    def as_state_map(self) -> dict[str, dict[str, Any]]:
        """返回以 rule_name 为键的视图，供严重级重算规则读取。"""
        with self._lock:
            return {
                m.rule_name: {
                    "false_positive_rate": m.false_positive_rate,
                    "hit_count": m.hit_count,
                }
                for m in self._metrics.values()
            }

    def rollover(self, now: datetime | None = None) -> int:
        """把当前窗口的指标归档到 archive，同时清理超过保留期的数据。"""
        now = now or datetime.utcnow()
        cutoff = now - timedelta(days=self.retention_days)
        with self._lock:
            for m in self._metrics.values():
                entry = m.as_dict()
                entry["archived_at"] = now.isoformat()
                self._archive.append(entry)
            before = len(self._archive)
            self._archive = [
                e
                for e in self._archive
                if datetime.fromisoformat(e["archived_at"]) >= cutoff
            ]
            return before - len(self._archive)

    @property
    def archive(self) -> list[dict[str, Any]]:
        """只读归档视图。"""
        return list(self._archive)


def schedule_daily_rollover(
    recorder: "MetricsRecorder",
    scheduler: Any,
    hour: int = 2,
    minute: int = 0,
) -> Any:
    """把 rollover 注册为每日 02:00 的 APScheduler 定时任务。

    契约要求：rule_metrics 每日 02:00 异步更新，保留 90 天，不阻塞主流程。

    参数:
        recorder: MetricsRecorder 实例
        scheduler: APScheduler 的 AsyncIOScheduler / BackgroundScheduler
        hour/minute: 触发时刻（默认 02:00 本地时间）

    返回:
        Job 对象，可用于 remove。
    """
    from apscheduler.triggers.cron import CronTrigger  # type: ignore

    def _run() -> None:
        recorder.rollover()

    return scheduler.add_job(
        _run,
        trigger=CronTrigger(hour=hour, minute=minute),
        id="denoise_rule_metrics_daily_rollover",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

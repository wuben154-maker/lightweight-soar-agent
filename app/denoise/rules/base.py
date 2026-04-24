"""降噪规则抽象基类。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.denoise._tmp_schemas import NormalizedAlert, RuleHit, Severity


@dataclass
class RuleContext:
    """规则执行上下文。

    - now: 当前时间，用于时间窗计算（便于测试注入）
    - state: 跨规则共享的可变状态，如去重缓存
    - history: 可选的历史告警切片，供聚合/噪声规则使用
    - working_hours: 工作时段 (start_hour, end_hour)
    """

    now: datetime
    state: dict[str, Any] = field(default_factory=dict)
    history: list[NormalizedAlert] = field(default_factory=list)
    working_hours: tuple[int, int] = (9, 18)


@dataclass
class RuleOutcome:
    """规则执行输出。

    - hits: 本次命中的规则列表
    - suppress: 是否立刻终止流水线并标记 suppressed
    - aggregated_into: 被聚合到的批次 ID
    - severity_override: 严重级重算后的新严重级
    - is_duplicate: 是否被去重丢弃
    - confidence_delta: 对置信度的调整量（累加）
    """

    hits: list[RuleHit] = field(default_factory=list)
    suppress: bool = False
    aggregated_into: Optional[str] = None
    severity_override: Optional[Severity] = None
    is_duplicate: bool = False
    confidence_delta: float = 0.0


class BaseRule(ABC):
    """所有降噪规则的抽象基类。"""

    #: 规则类型，取值: whitelist/dedup/aggregation/noise/severity_recalc
    rule_type: str = ""

    def __init__(
        self,
        rule_id: str,
        name: str,
        enabled: bool = True,
        confidence: float = 1.0,
        params: Optional[dict[str, Any]] = None,
    ) -> None:
        self.rule_id = rule_id
        self.name = name
        self.enabled = enabled
        self.confidence = confidence
        self.params = params or {}

    @abstractmethod
    def apply(self, alert: NormalizedAlert, ctx: RuleContext) -> RuleOutcome:
        """对单条告警执行规则判定，返回 RuleOutcome。"""

    def make_hit(self, reason: str, **metadata: Any) -> RuleHit:
        """便捷地构造 RuleHit。"""
        return RuleHit(
            rule_id=self.rule_id,
            rule_name=self.name,
            rule_type=self.rule_type,
            reason=reason,
            confidence=self.confidence,
            metadata=metadata,
        )

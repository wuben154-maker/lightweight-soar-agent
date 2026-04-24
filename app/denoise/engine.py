"""降噪规则引擎 —— 按固定顺序执行五阶段流水线。

【降噪Agent·降噪与事件关联】

流水线顺序（强制）：
    白名单 → 去重 → 聚合 → 噪声抑制 → 严重级重算 → 处置决策

特性：
    - 每一步的命中结果都写入 DenoiseResult.matched_rules，保障 100% 可解释
    - 所有命中同步更新 MetricsRecorder，供统计与规则反馈
    - 整条流水线有 P95 耗时指标 denoise.pipeline.duration_ms
    - 任意白名单/去重/噪声规则命中时立即终止后续阶段，避免无用计算
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Iterable, Optional

from app.denoise._compat import get_logger, observe_duration
from app.denoise.decision import DecisionEngine
from app.denoise.metrics_recorder import MetricsRecorder
from app.denoise._tmp_schemas import (
    ActionType,
    DenoiseResult,
    NormalizedAlert,
    RuleHit,
    Severity,
)
from app.denoise.rule_loader import LoadedRuleSet, RuleLoader
from app.denoise.rules.aggregation import AggregationRule, compute_aggregation_key
from app.denoise.rules.base import BaseRule, RuleContext
from app.denoise.rules.dedup import DeduplicationRule, compute_dedupe_key


class DenoiseEngine:
    """降噪规则引擎。

    用法::

        loader = RuleLoader("app/denoise/baseline_rules.yaml")
        engine = DenoiseEngine(loader=loader)
        result = engine.process(alert)
    """

    PIPELINE = ("whitelist", "dedup", "aggregation", "noise", "severity_recalc")

    def __init__(
        self,
        loader: RuleLoader,
        metrics: Optional[MetricsRecorder] = None,
        decision: Optional[DecisionEngine] = None,
        working_hours: tuple[int, int] = (9, 18),
    ) -> None:
        self.loader = loader
        self.metrics = metrics or MetricsRecorder()
        self.decision = decision or DecisionEngine()
        self.working_hours = working_hours
        self._logger = get_logger("denoise.engine")
        self._shared_state: dict[str, object] = {}

    def process(
        self,
        alert: NormalizedAlert,
        now: Optional[datetime] = None,
    ) -> DenoiseResult:
        """对单条告警执行完整降噪流水线，返回 DenoiseResult。"""
        start = time.perf_counter()
        _, ruleset = self.loader.reload_if_changed()
        ctx = self._build_context(now)

        matched: list[RuleHit] = []
        suppressed = False
        suppress_reason: Optional[str] = None
        is_duplicate = False
        aggregated_into: Optional[str] = None
        severity_before = alert.severity
        severity_after = alert.severity
        confidence_delta = 0.0

        dedupe_key = compute_dedupe_key(alert)
        correlation_key = compute_aggregation_key(alert)

        labels = {"trace_id": alert.trace_id, "source": alert.source_type}
        with observe_duration("denoise.pipeline.duration_ms", labels):
            for stage in self.PIPELINE:
                rules = ruleset.by_type(stage)
                if not rules:
                    continue
                stage_result = self._run_stage(stage, rules, alert, ctx)
                matched.extend(stage_result["hits"])
                confidence_delta += stage_result["confidence_delta"]

                if stage == "dedup" and stage_result["is_duplicate"]:
                    is_duplicate = True
                    suppressed = True
                    suppress_reason = self._first_reason(stage_result["hits"])
                    break
                if stage == "aggregation" and stage_result["aggregated_into"]:
                    aggregated_into = stage_result["aggregated_into"]
                if stage_result["severity_override"]:
                    severity_after = stage_result["severity_override"]
                if stage_result["suppress"]:
                    suppressed = True
                    suppress_reason = self._first_reason(stage_result["hits"])
                    break

        for hit in matched:
            self.metrics.record_hit(hit.rule_id, hit.rule_name, hit.confidence)

        confidence_score = _clip(alert.confidence + confidence_delta, 0.0, 1.0)

        decision = self.decision.decide(
            alert=alert,
            severity_after=severity_after,
            confidence_score=confidence_score,
            is_suppressed=suppressed,
            ctx=ctx,
            suppress_reason=suppress_reason,
        )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        result = DenoiseResult(
            alert_id=alert.alert_id,
            trace_id=alert.trace_id,
            action=decision.action,
            reason=decision.reason,
            matched_rules=matched,
            confidence_score=confidence_score,
            suggested_actions=decision.suggested_actions,
            dedupe_key=dedupe_key,
            correlation_key=correlation_key,
            aggregated_into=aggregated_into,
            severity_before=severity_before,
            severity_after=severity_after,
            processing_ms=elapsed_ms,
            is_suppressed=suppressed or decision.action == ActionType.SUPPRESSED,
        )
        self._logger.info(
            "denoise.done alert_id=%s action=%s matched=%d duration_ms=%.2f trace_id=%s",
            alert.alert_id,
            result.action.value,
            len(matched),
            elapsed_ms,
            alert.trace_id,
        )
        return result

    def process_many(
        self, alerts: Iterable[NormalizedAlert]
    ) -> list[DenoiseResult]:
        """批量处理告警，复用共享状态（去重/聚合缓存）。"""
        return [self.process(a) for a in alerts]

    def replay(self, alert: NormalizedAlert) -> DenoiseResult:
        """调试用：使用独立状态重放单条告警的降噪流程。"""
        saved = self._shared_state
        self._shared_state = {}
        try:
            return self.process(alert)
        finally:
            self._shared_state = saved

    def current_ruleset(self) -> LoadedRuleSet:
        """返回当前加载的规则集快照。"""
        _, snap = self.loader.reload_if_changed()
        return snap

    def _build_context(self, now: Optional[datetime]) -> RuleContext:
        ctx = RuleContext(
            now=now or datetime.utcnow(),
            state=self._shared_state,
            working_hours=self.working_hours,
        )
        ctx.state.setdefault("rule_metrics", self.metrics.as_state_map())
        return ctx

    @staticmethod
    def _run_stage(
        stage: str,
        rules: list[BaseRule],
        alert: NormalizedAlert,
        ctx: RuleContext,
    ) -> dict[str, object]:
        hits: list[RuleHit] = []
        suppress = False
        is_duplicate = False
        aggregated_into: Optional[str] = None
        severity_override: Optional[Severity] = None
        confidence_delta = 0.0

        for rule in rules:
            outcome = rule.apply(alert, ctx)
            if outcome.hits:
                hits.extend(outcome.hits)
            if outcome.suppress:
                suppress = True
            if outcome.is_duplicate:
                is_duplicate = True
            if outcome.aggregated_into:
                aggregated_into = outcome.aggregated_into
            if outcome.severity_override:
                severity_override = outcome.severity_override
            confidence_delta += outcome.confidence_delta
            if outcome.suppress or outcome.is_duplicate:
                break
        return {
            "hits": hits,
            "suppress": suppress,
            "is_duplicate": is_duplicate,
            "aggregated_into": aggregated_into,
            "severity_override": severity_override,
            "confidence_delta": confidence_delta,
        }

    @staticmethod
    def _first_reason(hits: list[RuleHit]) -> Optional[str]:
        return hits[0].reason if hits else None


def _clip(x: float, lo: float, hi: float) -> float:
    """钳位到 [lo, hi]。"""
    return max(lo, min(hi, x))

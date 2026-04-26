"""降噪调试与管理 API。

【降噪Agent·降噪与事件关联】

路由:
    GET  /api/v1/denoise/rules              列出当前规则集
    PATCH /api/v1/denoise/rules/{id}       动态启用/禁用规则（临时生效，重启后以 YAML 为准）
    POST /api/v1/denoise/rules/reload      强制重载 YAML 规则
    GET  /api/v1/denoise/rules/reload-metrics  热更新监控指标
    POST /api/v1/denoise/rules/test        针对单条告警重放降噪流程
    GET  /api/v1/denoise/metrics            查看规则效果指标
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from app.denoise.engine import DenoiseEngine
from app.denoise.rule_loader import RuleLoader, get_reload_metrics
from core.models import DenoiseResult, NormalizedAlert

router = APIRouter(prefix="/api/v1/denoise", tags=["denoise"])


_engine_singleton: DenoiseEngine | None = None


def configure_engine(engine: DenoiseEngine) -> None:
    """由应用启动入口注入引擎实例。"""
    global _engine_singleton
    _engine_singleton = engine


def get_engine() -> DenoiseEngine:
    """FastAPI 依赖：返回已配置的 DenoiseEngine。"""
    if _engine_singleton is None:
        raise HTTPException(status_code=503, detail="降噪引擎未初始化")
    return _engine_singleton


class RuleSummary(BaseModel):
    """规则摘要 DTO。"""

    rule_id: str
    name: str
    rule_type: str
    enabled: bool
    confidence: float
    params: dict[str, Any] = Field(default_factory=dict)


class RulePatchRequest(BaseModel):
    """动态修改规则（临时生效）。"""

    enabled: bool | None = None


class ReloadMetrics(BaseModel):
    """热更新监控指标。"""

    reload_count: int = 0
    reload_success_count: int = 0
    reload_failure_count: int = 0
    last_reload_at: str | None = None
    last_reload_duration_ms: float = 0.0
    last_error: str | None = None
    consecutive_failures: int = 0
    is_enabled: bool = True


class RuleTestRequest(BaseModel):
    """单条告警重放请求。"""

    alert: NormalizedAlert


@router.get("/rules", response_model=list[RuleSummary])
def list_rules(engine: DenoiseEngine = Depends(get_engine)) -> list[RuleSummary]:
    """列出当前加载的规则集。"""
    ruleset = engine.current_ruleset()
    return [
        RuleSummary(
            rule_id=r.rule_id,
            name=r.name,
            rule_type=r.rule_type,
            enabled=r.enabled,
            confidence=r.confidence,
            params=r.params,
        )
        for r in ruleset.rules
    ]


@router.patch("/rules/{rule_id}", response_model=RuleSummary)
def patch_rule(
    rule_id: str,
    req: RulePatchRequest,
    engine: DenoiseEngine = Depends(get_engine),
) -> RuleSummary:
    """动态启用/禁用规则（临时生效，重启后以 YAML 为准）。"""
    ruleset = engine.current_ruleset()
    target = None
    for r in ruleset.rules:
        if r.rule_id == rule_id:
            target = r
            break
    if target is None:
        raise HTTPException(status_code=404, detail=f"规则 {rule_id} 不存在")

    if req.enabled is not None:
        target.enabled = req.enabled

    return RuleSummary(
        rule_id=target.rule_id,
        name=target.name,
        rule_type=target.rule_type,
        enabled=target.enabled,
        confidence=target.confidence,
        params=target.params,
    )


@router.post("/rules/reload")
def reload_rules(
    engine: DenoiseEngine = Depends(get_engine),
) -> dict[str, Any]:
    """强制重新加载规则文件（热更新）。"""
    loader: RuleLoader = engine.loader
    try:
        snapshot = loader.force_reload()
        return {
            "reloaded": True,
            "version": snapshot.version,
            "rule_count": len(snapshot.rules),
            "source": str(snapshot.source_path) if snapshot.source_path else "",
            "reload_metrics": get_reload_metrics(),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"热更新失败: {exc}")


@router.get("/rules/reload-metrics", response_model=ReloadMetrics)
def reload_metrics() -> ReloadMetrics:
    """返回热更新监控指标。"""
    m = get_reload_metrics()
    engine = _engine_singleton
    is_enabled = engine.loader.is_enabled if engine else True
    return ReloadMetrics(
        reload_count=m["reload_count"],
        reload_success_count=m["reload_success_count"],
        reload_failure_count=m["reload_failure_count"],
        last_reload_at=m["last_reload_at"],
        last_reload_duration_ms=m["last_reload_duration_ms"],
        last_error=m["last_error"],
        consecutive_failures=m["consecutive_failures"],
        is_enabled=is_enabled,
    )


@router.post("/rules/test", response_model=DenoiseResult)
def test_rule_flow(
    req: RuleTestRequest,
    engine: DenoiseEngine = Depends(get_engine),
) -> DenoiseResult:
    """重放单条告警的降噪流程（不影响主引擎缓存）。"""
    return engine.replay(req.alert)


@router.get("/metrics")
def get_metrics(
    engine: DenoiseEngine = Depends(get_engine),
) -> list[dict[str, Any]]:
    """返回规则命中/误报指标快照。"""
    return engine.metrics.snapshot()
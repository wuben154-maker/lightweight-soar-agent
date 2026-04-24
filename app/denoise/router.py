"""降噪调试与管理 API。

【降噪Agent·降噪与事件关联】

路由:
    GET  /api/v1/denoise/rules              列出当前规则集
    POST /api/v1/denoise/rules/reload       强制重载 YAML 规则
    POST /api/v1/denoise/rules/test         针对单条告警重放降噪流程
    GET  /api/v1/denoise/metrics            查看规则效果指标
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.denoise.engine import DenoiseEngine
from app.denoise._tmp_schemas import DenoiseResult, NormalizedAlert
from app.denoise.rule_loader import RuleLoader


router = APIRouter(prefix="/api/v1/denoise", tags=["denoise"])


_engine_singleton: Optional[DenoiseEngine] = None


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


@router.post("/rules/reload")
def reload_rules(
    engine: DenoiseEngine = Depends(get_engine),
) -> dict[str, Any]:
    """强制重新加载规则文件（热更新）。"""
    loader: RuleLoader = engine.loader
    snapshot = loader.load(force=True)
    return {
        "reloaded": True,
        "version": snapshot.version,
        "rule_count": len(snapshot.rules),
        "source": str(snapshot.source_path) if snapshot.source_path else "",
    }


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

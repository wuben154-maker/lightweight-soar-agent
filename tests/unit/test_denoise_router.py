"""降噪与事件关联 HTTP 路由测试。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.denoise import router as denoise_router_mod
from app.denoise.engine import DenoiseEngine
from app.denoise.rule_loader import RuleLoader
from core.models import (
    AssetImportanceEnum,
    NormalizedAlert,
    SeverityEnum,
)
from app.incident import router as incident_router_mod
from app.incident.correlation_engine import CorrelationEngine
from app.incident.service import IncidentService


RULES_YAML = (
    Path(__file__).resolve().parents[2]
    / "app"
    / "denoise"
    / "baseline_rules.yaml"
)


@pytest.fixture
def client() -> TestClient:
    """构造带降噪/事件关联路由的测试 FastAPI 应用。"""
    engine = DenoiseEngine(loader=RuleLoader(RULES_YAML))
    service = IncidentService(engine=CorrelationEngine())
    denoise_router_mod.configure_engine(engine)
    incident_router_mod.configure_service(service)
    app = FastAPI()
    app.include_router(denoise_router_mod.router)
    app.include_router(incident_router_mod.router)
    return TestClient(app)


def _alert_payload() -> dict:
    return NormalizedAlert(
        alert_id="api-1",
        trace_id="t-api",
        source_type="EDR",
        occurred_at=datetime(2026, 4, 24, 10, 0, 0),
        hostname="host-1",
        src_ip="10.0.100.5",
        dst_ip="10.0.100.6",
        threat_category="exploit",
        rule_name="r1",
        severity=SeverityEnum.MEDIUM,
        confidence=0.7,
        asset_importance=AssetImportanceEnum.MEDIUM,
        attack_stage="exploitation",
    ).model_dump(mode="json")


def test_list_rules(client: TestClient) -> None:
    r = client.get("/api/v1/denoise/rules")
    assert r.status_code == 200
    body = r.json()
    assert len(body) >= 20
    assert {"rule_id", "name", "rule_type"} <= body[0].keys()


def test_reload_rules(client: TestClient) -> None:
    r = client.post("/api/v1/denoise/rules/reload")
    assert r.status_code == 200
    assert r.json()["reloaded"] is True


def test_test_rule_flow(client: TestClient) -> None:
    r = client.post("/api/v1/denoise/rules/test", json={"alert": _alert_payload()})
    assert r.status_code == 200
    body = r.json()
    assert "action" in body
    assert "matched_rules" in body


def test_metrics_endpoint(client: TestClient) -> None:
    client.post("/api/v1/denoise/rules/test", json={"alert": _alert_payload()})
    r = client.get("/api/v1/denoise/metrics")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_list_incidents(client: TestClient) -> None:
    r = client.get("/api/v1/incidents")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_list_patterns(client: TestClient) -> None:
    r = client.get("/api/v1/incidents/patterns")
    assert r.status_code == 200
    body = r.json()
    assert len(body) >= 5
    assert "pattern_id" in body[0]


def test_get_incident_404(client: TestClient) -> None:
    r = client.get("/api/v1/incidents/does-not-exist")
    assert r.status_code == 404


def test_engine_not_configured_returns_503() -> None:
    """未注入 engine 时应返回 503（契约要求）。"""
    denoise_router_mod._engine_singleton = None
    incident_router_mod._service_singleton = None
    app = FastAPI()
    app.include_router(denoise_router_mod.router)
    app.include_router(incident_router_mod.router)
    c = TestClient(app)
    assert c.get("/api/v1/denoise/rules").status_code == 503
    assert c.get("/api/v1/incidents").status_code == 503


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

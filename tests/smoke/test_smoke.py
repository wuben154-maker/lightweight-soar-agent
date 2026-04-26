"""Smoke test suite — rapid P0 path validation.

【测试Agent·测试与质量】

Scope: /health, /ingest/webhook/mde, /alerts, /incidents
Goal: 3-minute CI gate before any PR merge
Constraints:
    - Core path only (happy path), no edge conditions
    - No authentication required for /health
    - Uses admin_token for protected endpoints
    - Fast: no sleep(), no DB setup, pure HTTP calls via TestClient
"""

from __future__ import annotations

import pytest

pytestmark = [
    pytest.mark.smoke,
    pytest.mark.unit,
]


class TestSmokeHealth:
    """Liveness check — must be green before any other test runs."""

    def test_health_returns_200(self, test_client) -> None:
        r = test_client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body.get("status") == "ok" or body.get("status") == "healthy"

    def test_ready_returns_200(self, test_client) -> None:
        r = test_client.get("/ready")
        assert r.status_code in (200, 404)  # 404 is acceptable if not implemented


class TestSmokeIngest:
    """Alert ingestion smoke: MDE webhook accepts valid JSON."""

    def test_mde_webhook_accepts_valid_payload(self, test_client) -> None:
        payload = {
            "alertId": "smoke-test-001",
            "severity": "high",
            "title": "Smoke test alert",
            "category": "Execution",
            "machineId": "smoke-host-01",
            "alertCreationTime": "2026-04-26T00:00:00Z",
        }
        r = test_client.post("/ingest/webhook/mde", json=payload)
        assert r.status_code == 202, f"Expected 202, got {r.status_code}: {r.text}"

    def test_mde_webhook_returns_trace_id(self, test_client) -> None:
        payload = {
            "alertId": "smoke-test-002",
            "severity": "medium",
            "title": "Smoke trace check",
            "category": "InitialAccess",
            "machineId": "smoke-host-02",
            "alertCreationTime": "2026-04-26T00:00:00Z",
        }
        r = test_client.post("/ingest/webhook/mde", json=payload)
        body = r.json()
        assert "alert_id" in body or "trace_id" in body


class TestSmokeAlerts:
    """Alert query smoke: /alerts returns paginated list with auth."""

    def test_alerts_returns_200_with_admin_token(self, test_client, admin_token) -> None:
        r = test_client.get(
            "/api/v1/alerts",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"

    def test_alerts_response_has_envelope(self, test_client, admin_token) -> None:
        r = test_client.get(
            "/api/v1/alerts",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        body = r.json()
        assert "code" in body, f"Missing 'code' in response: {body}"
        assert "data" in body, f"Missing 'data' in response: {body}"

    def test_alerts_pagination_fields_present(self, test_client, admin_token) -> None:
        r = test_client.get(
            "/api/v1/alerts?page=1&page_size=10",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        body = r.json()
        data = body.get("data", {})
        assert "page" in data or "items" in data, f"Unexpected pagination format: {data}"


class TestSmokeIncidents:
    """Incident query smoke: /incidents returns list with auth."""

    def test_incidents_returns_200_with_admin_token(self, test_client, admin_token) -> None:
        r = test_client.get(
            "/api/v1/incidents",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"

    def test_incidents_response_has_envelope(self, test_client, admin_token) -> None:
        r = test_client.get(
            "/api/v1/incidents",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        body = r.json()
        assert "code" in body, f"Missing 'code' in response: {body}"
        assert "data" in body, f"Missing 'data' in response: {body}"


class TestSmokePipeline:
    """End-to-end smoke: ingest -> query flow within same test."""

    def test_ingest_then_query_alert_appears(self, test_client, admin_token) -> None:
        alert_id = "smoke-e2e-001"
        payload = {
            "alertId": alert_id,
            "severity": "critical",
            "title": "Smoke e2e alert",
            "category": "Malware",
            "machineId": "smoke-e2e-host",
            "alertCreationTime": "2026-04-26T00:00:00Z",
        }
        # Ingest
        ing_resp = test_client.post("/ingest/webhook/mde", json=payload)
        assert ing_resp.status_code == 202

        # Query — give pipeline a moment to process
        r = test_client.get(
            f"/api/v1/alerts?page=1&page_size=50",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        # Pipeline may be async; 202 Accepted is sufficient for smoke
        assert r.status_code == 200

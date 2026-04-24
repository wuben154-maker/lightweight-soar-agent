"""Unit tests for API layer (≥20 cases).

Covers SRS Web UI/API:
- Unified response envelope {code, msg, data, trace_id}
- Pagination contract
- Dashboard metrics accuracy

Mostly pending until `app.api.*` routes are implemented.

【测试Agent·测试与质量】
"""
from __future__ import annotations

import pytest

from core.exceptions import ErrorCode


pytestmark = pytest.mark.unit


REQUIRED_ENVELOPE_KEYS = {"code", "msg", "data", "trace_id"}


# --------------------------------------------------------------------- #
# Envelope contract (live against app when available)
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestEnvelopeContract:
    def test_health_endpoint_envelope(self, test_client):
        r = test_client.get("/api/v1/health")
        assert r.status_code == 200
        body = r.json()
        assert REQUIRED_ENVELOPE_KEYS.issubset(body.keys())
        assert body["code"] == ErrorCode.SUCCESS

    def test_404_envelope(self, test_client):
        r = test_client.get("/api/v1/this/does/not/exist")
        body = r.json()
        assert REQUIRED_ENVELOPE_KEYS.issubset(body.keys())
        assert body["code"] == ErrorCode.NOT_FOUND

    def test_422_validation_envelope(self, test_client, admin_token):
        r = test_client.post(
            "/api/v1/denoise/rules",
            json={"bogus": True},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        body = r.json()
        assert REQUIRED_ENVELOPE_KEYS.issubset(body.keys())
        assert body["code"] == ErrorCode.INVALID_PARAM

    def test_trace_id_stable_per_request(self, test_client):
        r = test_client.get("/api/v1/health", headers={"X-Request-Id": "trace-xyz"})
        assert r.json()["trace_id"] == "trace-xyz"

    def test_trace_id_auto_generated(self, test_client):
        r = test_client.get("/api/v1/health")
        assert r.json()["trace_id"]


# --------------------------------------------------------------------- #
# Pagination
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestPagination:
    def test_default_page_size(self, test_client, admin_token):
        r = test_client.get("/api/v1/alerts",
                            headers={"Authorization": f"Bearer {admin_token}"})
        d = r.json()["data"]
        assert d.get("page") == 1
        assert d.get("page_size") in (20, 50, 100)

    def test_custom_page_size(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?page=2&page_size=5",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        d = r.json()["data"]
        assert d.get("page") == 2
        assert d.get("page_size") == 5
        assert len(d.get("items", [])) <= 5

    def test_page_size_capped(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?page_size=99999",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        d = r.json()["data"]
        assert d.get("page_size") <= 500  # hard cap

    def test_negative_page_rejected(self, test_client, admin_token):
        r = test_client.get("/api/v1/alerts?page=-1",
                            headers={"Authorization": f"Bearer {admin_token}"})
        assert r.status_code in (400, 422)

    def test_pagination_total_count(self, test_client, admin_token):
        r = test_client.get("/api/v1/alerts",
                            headers={"Authorization": f"Bearer {admin_token}"})
        d = r.json()["data"]
        assert "total" in d


# --------------------------------------------------------------------- #
# Filters & search
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestFilters:
    def test_filter_by_severity(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?severity=critical",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        for item in r.json()["data"].get("items", []):
            assert item["severity"] == "critical"

    def test_filter_by_source(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?source=mde",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        for item in r.json()["data"].get("items", []):
            assert item["source"] == "mde"

    def test_filter_by_time_range(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?since=2026-04-20T00:00:00Z&until=2026-04-21T00:00:00Z",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r.status_code == 200

    def test_invalid_filter_value_422(self, test_client, admin_token):
        r = test_client.get(
            "/api/v1/alerts?severity=not-a-level",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r.status_code in (400, 422)


# --------------------------------------------------------------------- #
# Dashboard metrics
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestDashboardMetrics:
    def test_dashboard_returns_kpis(self, test_client, admin_token):
        r = test_client.get("/api/v1/dashboard",
                            headers={"Authorization": f"Bearer {admin_token}"})
        d = r.json()["data"]
        for k in ("alerts_total", "incidents_open", "suppression_rate",
                  "mean_response_time_seconds"):
            assert k in d

    def test_suppression_rate_is_ratio(self, test_client, admin_token):
        r = test_client.get("/api/v1/dashboard",
                            headers={"Authorization": f"Bearer {admin_token}"})
        rate = r.json()["data"]["suppression_rate"]
        assert 0.0 <= rate <= 1.0

    def test_counts_are_non_negative(self, test_client, admin_token):
        r = test_client.get("/api/v1/dashboard",
                            headers={"Authorization": f"Bearer {admin_token}"})
        d = r.json()["data"]
        assert d["alerts_total"] >= 0
        assert d["incidents_open"] >= 0


# --------------------------------------------------------------------- #
# Webhook endpoint smoke (pending)
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestWebhookEndpoint:
    def test_webhook_returns_202(self, test_client):
        r = test_client.post("/api/v1/ingest/webhook/mde", json={"alertId": "x"})
        assert r.status_code == 202
        assert r.json()["code"] == ErrorCode.SUCCESS

    def test_webhook_malformed_json_400(self, test_client):
        r = test_client.post(
            "/api/v1/ingest/webhook/mde",
            data="{not json",
            headers={"Content-Type": "application/json"},
        )
        assert r.status_code in (400, 422)

    def test_webhook_unknown_source_rejected(self, test_client):
        r = test_client.post("/api/v1/ingest/webhook/bogus", json={"x": 1})
        assert r.status_code in (400, 404)

    def test_webhook_response_under_100ms(self, test_client):
        import time
        start = time.perf_counter()
        test_client.post("/api/v1/ingest/webhook/mde", json={"alertId": "x"})
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert elapsed_ms < 100  # SRS: <100ms

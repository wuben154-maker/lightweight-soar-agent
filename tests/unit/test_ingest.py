"""Unit tests for the ingestion layer (采集Agent)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ingest.router import router as ingest_router
from app.ingest.service import (
    MAX_PAYLOAD_BYTES,
    IngestService,
    PayloadTooLargeError,
    set_ingest_service,
)
from connectors.syslog import parse_syslog_line, SyslogConnector
from connectors.webhook import WebhookConnector


def _make_app(service: IngestService) -> FastAPI:
    app = FastAPI()
    set_ingest_service(service)
    app.include_router(ingest_router)
    return app


def test_webhook_accepts_json_payload() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)

    resp = client.post(
        "/ingest/webhook/test",
        json={"alertId": "abc", "severity": "High"},
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "accepted"
    assert "alert_id" in body
    assert len(stored) == 1
    assert stored[0]["raw_payload"] == {"alertId": "abc", "severity": "High"}


def test_webhook_tolerates_malformed_json() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)

    resp = client.post(
        "/ingest/webhook/test",
        data="not json{{",
        headers={"content-type": "application/json"},
    )
    assert resp.status_code == 202
    assert len(stored) == 1
    assert "_raw_text" in stored[0]["raw_payload"]


def test_webhook_rejects_oversized_body() -> None:
    async def mock_store(record: dict[str, Any]) -> None:
        pass

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)

    big = {"blob": "x" * (MAX_PAYLOAD_BYTES + 1024)}
    resp = client.post("/ingest/webhook/test", json=big)
    assert resp.status_code == 413


def test_ingest_service_size_check_raises() -> None:
    async def mock_store(record: dict[str, Any]) -> None:
        pass

    service = IngestService(store=mock_store)
    with pytest.raises(PayloadTooLargeError):
        asyncio.run(
            service.accept(
                source="t",
                raw={"x": "y" * (MAX_PAYLOAD_BYTES + 10)},
            )
        )


def test_ingest_service_trace_id_propagates() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    result = asyncio.run(service.accept(source="t", raw={"k": 1}, trace_id="trace-xyz"))
    assert result["trace_id"] == "trace-xyz"
    assert stored[0]["trace_id"] == "trace-xyz"


def test_ingest_service_dispatches_to_normalizer() -> None:
    captured: list[dict[str, Any]] = []

    async def fake_norm(record: dict[str, Any]) -> None:
        captured.append(record)

    async def mock_store(record: dict[str, Any]) -> None:
        pass

    service = IngestService(normalize_handler=fake_norm, store=mock_store)

    async def run() -> None:
        await service.accept(source="t", raw={"x": 1})
        # let the fire-and-forget task complete
        await asyncio.sleep(0.01)

    asyncio.run(run())
    assert captured and captured[0]["raw_payload"] == {"x": 1}


def test_webhook_connector_reports_status() -> None:
    received: list[dict[str, Any]] = []

    async def handler(env: dict[str, Any]) -> None:
        received.append(env)

    wc = WebhookConnector(handler)
    asyncio.run(wc.start())
    asyncio.run(wc.receive(source="sub", raw={"a": 1}, meta={"x": "y"}))
    assert wc.status.received_total == 1
    assert received[0]["raw"] == {"a": 1}
    assert received[0]["meta"]["sub_source"] == "sub"


def test_webhook_connector_does_not_crash_on_handler_error() -> None:
    async def bad_handler(env: dict[str, Any]) -> None:
        raise RuntimeError("boom")

    wc = WebhookConnector(bad_handler)
    asyncio.run(wc.receive(source="x", raw={"a": 1}))
    assert wc.status.failed_total == 1
    assert wc.status.last_error is not None


def test_syslog_parse_rfc5424() -> None:
    line = (
        "<165>1 2026-04-24T10:15:00Z host.local myapp 1234 ID47 - " "an application event log entry"
    )
    out = parse_syslog_line(line)
    assert out["format"] == "rfc5424"
    assert out["hostname"] == "host.local"
    assert out["app_name"] == "myapp"


def test_syslog_parse_rfc3164() -> None:
    line = "<34>Oct 11 22:14:15 mymachine su: 'su root' failed"
    out = parse_syslog_line(line)
    assert out["format"] == "rfc3164"
    assert out["hostname"] == "mymachine"
    assert out["tag"] == "su"


def test_syslog_parse_cef() -> None:
    line = (
        "<134>CEF:0|Fortinet|FortiGate|6.0|13056|url-filter|3|"
        "src=10.0.0.1 dst=8.8.8.8 spt=1234 dpt=80 act=blocked cat=malware"
    )
    out = parse_syslog_line(line)
    assert out["format"] == "cef"
    assert out["vendor"] == "Fortinet"
    assert out["extension"]["src"] == "10.0.0.1"
    assert out["extension"]["act"] == "blocked"


def test_syslog_parse_unknown_line_does_not_crash() -> None:
    out = parse_syslog_line("just a plain text line with no syslog framing")
    assert out["format"] == "unknown"


def test_webhook_empty_body_accepted() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    resp = client.post("/ingest/webhook/test", content=b"")
    assert resp.status_code == 202
    assert stored[0]["raw_payload"] == {}


def test_health_endpoint() -> None:
    async def mock_store(record: dict[str, Any]) -> None:
        pass

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    resp = client.get("/ingest/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Expanded boundary batch
# ---------------------------------------------------------------------------


def test_webhook_custom_trace_id_is_respected() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    resp = client.post(
        "/ingest/webhook/mde",
        json={"x": 1},
        headers={"x-trace-id": "trace-123"},
    )
    assert resp.status_code == 202
    assert stored[-1]["trace_id"] == "trace-123"


def test_webhook_content_length_preflight_rejects() -> None:
    async def mock_store(record: dict[str, Any]) -> None:
        pass

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    huge = "a" * (MAX_PAYLOAD_BYTES + 5)
    resp = client.post(
        "/ingest/webhook/x",
        data=huge,
        headers={"content-type": "text/plain"},
    )
    assert resp.status_code == 413


def test_webhook_non_utf8_body_tolerated() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    resp = client.post(
        "/ingest/webhook/x",
        data=b"\xff\xfe\xfd",
        headers={"content-type": "application/octet-stream"},
    )
    assert resp.status_code == 202
    assert "_raw_text" in stored[-1]["raw_payload"]


def test_webhook_arbitrary_nested_json_preserved() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    raw = {"a": [1, 2, {"b": "c"}], "d": None}
    resp = client.post("/ingest/webhook/x", json=raw)
    assert resp.status_code == 202
    assert stored[-1]["raw_payload"] == raw


def test_webhook_source_path_param_stored_as_source() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    client.post("/ingest/webhook/vendor-xyz", json={})
    assert stored[-1]["source"] == "vendor-xyz"


def test_connectors_endpoint_reports_webhook_after_traffic() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=mock_store)
    app = _make_app(service)
    client = TestClient(app)
    client.post("/ingest/webhook/x", json={"k": 1})
    resp = client.get("/ingest/connectors")
    assert resp.status_code == 200
    data = resp.json()
    names = {c["name"] for c in data}
    assert "webhook" in names
    webhook_status = next(c for c in data if c["name"] == "webhook")
    assert webhook_status["received_total"] >= 1


def test_ingest_service_records_contain_all_required_fields() -> None:
    stored: list[dict[str, Any]] = []

    async def mock_store(record: dict[str, Any]) -> None:
        stored.append(record)

    svc = IngestService(store=mock_store)
    asyncio.run(svc.accept(source="s", raw={"a": 1}))
    r = stored[0]
    for key in ("alert_id", "source", "received_at", "raw_payload", "meta", "status"):
        assert key in r


def test_ingest_service_received_at_is_utc() -> None:
    async def mock_store(record: dict[str, Any]) -> None:
        pass

    svc = IngestService(store=mock_store)
    r = asyncio.run(svc.accept(source="s", raw={}))
    from datetime import timezone as _tz

    assert r["received_at"].tzinfo is _tz.utc


def test_ingest_service_custom_store_callback_invoked() -> None:
    stored: list = []

    async def store(rec):
        stored.append(rec)

    svc = IngestService(store=store)
    asyncio.run(svc.accept(source="s", raw={"a": 1}))
    assert len(stored) == 1


def test_ingest_service_store_failure_does_not_lose_alert() -> None:
    async def store(rec):
        raise RuntimeError("db down")

    svc = IngestService(store=store)
    r = asyncio.run(svc.accept(source="s", raw={"a": 1}))
    assert r["alert_id"] is not None


def test_ingest_service_normalize_exception_does_not_propagate() -> None:
    async def bad_norm(record):
        raise RuntimeError("norm broken")

    async def mock_store(record: dict[str, Any]) -> None:
        pass

    svc = IngestService(normalize_handler=bad_norm, store=mock_store)

    async def run():
        r = await svc.accept(source="s", raw={"a": 1})
        await asyncio.sleep(0.02)
        return r

    r = asyncio.run(run())
    assert r["alert_id"] is not None


@pytest.mark.parametrize(
    "line,expected_format",
    [
        ("<13>Oct 10 22:14:15 host app: msg", "rfc3164"),
        ("<165>1 2026-04-24T10:15:00Z host app 1 ID - msg", "rfc5424"),
        ("<134>CEF:0|V|P|1|sig|name|5|src=1.1.1.1", "cef"),
        ("plain text", "unknown"),
        ("", "empty"),
    ],
)
def test_parse_syslog_line_matrix(line, expected_format) -> None:
    assert parse_syslog_line(line)["format"] == expected_format


def test_parse_syslog_cef_extension_with_spaces_in_value() -> None:
    line = "CEF:0|V|P|1|1|n|3|src=1.1.1.1 msg=hello world cat=x"
    out = parse_syslog_line(line)
    assert out["extension"]["src"] == "1.1.1.1"
    assert out["extension"]["msg"] == "hello world"
    assert out["extension"]["cat"] == "x"


def test_parse_syslog_rfc5424_facility_severity_decoded() -> None:
    line = "<165>1 2026-04-24T10:15:00Z h a 1 ID - m"
    out = parse_syslog_line(line)
    assert out["facility"] == 20
    assert out["severity_num"] == 5


def test_webhook_connector_start_stop_transitions_state() -> None:
    from connectors.base import ConnectorState

    async def h(env):
        pass

    wc = WebhookConnector(h)
    assert wc.status.state is ConnectorState.STOPPED
    asyncio.run(wc.start())
    assert wc.status.state is ConnectorState.RUNNING
    asyncio.run(wc.stop())
    assert wc.status.state is ConnectorState.STOPPED


def test_webhook_connector_status_to_dict_serializable() -> None:
    async def h(env):
        pass

    wc = WebhookConnector(h)
    asyncio.run(wc.receive(source="x", raw={"a": 1}))
    d = wc.status.to_dict()
    assert d["received_total"] == 1
    assert d["state"] == "stopped"
    assert d["last_received_at"] is not None


def test_ingest_service_with_store_callback() -> None:
    """Verify IngestService calls store callback when provided."""
    stored: list[dict[str, Any]] = []

    async def fake_store(record: dict[str, Any]) -> None:
        stored.append(record)

    service = IngestService(store=fake_store)

    async def run() -> None:
        await service.accept(source="test", raw={"x": 1})
        await asyncio.sleep(0.01)

    asyncio.run(run())
    assert len(stored) == 1
    assert stored[0]["source"] == "test"
    assert stored[0]["raw_payload"] == {"x": 1}
    assert "alert_id" in stored[0]


def test_store_to_db_field_mapping() -> None:
    """Verify store_to_db correctly maps record dict fields to ORM."""
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock, MagicMock, patch
    from uuid import uuid4

    from app.ingest.service import store_to_db

    record = {
        "alert_id": uuid4(),
        "source": "test_source",
        "received_at": datetime.now(timezone.utc),
        "raw_payload": {"test": "data", "severity": "High"},
        "meta": {"peer": "127.0.0.1"},
        "status": "received",
        "trace_id": "trace-123",
    }

    mock_session = AsyncMock()
    mock_orm_class = MagicMock()

    async def run():
        with patch("core.db.session_scope") as mock_scope:
            mock_scope.return_value.__aenter__.return_value = mock_session
            with patch("core.schemas.RawAlertORM", mock_orm_class):
                await store_to_db(record)

        mock_orm_class.assert_called_once_with(
            id=record["alert_id"],
            source=record["source"],
            timestamp=record["received_at"],
            payload=record["raw_payload"],
        )
        mock_session.add.assert_called_once()
        mock_session.flush.assert_called_once()

    asyncio.run(run())


# ---------- syslog_server 覆盖 ----------
from app.ingest.syslog_server import start_syslog_server, stop_syslog_server, get_syslog_connector


def test_parse_syslog_line_rfc5424():
    line = "<34>1 2026-04-25T10:00:00Z hostname app proc msgid the message"
    result = parse_syslog_line(line)
    assert result["format"] == "rfc5424"
    assert result["hostname"] == "hostname"
    assert result["message"] == "the message"


def test_parse_syslog_line_rfc3164():
    line = "<133>Apr 25 10:00:00 hostname tag[123]: the message"
    result = parse_syslog_line(line)
    assert result["format"] == "rfc3164"
    assert result["hostname"] == "hostname"
    assert result["tag"] == "tag"
    assert result["message"] == "the message"


def test_parse_syslog_line_cef():
    line = "CEF:0|Vendor|Product|1|SIG|name|9|src=1.2.3.4"
    result = parse_syslog_line(line)
    assert result["format"] == "cef"
    assert result["vendor"] == "Vendor"
    assert result["signature_id"] == "SIG"


def test_parse_syslog_line_unknown():
    result = parse_syslog_line("random garbage line")
    assert result["format"] == "unknown"
    assert result["message"] == "random garbage line"


def test_parse_syslog_line_empty():
    result = parse_syslog_line("")
    assert result["format"] == "empty"
    assert result["message"] == ""


@pytest.mark.asyncio
async def test_start_syslog_server_idempotent():
    """Calling start twice returns the same connector."""
    svc = IngestService(store=lambda r: None)
    c1 = await start_syslog_server(service=svc)
    c2 = await start_syslog_server(service=svc)
    assert c1 is c2
    await stop_syslog_server()
    await stop_syslog_server()  # second stop is no-op


@pytest.mark.asyncio
async def test_stop_syslog_server_when_not_started():
    """stop before start is a no-op."""
    await stop_syslog_server()  # should not raise
    assert get_syslog_connector() is None


@pytest.mark.asyncio
async def test_start_syslog_server_returns_connector():
    svc = IngestService(store=lambda r: None)
    c = await start_syslog_server(service=svc)
    assert c is not None
    assert get_syslog_connector() is c
    await stop_syslog_server()

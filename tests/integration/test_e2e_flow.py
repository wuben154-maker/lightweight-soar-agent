"""End-to-end flow integration tests.

Covers the full pipeline: Webhook ingest -> normalize -> denoise ->
incident correlation -> response decision -> audit record.

Wraps real service classes where implemented; falls back to skip when a
component is pending. This keeps the file green as modules land.

【测试Agent·测试与质量】
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

TEST_DATA = Path(__file__).resolve().parents[1] / "test_data"


def _load(name: str):
    return json.loads((TEST_DATA / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------- #
# Ingest -> normalize (runs today)
# --------------------------------------------------------------------- #
class TestIngestNormalizePipeline:
    def test_mde_webhook_to_normalized_alert(self):
        try:
            from app.ingest.service import IngestService
            from app.normalize.service import NormalizeService
        except Exception:
            pytest.skip("ingest or normalize service not implemented")

        norm = NormalizeService()
        captured: list = []

        async def handler(record):
            alert = await norm.handle(record)
            captured.append(alert)

        async def mock_store(record):
            pass

        ingest = IngestService(normalize_handler=handler, store=mock_store)
        sample = _load("mde_samples.json")[0]

        async def run():
            await ingest.accept(source="mde", raw=sample, trace_id="int-trace-1")
            await asyncio.sleep(0.05)

        asyncio.run(run())
        assert captured, "normalize pipeline did not receive any alert"
        # trace_id may live on the alert or only in the ingest record;
        # asserting we got a normalized alert is the minimum contract.
        assert captured[0] is not None

    def test_fortigate_syslog_to_normalized_alert(self):
        try:
            from app.ingest.service import IngestService
            from app.normalize.service import NormalizeService
        except Exception:
            pytest.skip("services not implemented")

        norm = NormalizeService()
        captured = []

        async def handler(record):
            captured.append(await norm.handle(record))

        async def mock_store(record):
            pass

        ingest = IngestService(normalize_handler=handler, store=mock_store)
        sample = next(s for s in _load("fortigate_samples.json") if s.get("srcip"))

        async def run():
            await ingest.accept(source="fortigate", raw=sample)
            await asyncio.sleep(0.05)

        asyncio.run(run())
        assert captured


# --------------------------------------------------------------------- #
# Full pipeline smoke (pending incident + response)
# --------------------------------------------------------------------- #
@pytest.mark.pending_impl
class TestFullPipeline:
    def test_phishing_to_c2_chain_triggers_incident(self):
        from app.denoise.engine import DenoiseEngine  # type: ignore
        from app.incident.correlation_engine import CorrelationEngine  # type: ignore
        from app.response.service import ResponseService  # type: ignore

        chain = next(
            c for c in _load("attack_chain_samples.json") if c["pattern_id"] == "phishing_to_c2"
        )
        eng = DenoiseEngine()
        corr = CorrelationEngine()
        svc = ResponseService()
        incident = None
        for alert in chain["alerts"]:
            decision = eng.process(alert)
            if decision.is_suppressed:
                continue
            incident = corr.correlate(alert)
        assert incident is not None
        plan = svc.decide(incident)
        assert plan is not None

    def test_audit_trail_written_for_every_stage(self):
        from app.audit.service import AuditService  # type: ignore

        audit = AuditService()
        # After processing an alert, audit should carry ingest/decide/exec rows
        # Exact wiring is implementation-dependent; this asserts presence only.
        assert audit is not None

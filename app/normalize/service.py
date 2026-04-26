"""NormalizeService: orchestrates adapters + parsers.

Flow for one raw alert record (as produced by IngestService):

    raw_payload --> select adapter --> vendor-neutral dict -->
    select parser --> NormalizedAlert

Failures anywhere in the flow produce a ``NormalizedAlert`` with
``normalization_failed=True`` so the downstream pipeline can drop or
isolate the alert without losing it.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from app.normalize.adapters.base import BaseAdapter, PassThroughAdapter
from app.normalize.adapters.checkpoint import CheckPointAdapter
from app.normalize.adapters.fortigate import FortiGateAdapter
from app.normalize.adapters.mde import MDEAdapter
from app.normalize.adapters.paloalto import PaloAltoAdapter
from app.normalize.field_mapper import (
    DeviceType,
    NormalizedAlert,
    check_completeness,
)
from app.normalize.parsers.base import BaseParser, ParseResult
from app.normalize.parsers.edr import EDRParser
from app.normalize.parsers.firewall import FirewallParser
from app.normalize.parsers.syslog import SyslogParser
from app.normalize.parsers.windows_event import WindowsEventParser

try:
    from core.log import get_logger  # type: ignore
except Exception:  # noqa: BLE001

    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)


logger = get_logger("normalize.service")


class NormalizeService:
    """Pluggable adapter + parser registry with a simple ``handle`` entry-point."""

    # Ensure YAML config is loaded exactly once per process
    _yaml_loaded: bool = False

    def __init__(
        self,
        adapters: list[BaseAdapter] | None = None,
        parsers: list[BaseParser] | None = None,
        sink: Callable[[NormalizedAlert], Awaitable[None]] | None = None,
    ) -> None:
        # Load YAML field mapping config once (before adapter instantiation)
        if not NormalizeService._yaml_loaded:
            BaseAdapter.load_from_yaml(None)  # checks SOAR_FIELD_MAPPING_PATH env var
            NormalizeService._yaml_loaded = True

        self._adapters: list[BaseAdapter] = adapters or [
            MDEAdapter(),
            FortiGateAdapter(),
            PaloAltoAdapter(),
            CheckPointAdapter(),
        ]
        self._fallback = PassThroughAdapter()
        self._parsers: list[BaseParser] = parsers or [
            SyslogParser(),        #优先匹配 syslog 格式（rfc5424/rfc3164/cef）
            WindowsEventParser(),  #Windows 事件
            FirewallParser(),      #防火墙
            EDRParser(),           #EDR
        ]
        self._sink = sink
        self.normalized: list[NormalizedAlert] = []  # in-memory sink for dev/tests

    def register_adapter(self, adapter: BaseAdapter) -> None:
        self._adapters.append(adapter)

    def register_parser(self, parser: BaseParser) -> None:
        self._parsers.append(parser)

    def select_adapter(self, raw: dict[str, Any]) -> BaseAdapter:
        for a in self._adapters:
            try:
                if a.can_handle(raw):
                    return a
            except Exception as exc:  # noqa: BLE001
                logger.warning("adapter.can_handle_err vendor=%s err=%r", a.vendor, exc)
        return self._fallback

    def select_parser(self, adapted: dict[str, Any]) -> BaseParser | None:
        for p in self._parsers:
            try:
                if p.can_parse(adapted):
                    return p
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "parser.can_parse_err device=%s err=%r",
                    p.device_type,
                    exc,
                )
        return None

    def normalize(
        self,
        raw: Any,
        *,
        source: str,
        trace_id: str | None = None,
    ) -> ParseResult:
        """Synchronous normalization — used by tests and the debug endpoint."""
        if not isinstance(raw, dict):
            alert = NormalizedAlert(
                source=source,
                timestamp=datetime.now(timezone.utc),
                raw_payload={"_non_dict": repr(raw)},
                normalization_failed=True,
                normalization_errors=["raw_not_dict"],
            )
            return ParseResult(alert=alert, errors=["raw_not_dict"])

        adapter = self.select_adapter(raw)
        try:
            adapted = adapter.adapt(raw)
        except Exception as exc:  # noqa: BLE001
            logger.error("adapter.adapt_failed vendor=%s err=%r", adapter.vendor, exc)
            alert = NormalizedAlert(
                source=source,
                vendor=adapter.vendor,
                timestamp=datetime.now(timezone.utc),
                raw_payload=raw,
                normalization_failed=True,
                normalization_errors=[f"adapter_failed:{exc!r}"],
            )
            return ParseResult(alert=alert, errors=[f"adapter_failed:{exc!r}"])

        parser = self.select_parser(adapted)
        if parser is None:
            logger.warning(
                "normalize.no_parser trace_id=%s source=%s vendor=%s",
                trace_id,
                source,
                adapter.vendor,
            )
            alert = NormalizedAlert(
                source=source,
                vendor=adapted.get("vendor"),
                device_type=DeviceType.UNKNOWN,
                timestamp=datetime.now(timezone.utc),
                raw_payload=raw,
                normalization_failed=True,
                normalization_errors=["no_matching_parser"],
            )
            return ParseResult(alert=alert, errors=["no_matching_parser"])

        try:
            result = parser.parse(adapted, source=source, raw_payload=raw)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "parser.parse_crashed device=%s err=%r",
                parser.device_type,
                exc,
            )
            alert = NormalizedAlert(
                source=source,
                vendor=adapted.get("vendor"),
                timestamp=datetime.now(timezone.utc),
                raw_payload=raw,
                normalization_failed=True,
                normalization_errors=[f"parser_crashed:{exc!r}"],
            )
            return ParseResult(alert=alert, errors=[f"parser_crashed:{exc!r}"])

        completeness = check_completeness(result.alert)
        if not completeness["meets_threshold"]:
            logger.info(
                "normalize.low_completeness trace_id=%s ratio=%.2f missing=%s",
                trace_id,
                completeness["ratio"],
                completeness["missing"],
            )
        return result

    async def handle(self, record: dict[str, Any]) -> NormalizedAlert:
        """Async entry-point compatible with IngestService's normalize_handler."""
        trace_id = record.get("trace_id")
        source = record.get("source", "unknown")
        raw = record.get("raw_payload") or {}
        result = self.normalize(raw, source=source, trace_id=trace_id)

        # Preserve the alert_id assigned at ingest time, if present.
        ingest_alert_id = record.get("alert_id")
        if ingest_alert_id is not None:
            try:
                result.alert.alert_id = ingest_alert_id  # type: ignore[assignment]
            except (AttributeError, TypeError, ValueError):
                pass

        # Inject trace_id from ingest record into the normalized alert.
        if trace_id is not None:
            try:
                result.alert.trace_id = trace_id  # type: ignore[misc]
            except (AttributeError, TypeError, ValueError):
                pass

        if self._sink is not None:
            try:
                await self._sink(result.alert)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "normalize.sink_failed alert_id=%s err=%r",
                    result.alert.alert_id,
                    exc,
                )
        else:
            self.normalized.append(result.alert)

        logger.info(
            "normalize.done trace_id=%s alert_id=%s failed=%s errors=%s",
            trace_id,
            result.alert.alert_id,
            result.alert.normalization_failed,
            result.alert.normalization_errors,
        )
        return result.alert


_default_service: NormalizeService | None = None


def get_normalize_service() -> NormalizeService:
    global _default_service
    if _default_service is None:
        _default_service = NormalizeService()
    return _default_service


def set_normalize_service(service: NormalizeService) -> None:
    global _default_service
    _default_service = service

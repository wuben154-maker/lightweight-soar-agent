"""Syslog parser: converts connectors/syslog.py output into NormalizedAlert.

Supports:
- RFC 5424 structured syslog
- RFC 3164 BSD syslog
- CEF (Common Event Format) logs from firewalls/IDS

The ``parse_syslog_line()`` output shape is:
  RFC5424: {format, facility, severity_num, version, timestamp, hostname,
            app_name, proc_id, msg_id, message}
  RFC3164: {format, facility, severity_num, timestamp, hostname,
            tag, pid, message}
  CEF:     {format, cef_version, vendor, product, product_version,
            signature_id, name, severity, extension: {k: v}, message}
  unknown: {format, message}
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.normalize.field_mapper import (
    DeviceType,
    NormalizedAlert,
    Severity,
    parse_timestamp,
)
from app.normalize.parsers.base import BaseParser, ParseResult

# Syslog formats that this parser handles.
_SYSLOG_FORMATS = {"rfc5424", "rfc3164", "cef"}

# Severity number -> Severity enum (syslog priority = facility*8 + severity).
_SEVERITY_MAP = {
    0: Severity.CRITICAL,   # Emergency
    1: Severity.CRITICAL,   # Alert
    2: Severity.CRITICAL,   # Critical
    3: Severity.HIGH,       # Error
    4: Severity.MEDIUM,     # Warning
    5: Severity.LOW,        # Notice
    6: Severity.LOW,        # Info
    7: Severity.LOW,        # Debug
}


class SyslogParser(BaseParser):
    device_type = "syslog"

    def can_parse(self, payload: dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        fmt = str(payload.get("format", "")).lower()
        if fmt in _SYSLOG_FORMATS:
            return True
        # Fallback: check for syslog-like keys
        return "hostname" in payload and "message" in payload

    def parse(
        self,
        payload: dict[str, Any],
        *,
        source: str,
        raw_payload: dict[str, Any] | None = None,
    ) -> ParseResult:
        errors: list[str] = []
        if not isinstance(payload, dict):
            alert = NormalizedAlert(
                source=source,
                timestamp=datetime.now(timezone.utc),
                raw_payload=raw_payload or {},
                normalization_failed=True,
                normalization_errors=["payload_not_dict"],
            )
            return ParseResult(alert=alert, errors=["payload_not_dict"])

        fmt = str(payload.get("format", "")).lower()

        # Extract timestamp
        ts = self._extract_timestamp(payload, fmt)
        if ts is None:
            ts = datetime.now(timezone.utc)
            errors.append("timestamp_missing_or_invalid")

        # Extract severity
        severity = self._extract_severity(payload, fmt)

        # Extract network fields from extension (CEF) or message
        src_ip = self._extract_field(payload, fmt, ["src", "source", "srt"])
        dst_ip = self._extract_field(payload, fmt, ["dst", "destination", "dpt"])
        src_port = self._extract_int(payload, fmt, ["spt", "src_port", "source_port"])
        dst_port = self._extract_int(payload, fmt, ["dpt", "dst_port", "destination_port"])
        protocol = self._extract_field(payload, fmt, ["proto", "protocol"])
        action = self._extract_field(payload, fmt, ["act", "action"])

        # CEF-specific fields (initialized here to avoid UnboundLocalError)
        vendor: str | None = None
        rule_name: str | None = None
        original_alert_id: str | None = None
        threat_category: str | None = None
        dst_domain: str | None = None

        if fmt == "cef":
            vendor = payload.get("vendor") or payload.get("product")
            rule_name = payload.get("name")
            original_alert_id = payload.get("signature_id")
            threat_category = self._extract_cef_field(payload, "cat")
            if src_ip is None:
                src_ip = self._extract_cef_field(payload, "src")
            if dst_ip is None:
                dst_ip = self._extract_cef_field(payload, "dst")
            dst_domain = self._extract_cef_field(payload, "dhost")
            if action is None:
                action = self._extract_cef_field(payload, "act")

        hostname = payload.get("hostname") or payload.get("host")

        try:
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.FIREWALL,  # syslog mainly from fw/ids
                vendor=vendor or "generic/syslog",
                original_alert_id=original_alert_id,
                timestamp=ts,
                hostname=hostname,
                src_ip=src_ip,
                dst_ip=dst_ip,
                dst_domain=dst_domain,
                src_port=src_port,
                dst_port=dst_port,
                protocol=protocol,
                action=action,
                threat_category=threat_category,
                rule_name=rule_name,
                severity=severity,
                raw_payload=raw_payload or payload,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"pydantic_validation:{exc!r}")
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.FIREWALL,
                timestamp=ts,
                raw_payload=raw_payload or payload,
                normalization_failed=True,
                normalization_errors=errors,
            )
            return ParseResult(alert=alert, errors=errors)

        if errors:
            alert.normalization_errors = errors
        return ParseResult(alert=alert, errors=errors)

    def _extract_timestamp(self, payload: dict[str, Any], fmt: str) -> datetime | None:
        candidates = ["timestamp", "ts", "datetime"]
        if fmt == "rfc5424":
            candidates.insert(0, "timestamp")
        elif fmt == "rfc3164":
            candidates.insert(0, "timestamp")
        for key in candidates:
            ts = parse_timestamp(payload.get(key))
            if ts is not None:
                return ts
        return None

    def _extract_severity(self, payload: dict[str, Any], fmt: str) -> Severity:
        if fmt == "cef":
            sev = payload.get("severity")
            if sev is not None:
                try:
                    return _SEVERITY_MAP.get(int(sev), Severity.MEDIUM)
                except (ValueError, TypeError):
                    pass
        sev_num = payload.get("severity_num")
        if sev_num is not None:
            try:
                return _SEVERITY_MAP.get(int(sev_num), Severity.MEDIUM)
            except (ValueError, TypeError):
                pass
        return Severity.MEDIUM

    def _extract_field(
        self, payload: dict[str, Any], fmt: str, keys: list[str]
    ) -> str | None:
        if fmt == "cef":
            ext = payload.get("extension", {})
            if isinstance(ext, dict):
                for k in keys:
                    v = ext.get(k) or payload.get(k)
                    if v:
                        return str(v)
        for k in keys:
            v = payload.get(k)
            if v:
                return str(v)
        return None

    def _extract_int(
        self, payload: dict[str, Any], fmt: str, keys: list[str]
    ) -> int | None:
        if fmt == "cef":
            ext = payload.get("extension", {})
            if isinstance(ext, dict):
                for k in keys:
                    v = ext.get(k) or payload.get(k)
                    if v is not None:
                        try:
                            return int(v)
                        except (ValueError, TypeError):
                            pass
        for k in keys:
            v = payload.get(k)
            if v is not None:
                try:
                    return int(v)
                except (ValueError, TypeError):
                    pass
        return None

    def _extract_cef_field(self, payload: dict[str, Any], key: str) -> str | None:
        ext = payload.get("extension", {})
        if isinstance(ext, dict):
            v = ext.get(key)
            if v:
                return str(v)
        v = payload.get(key)
        if v:
            return str(v)
        return None



"""Generic EDR parser.

Accepts a vendor-neutral dict already produced by an adapter (or a
payload whose keys already match the canonical names).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.normalize.field_mapper import (
    DeviceType,
    NormalizedAlert,
    Severity,
    parse_timestamp,
)
from app.normalize.parsers.base import BaseParser, ParseResult

_EDR_HINT_KEYS = {
    "process_name",
    "command_line",
    "file_path",
    "threat_category",
    "hostname",
}


class EDRParser(BaseParser):
    device_type = "edr"

    def can_parse(self, payload: dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        dt = str(payload.get("device_type", "")).lower()
        if dt == "edr":
            return True
        return bool(_EDR_HINT_KEYS & set(payload.keys()))

    def parse(
        self,
        payload: dict[str, Any],
        *,
        source: str,
        raw_payload: Optional[dict[str, Any]] = None,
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

        ts = parse_timestamp(payload.get("timestamp"))
        if ts is None:
            ts = datetime.now(timezone.utc)
            errors.append("timestamp_missing_or_invalid")

        try:
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.EDR,
                vendor=payload.get("vendor"),
                original_alert_id=_opt_str(payload.get("alert_id")),
                timestamp=ts,
                hostname=_opt_str(payload.get("hostname")),
                username=_opt_str(payload.get("username")),
                process_name=_opt_str(payload.get("process_name")),
                file_path=_opt_str(payload.get("file_path")),
                command_line=_opt_str(payload.get("command_line")),
                threat_category=_opt_str(payload.get("threat_category")),
                severity=Severity.coerce(payload.get("severity")),
                rule_name=_opt_str(payload.get("rule_name")),
                raw_payload=raw_payload or payload,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"pydantic_validation:{exc!r}")
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.EDR,
                timestamp=ts,
                raw_payload=raw_payload or payload,
                normalization_failed=True,
                normalization_errors=errors,
            )
            return ParseResult(alert=alert, errors=errors)

        if errors:
            alert.normalization_errors = errors
        return ParseResult(alert=alert, errors=errors)


def _opt_str(v: Any) -> Optional[str]:
    if v is None or v == "":
        return None
    return str(v)

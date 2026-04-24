"""Generic firewall parser."""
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

_FW_HINT_KEYS = {"src_ip", "dst_ip", "src_port", "dst_port", "protocol", "action"}


class FirewallParser(BaseParser):
    device_type = "firewall"

    def can_parse(self, payload: dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        dt = str(payload.get("device_type", "")).lower()
        if dt in ("firewall", "fw"):
            return True
        return bool(_FW_HINT_KEYS & set(payload.keys()))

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
                device_type=DeviceType.FIREWALL,
                vendor=payload.get("vendor"),
                original_alert_id=_opt_str(payload.get("alert_id")),
                timestamp=ts,
                src_ip=_opt_str(payload.get("src_ip")),
                dst_ip=_opt_str(payload.get("dst_ip")),
                src_port=_opt_int(payload.get("src_port")),
                dst_port=_opt_int(payload.get("dst_port")),
                protocol=_opt_str(payload.get("protocol")),
                action=_opt_str(payload.get("action")),
                threat_category=_opt_str(payload.get("threat_category")),
                severity=Severity.coerce(payload.get("severity")),
                rule_name=_opt_str(payload.get("rule_name")),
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

        # IP fields are sanitized by the validator — if user supplied a
        # value but validator dropped it, record the loss.
        for key in ("src_ip", "dst_ip"):
            if payload.get(key) and getattr(alert, key) is None:
                errors.append(f"invalid_ip:{key}")

        if errors:
            alert.normalization_errors = errors
        return ParseResult(alert=alert, errors=errors)


def _opt_str(v: Any) -> Optional[str]:
    if v is None or v == "":
        return None
    return str(v)


def _opt_int(v: Any) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (ValueError, TypeError):
        return None

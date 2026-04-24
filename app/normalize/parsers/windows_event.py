"""Windows Event parser (Event IDs 4624, 4625, 4672, 4688)."""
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

_SUPPORTED_EVENT_IDS = {"4624", "4625", "4672", "4688"}

# Default severity mapping per event ID.
_EVENT_SEVERITY = {
    "4624": Severity.LOW,       # successful logon
    "4625": Severity.MEDIUM,    # failed logon
    "4672": Severity.HIGH,      # special privileges assigned
    "4688": Severity.LOW,       # process creation
}

_EVENT_CATEGORY = {
    "4624": "authentication",
    "4625": "authentication",
    "4672": "privilege_use",
    "4688": "process_creation",
}


class WindowsEventParser(BaseParser):
    device_type = "windows_event"

    def can_parse(self, payload: dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        dt = str(payload.get("device_type", "")).lower()
        if dt in ("windows_event", "wineventlog", "winevent"):
            return True
        eid = _extract_event_id(payload)
        return eid in _SUPPORTED_EVENT_IDS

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

        eid = _extract_event_id(payload)
        if eid not in _SUPPORTED_EVENT_IDS:
            errors.append(f"unsupported_event_id:{eid!r}")

        ts = parse_timestamp(payload.get("timestamp") or payload.get("TimeCreated"))
        if ts is None:
            ts = datetime.now(timezone.utc)
            errors.append("timestamp_missing_or_invalid")

        try:
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.WINDOWS_EVENT,
                vendor="Microsoft",
                original_alert_id=eid,
                event_id=eid,
                timestamp=ts,
                hostname=_opt_str(payload.get("hostname") or payload.get("Computer")),
                username=_opt_str(
                    payload.get("username")
                    or payload.get("TargetUserName")
                    or payload.get("SubjectUserName")
                ),
                logon_type=_opt_str(payload.get("logon_type") or payload.get("LogonType")),
                target_account=_opt_str(
                    payload.get("target_account") or payload.get("TargetUserName")
                ),
                process_name=_opt_str(
                    payload.get("process_name")
                    or payload.get("NewProcessName")
                    or payload.get("ProcessName")
                ),
                command_line=_opt_str(payload.get("command_line") or payload.get("CommandLine")),
                src_ip=_opt_str(payload.get("source_ip") or payload.get("IpAddress")),
                threat_category=_EVENT_CATEGORY.get(eid or ""),
                severity=(
                    Severity.coerce(payload.get("severity"))
                    if payload.get("severity") is not None
                    else _EVENT_SEVERITY.get(eid or "", Severity.LOW)
                ),
                raw_payload=raw_payload or payload,
                normalization_failed=bool(errors) and eid not in _SUPPORTED_EVENT_IDS,
                normalization_errors=errors,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"pydantic_validation:{exc!r}")
            alert = NormalizedAlert(
                source=source,
                device_type=DeviceType.WINDOWS_EVENT,
                timestamp=ts,
                raw_payload=raw_payload or payload,
                normalization_failed=True,
                normalization_errors=errors,
            )
            return ParseResult(alert=alert, errors=errors)

        return ParseResult(alert=alert, errors=errors)


def _extract_event_id(payload: dict[str, Any]) -> Optional[str]:
    v = payload.get("event_id") or payload.get("EventID") or payload.get("eventid")
    if v is None:
        return None
    return str(v).strip()


def _opt_str(v: Any) -> Optional[str]:
    if v is None or v == "":
        return None
    return str(v)

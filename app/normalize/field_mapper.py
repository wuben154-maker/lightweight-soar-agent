"""Field mapping utilities shared by parsers and adapters.

Defines the canonical enums and the ``NormalizedAlert`` pydantic model
used as the output schema of the whole normalization pipeline, plus a
completeness checker used in tests and the ``/api/v1/normalize/debug``
endpoint.
"""
from __future__ import annotations

import ipaddress
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator

# Fields considered "core" for the completeness metric (>=95% required).
CORE_FIELDS: tuple[str, ...] = (
    "alert_id",
    "source",
    "device_type",
    "vendor",
    "original_alert_id",
    "timestamp",
    "trace_id",
    "threat_category",
    "severity",
    "raw_payload",
)


class DeviceType(str, Enum):
    EDR = "edr"
    FIREWALL = "firewall"
    WINDOWS_EVENT = "windows_event"
    UNKNOWN = "unknown"


class Severity(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"

    @classmethod
    def coerce(cls, value: Any) -> "Severity":
        """Accept common synonyms/ints and return a canonical Severity."""
        if value is None:
            return cls.LOW
        if isinstance(value, cls):
            return value
        s = str(value).strip().lower()
        mapping = {
            "1": cls.LOW, "low": cls.LOW, "info": cls.LOW, "informational": cls.LOW,
            "2": cls.MEDIUM, "medium": cls.MEDIUM, "med": cls.MEDIUM, "warning": cls.MEDIUM,
            "3": cls.HIGH, "high": cls.HIGH, "error": cls.HIGH,
            "4": cls.CRITICAL, "critical": cls.CRITICAL, "crit": cls.CRITICAL,
            "severe": cls.CRITICAL, "fatal": cls.CRITICAL,
        }
        return mapping.get(s, cls.LOW)


class NormalizedAlert(BaseModel):
    """Canonical internal alert schema produced by the normalizer."""

    alert_id: UUID = Field(default_factory=uuid4)
    source: str
    device_type: DeviceType = DeviceType.UNKNOWN
    vendor: Optional[str] = None
    original_alert_id: Optional[str] = None
    timestamp: datetime
    trace_id: Optional[str] = None
    hostname: Optional[str] = None
    username: Optional[str] = None
    src_ip: Optional[str] = None
    dst_ip: Optional[str] = None
    dst_domain: Optional[str] = None
    src_port: Optional[int] = None
    dst_port: Optional[int] = None
    protocol: Optional[str] = None
    action: Optional[str] = None
    process_name: Optional[str] = None
    file_path: Optional[str] = None
    command_line: Optional[str] = None
    threat_category: Optional[str] = None
    severity: Severity = Severity.LOW
    rule_name: Optional[str] = None
    confidence: Optional[float] = None
    event_id: Optional[str] = None
    logon_type: Optional[str] = None
    target_account: Optional[str] = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    normalization_failed: bool = False
    normalization_errors: list[str] = Field(default_factory=list)

    @field_validator("src_ip", "dst_ip")
    @classmethod
    def _validate_ip(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        try:
            return str(ipaddress.ip_address(v))
        except (ValueError, TypeError):
            return None

    @field_validator("src_port", "dst_port", mode="before")
    @classmethod
    def _validate_port(cls, v: Any) -> Optional[int]:
        """Coerce port values to int in [0, 65535] or None. Never raises.

        Runs in ``mode="before"`` so that bad upstream data (e.g. the
        string ``"abc"`` from a malformed log) is silently dropped
        instead of triggering a pydantic ValidationError — a malformed
        port must degrade the single field, not the whole alert.
        """
        if v is None or v == "":
            return None
        try:
            iv = int(v)
        except (ValueError, TypeError):
            return None
        return iv if 0 <= iv <= 65535 else None

    @field_validator("timestamp")
    @classmethod
    def _ensure_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)

    @field_validator("confidence", mode="before")
    @classmethod
    def _validate_confidence(cls, v: Any) -> Optional[float]:
        """Coerce confidence to float in [0.0, 1.0] or None. Never raises."""
        if v is None or v == "":
            return None
        try:
            fv = float(v)
        except (ValueError, TypeError):
            return None
        return max(0.0, min(1.0, fv))


def check_completeness(
    alert: NormalizedAlert,
    fields: tuple[str, ...] = CORE_FIELDS,
) -> dict[str, Any]:
    """Return core-field completeness metrics for monitoring / tests."""
    present = 0
    missing: list[str] = []
    data = alert.model_dump()
    for name in fields:
        value = data.get(name)
        if value is None or value == "" or value == {}:
            missing.append(name)
        else:
            present += 1
    total = len(fields)
    ratio = present / total if total else 1.0
    return {
        "present": present,
        "total": total,
        "ratio": ratio,
        "missing": missing,
        "meets_threshold": ratio >= 0.95,
    }


def parse_timestamp(value: Any) -> Optional[datetime]:
    """Best-effort ISO-8601 / epoch timestamp parser. Returns UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        try:
            # Heuristic: values >1e12 are milliseconds.
            ts = float(value)
            if ts > 1e12:
                ts /= 1000.0
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        s = str(value).strip()
        # Normalize trailing 'Z' -> '+00:00' for fromisoformat.
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

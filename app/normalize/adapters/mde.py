"""Microsoft Defender for Endpoint adapter."""

from __future__ import annotations

from typing import Any, ClassVar

from app.normalize.adapters.base import BaseAdapter


class MDEAdapter(BaseAdapter):
    vendor = "Microsoft Defender for Endpoint"
    device_type = "edr"

    FIELD_MAP: ClassVar[dict[str, str]] = {
        "alertId": "alert_id",
        "id": "alert_id",
        "machineId": "hostname",
        "computerDnsName": "hostname",
        "severity": "severity",
        "category": "threat_category",
        "threatName": "rule_name",
        "detectionSource": "rule_name",
        "userName": "username",
        "userPrincipalName": "username",
        "processName": "process_name",
        "fileName": "process_name",
        "filePath": "file_path",
        "commandLine": "command_line",
        "alertCreationTime": "timestamp",
        "firstEventTime": "timestamp",
        "eventTime": "timestamp",
        "remoteUrl": "dst_domain",
        "url": "dst_domain",
        "confidence": "confidence",
    }

    def can_handle(self, raw: dict[str, Any]) -> bool:
        if not isinstance(raw, dict):
            return False
        keys = set(raw.keys())
        if {"alertId", "machineId"} & keys:
            return True
        vendor = str(raw.get("vendor", "")).lower()
        return "defender" in vendor or "microsoft" in vendor

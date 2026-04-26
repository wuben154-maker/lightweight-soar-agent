"""FortiGate adapter (firewall)."""

from __future__ import annotations

from typing import Any, ClassVar

from app.normalize.adapters.base import BaseAdapter


class FortiGateAdapter(BaseAdapter):
    vendor = "Fortinet FortiGate"
    device_type = "firewall"

    FIELD_MAP: ClassVar[dict[str, str]] = {
        "src": "src_ip",
        "srcip": "src_ip",
        "dst": "dst_ip",
        "dstip": "dst_ip",
        "dstname": "dst_domain",
        "hostname": "hostname",
        "devname": "hostname",
        "srcport": "src_port",
        "dstport": "dst_port",
        "proto": "protocol",
        "act": "action",
        "action": "action",
        "cat": "threat_category",
        "category": "threat_category",
        "severity": "severity",
        "level": "severity",
        "logid": "alert_id",
        "eventtime": "timestamp",
        "time": "timestamp",
        "date": "timestamp",
        "user": "username",
    }

    def can_handle(self, raw: dict[str, Any]) -> bool:
        if not isinstance(raw, dict):
            return False
        keys = set(raw.keys())
        if {"devname", "logid"} & keys:
            return True
        vendor = str(raw.get("vendor", "")).lower()
        return "fortinet" in vendor or "fortigate" in vendor

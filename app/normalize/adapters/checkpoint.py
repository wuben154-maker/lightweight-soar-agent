"""Check Point Gaia / SmartCenter firewall adapter."""

from __future__ import annotations

from typing import Any, ClassVar

from app.normalize.adapters.base import BaseAdapter


class CheckPointAdapter(BaseAdapter):
    """Check Point Gaia / R80.x security gateway SIEM connector."""

    vendor = "Check Point"
    device_type = "firewall"

    FIELD_MAP: ClassVar[dict[str, str]] = {
        # IP and port fields
        "src": "src_ip",
        "srcip": "src_ip",
        "source": "src_ip",
        "dst": "dst_ip",
        "dstip": "dst_ip",
        "destination": "dst_ip",
        "hostname": "hostname",
        "origin": "hostname",
        # Port fields
        "sport": "src_port",
        "src_port": "src_port",
        "srcport": "src_port",
        "dport": "dst_port",
        "dst_port": "dst_port",
        "dstport": "dst_port",
        # Protocol
        "proto": "protocol",
        "protocol": "protocol",
        # Action
        "action": "action",
        "act": "action",
        # Threat
        "threat_category": "threat_category",
        "cat": "threat_category",
        "severity": "severity",
        "level": "severity",
        # Identification
        "log_id": "alert_id",
        "id": "alert_id",
        "time": "timestamp",
        "timestamp": "timestamp",
        # User info
        "user": "username",
        "username": "username",
        "src_user": "username",
        "dst_user": "target_account",
        # Rule
        "rule": "rule_name",
        "rule_name": "rule_name",
        "policy": "rule_name",
        # Product info
        "product": "vendor",
        "vendor": "vendor",
    }

    def can_handle(self, raw: dict[str, Any]) -> bool:
        if not isinstance(raw, dict):
            return False
        keys = set(raw.keys())
        # Check Point typical fields — more inclusive than just CP-specific headers
        if {"src", "dst", "action", "proto"} & keys:
            return True
        # Product/vendor string match
        vendor = str(raw.get("vendor", "")).lower()
        product = str(raw.get("product", "")).lower()
        return "checkpoint" in vendor or "check point" in vendor or "gaia" in product

    def adapt(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Translate Check Point raw log into vendor-neutral dict."""
        out = super().adapt(raw)
        return out
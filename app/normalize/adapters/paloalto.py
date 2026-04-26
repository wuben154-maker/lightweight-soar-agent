"""Palo Alto Networks firewall adapter."""

from __future__ import annotations

from typing import Any, ClassVar

from app.normalize.adapters.base import BaseAdapter


class PaloAltoAdapter(BaseAdapter):
    """Palo Alto Networks PAN-OS firewall / Panorama SIEM connector."""

    vendor = "Palo Alto Networks"
    device_type = "firewall"

    FIELD_MAP: ClassVar[dict[str, str]] = {
        # IP and port fields
        "source": "src_ip",
        "src": "src_ip",
        "srcip": "src_ip",
        "destination": "dst_ip",
        "dst": "dst_ip",
        "dstip": "dst_ip",
        "hostname": "hostname",
        "host": "hostname",
        # Port fields
        "source_port": "src_port",
        "spt": "src_port",
        "sport": "src_port",
        "destination_port": "dst_port",
        "dpt": "dst_port",
        "dport": "dst_port",
        # Protocol and action
        "protocol": "protocol",
        "proto": "protocol",
        "action": "action",
        "act": "action",
        # Threat and security
        "threat_category": "threat_category",
        "cat": "threat_category",
        "category": "threat_category",
        "severity": "severity",
        "severity_num": "severity",
        # Identification
        "alert_id": "alert_id",
        "log_id": "alert_id",
        "time": "timestamp",
        "timestamp": "timestamp",
        "datetime": "timestamp",
        # User and host info
        "user": "username",
        "username": "username",
        "src_user": "username",
        "dst_user": "target_account",
        # Application and content
        "app": "process_name",
        "application": "process_name",
        "url": "dst_domain",
        "domain": "dst_domain",
        "file": "file_path",
        "filename": "file_path",
        # Rule info
        "rule": "rule_name",
        "rule_name": "rule_name",
        "policy": "rule_name",
    }

    def can_handle(self, raw: dict[str, Any]) -> bool:
        if not isinstance(raw, dict):
            return False
        keys = set(raw.keys())
        # PA logs use "source" and "destination" (not "src"/"dst")
        # and typically have "action" + either "source" or "destination"
        if {"source", "destination", "action"} & keys:
            return True
        vendor = str(raw.get("vendor", "")).lower()
        return "palo" in vendor or "pan" in vendor

    def adapt(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Translate PA PAN-OS raw log into vendor-neutral dict."""
        out = super().adapt(raw)
        return out
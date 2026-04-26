"""Unit tests for the normalization layer (采集Agent)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.normalize.adapters.fortigate import FortiGateAdapter
from app.normalize.adapters.mde import MDEAdapter
from app.normalize.field_mapper import (
    CORE_FIELDS,
    DeviceType,
    NormalizedAlert,
    Severity,
    check_completeness,
    parse_timestamp,
)
from app.normalize.parsers.edr import EDRParser
from app.normalize.parsers.firewall import FirewallParser
from app.normalize.parsers.windows_event import WindowsEventParser
from app.normalize.service import NormalizeService


def test_severity_coerce_numeric_and_text() -> None:
    assert Severity.coerce("high") is Severity.HIGH
    assert Severity.coerce("Critical") is Severity.CRITICAL
    assert Severity.coerce(4) is Severity.CRITICAL
    assert Severity.coerce("unknown-garbage") is Severity.LOW
    assert Severity.coerce(None) is Severity.LOW


def test_parse_timestamp_handles_iso_and_epoch() -> None:
    dt = parse_timestamp("2026-04-24T10:00:00Z")
    assert dt is not None and dt.tzinfo is timezone.utc
    dt2 = parse_timestamp(1745490000)
    assert dt2 is not None and dt2.tzinfo is timezone.utc
    assert parse_timestamp("not a timestamp") is None
    assert parse_timestamp(None) is None


def test_normalized_alert_rejects_invalid_ip_but_does_not_raise() -> None:
    alert = NormalizedAlert(
        source="t",
        timestamp=datetime.now(timezone.utc),
        src_ip="not an ip",
        dst_ip="10.0.0.1",
    )
    assert alert.src_ip is None
    assert alert.dst_ip == "10.0.0.1"


def test_mde_adapter_maps_core_fields() -> None:
    raw = {
        "alertId": "AL-1",
        "machineId": "host-01",
        "severity": "High",
        "category": "Malware",
        "userName": "alice",
        "processName": "cmd.exe",
        "commandLine": "cmd /c whoami",
        "alertCreationTime": "2026-04-24T08:00:00Z",
        "unknownField": "x",
    }
    a = MDEAdapter()
    assert a.can_handle(raw)
    out = a.adapt(raw)
    assert out["alert_id"] == "AL-1"
    assert out["hostname"] == "host-01"
    assert out["threat_category"] == "Malware"
    assert out["process_name"] == "cmd.exe"
    assert a.get_unmapped_fields() == ["unknownField"]


def test_fortigate_adapter_maps_core_fields() -> None:
    raw = {
        "src": "10.0.0.1",
        "dst": "8.8.8.8",
        "srcport": 1234,
        "dstport": 80,
        "proto": "tcp",
        "act": "deny",
        "cat": "malware",
        "severity": "high",
        "logid": "0001",
        "eventtime": "2026-04-24T09:00:00Z",
        "extra": "keep-me",
    }
    a = FortiGateAdapter()
    assert a.can_handle({**raw, "devname": "fw-1"})
    out = a.adapt(raw)
    assert out["src_ip"] == "10.0.0.1"
    assert out["dst_ip"] == "8.8.8.8"
    assert out["action"] == "deny"
    assert out["threat_category"] == "malware"
    assert "extra" in a.get_unmapped_fields()


def test_edr_parser_normal_payload() -> None:
    parser = EDRParser()
    payload = {
        "device_type": "edr",
        "vendor": "Generic EDR",
        "alert_id": "EDR-1",
        "timestamp": "2026-04-24T10:00:00Z",
        "hostname": "h1",
        "username": "bob",
        "process_name": "powershell.exe",
        "command_line": "powershell -enc ...",
        "threat_category": "suspicious_process",
        "severity": "High",
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="test", raw_payload=payload)
    assert res.ok
    assert res.alert.device_type == DeviceType.EDR
    assert res.alert.severity == Severity.HIGH
    assert res.alert.original_alert_id == "EDR-1"


def test_firewall_parser_invalid_ip_is_flagged_but_does_not_crash() -> None:
    parser = FirewallParser()
    payload = {
        "device_type": "firewall",
        "timestamp": "2026-04-24T10:00:00Z",
        "src_ip": "999.999.0.1",
        "dst_ip": "10.0.0.2",
        "action": "deny",
        "severity": "medium",
    }
    res = parser.parse(payload, source="t", raw_payload=payload)
    assert res.alert.src_ip is None
    assert res.alert.dst_ip == "10.0.0.2"
    assert any("invalid_ip" in e for e in res.errors)


def test_windows_event_parser_4625() -> None:
    parser = WindowsEventParser()
    payload = {
        "EventID": 4625,
        "TimeCreated": "2026-04-24T10:00:00Z",
        "Computer": "WIN-01",
        "TargetUserName": "admin",
        "LogonType": "3",
        "IpAddress": "10.0.0.9",
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="wef", raw_payload=payload)
    assert res.ok
    assert res.alert.event_id == "4625"
    assert res.alert.username == "admin"
    assert res.alert.src_ip == "10.0.0.9"
    assert res.alert.threat_category == "authentication"
    assert res.alert.severity == Severity.MEDIUM


def test_windows_event_parser_unsupported_id_marks_failed() -> None:
    parser = WindowsEventParser()
    payload = {"EventID": 9999, "TimeCreated": "2026-04-24T10:00:00Z"}
    # can_parse returns False for 9999, but direct parse() must still not crash
    res = parser.parse(payload, source="wef", raw_payload=payload)
    assert res.alert.normalization_failed is True


def test_normalize_service_end_to_end_mde() -> None:
    svc = NormalizeService()
    raw = {
        "alertId": "A-1",
        "machineId": "host-01",
        "severity": "Critical",
        "category": "Ransomware",
        "alertCreationTime": "2026-04-24T08:00:00Z",
        "processName": "evil.exe",
    }
    res = svc.normalize(raw, source="mde-webhook")
    assert res.ok
    assert res.alert.vendor == "Microsoft Defender for Endpoint"
    assert res.alert.device_type == DeviceType.EDR
    assert res.alert.severity == Severity.CRITICAL
    assert res.alert.threat_category == "Ransomware"


def test_normalize_service_end_to_end_fortigate() -> None:
    svc = NormalizeService()
    raw = {
        "devname": "fw-01",
        "logid": "0001",
        "src": "10.0.0.1",
        "dst": "8.8.8.8",
        "srcport": 1234,
        "dstport": 53,
        "proto": "udp",
        "act": "blocked",
        "cat": "malware",
        "severity": "high",
        "eventtime": "2026-04-24T09:00:00Z",
    }
    res = svc.normalize(raw, source="fg-syslog")
    assert res.ok
    assert res.alert.device_type == DeviceType.FIREWALL
    assert res.alert.src_ip == "10.0.0.1"
    assert res.alert.action == "blocked"


def test_normalize_service_handles_non_dict_without_crash() -> None:
    svc = NormalizeService()
    res = svc.normalize("a raw string", source="s")
    assert res.alert.normalization_failed is True
    assert "raw_not_dict" in res.errors


def test_normalize_service_completeness_on_minimal_payload() -> None:
    svc = NormalizeService()
    raw = {"event_id": "4624", "TimeCreated": "2026-04-24T10:00:00Z"}
    res = svc.normalize(raw, source="wef")
    report = check_completeness(res.alert)
    assert (
        report["present"] >= 5
    )  # alert_id/source/device_type/vendor/timestamp/severity/raw_payload


def test_normalize_service_preserves_ingest_alert_id() -> None:
    import uuid

    svc = NormalizeService()
    fixed_id = uuid.uuid4()
    record = {
        "alert_id": fixed_id,
        "source": "mde",
        "trace_id": "t1",
        "raw_payload": {
            "alertId": "A",
            "machineId": "h",
            "severity": "High",
            "alertCreationTime": "2026-04-24T08:00:00Z",
        },
    }
    alert = asyncio.run(svc.handle(record))
    assert alert.alert_id == fixed_id
    assert svc.normalized and svc.normalized[0] is alert


def test_core_fields_list_is_sane() -> None:
    assert "alert_id" in CORE_FIELDS


# ---------------------------------------------------------------------------
# Table-driven batches — expanding coverage to satisfy the ≥50 test baseline.
# ---------------------------------------------------------------------------
import pytest  # noqa: E402


@pytest.mark.parametrize(
    "value,expected",
    [
        ("low", Severity.LOW),
        ("LOW", Severity.LOW),
        ("info", Severity.LOW),
        ("informational", Severity.LOW),
        ("1", Severity.LOW),
        (1, Severity.LOW),
        ("medium", Severity.MEDIUM),
        ("warning", Severity.MEDIUM),
        ("2", Severity.MEDIUM),
        ("HIGH", Severity.HIGH),
        ("error", Severity.HIGH),
        (3, Severity.HIGH),
        ("critical", Severity.CRITICAL),
        ("severe", Severity.CRITICAL),
        ("fatal", Severity.CRITICAL),
        (4, Severity.CRITICAL),
        ("", Severity.LOW),
        ("unknown-x", Severity.LOW),
        (None, Severity.LOW),
    ],
)
def test_severity_coerce_matrix(value, expected) -> None:
    assert Severity.coerce(value) is expected


@pytest.mark.parametrize(
    "value,should_parse",
    [
        ("2026-04-24T10:00:00Z", True),
        ("2026-04-24T10:00:00+00:00", True),
        ("2026-04-24T18:00:00+08:00", True),
        (1745490000, True),  # epoch seconds
        (1745490000000, True),  # epoch ms
        (1745490000.5, True),
        ("2026/04/24", False),
        ("not a date", False),
        ("", False),
        (None, False),
    ],
)
def test_parse_timestamp_matrix(value, should_parse) -> None:
    out = parse_timestamp(value)
    if should_parse:
        assert out is not None
        assert out.tzinfo is timezone.utc
    else:
        assert out is None


@pytest.mark.parametrize(
    "src_ip,dst_ip,expect_src,expect_dst",
    [
        ("10.0.0.1", "8.8.8.8", "10.0.0.1", "8.8.8.8"),
        ("::1", "fe80::1", "::1", "fe80::1"),
        ("2001:db8::1", "10.0.0.1", "2001:db8::1", "10.0.0.1"),
        ("999.1.1.1", "10.0.0.1", None, "10.0.0.1"),
        ("not-an-ip", "", None, None),
        ("", "", None, None),
    ],
)
def test_normalized_alert_ip_matrix(src_ip, dst_ip, expect_src, expect_dst) -> None:
    a = NormalizedAlert(
        source="t",
        timestamp=datetime.now(timezone.utc),
        src_ip=src_ip,
        dst_ip=dst_ip,
    )
    assert a.src_ip == expect_src
    assert a.dst_ip == expect_dst


@pytest.mark.parametrize(
    "src_port,dst_port,expect_src,expect_dst",
    [
        (0, 65535, 0, 65535),
        (80, 443, 80, 443),
        (-1, 70000, None, None),
        ("80", "443", 80, 443),
        ("abc", None, None, None),
        ("", "", None, None),
        (3.14, 99.9, 3, 99),
    ],
)
def test_normalized_alert_port_matrix(src_port, dst_port, expect_src, expect_dst) -> None:
    a = NormalizedAlert(
        source="t",
        timestamp=datetime.now(timezone.utc),
        src_port=src_port,
        dst_port=dst_port,
    )
    assert a.src_port == expect_src
    assert a.dst_port == expect_dst


def test_normalized_alert_timestamp_naive_is_coerced_utc() -> None:
    naive = datetime(2026, 4, 24, 10, 0, 0)
    a = NormalizedAlert(source="t", timestamp=naive)
    assert a.timestamp.tzinfo is timezone.utc


def test_normalized_alert_timestamp_nonutc_converted() -> None:
    from datetime import timedelta

    aware = datetime(2026, 4, 24, 18, 0, 0, tzinfo=timezone(timedelta(hours=8)))
    a = NormalizedAlert(source="t", timestamp=aware)
    assert a.timestamp.tzinfo is timezone.utc
    assert a.timestamp.hour == 10


def test_check_completeness_all_core_fields_present() -> None:
    a = NormalizedAlert(
        alert_id="a1",
        source="EDR",
        device_type=DeviceType.EDR,
        vendor="v",
        original_alert_id="orig-1",
        timestamp=datetime.now(timezone.utc),
        trace_id="trace-123",
        threat_category="malware",
        severity=Severity.HIGH,
        raw_payload={"k": 1},
    )
    r = check_completeness(a)
    assert r["meets_threshold"] is True
    assert r["ratio"] == 1.0
    assert r["missing"] == []


def test_check_completeness_below_threshold() -> None:
    a = NormalizedAlert(alert_id="a1", source="s", timestamp=datetime.now(timezone.utc))
    r = check_completeness(a)
    # alert_id/source_type/occurred_at present; many others missing
    assert r["meets_threshold"] is False
    assert "vendor" in r["missing"]
    assert "threat_category" in r["missing"]


@pytest.mark.parametrize(
    "raw_key,target_key,sample_value",
    [
        ("alertId", "alert_id", "A-1"),
        ("id", "alert_id", "A-2"),
        ("machineId", "hostname", "host-1"),
        ("computerDnsName", "hostname", "host.local"),
        ("severity", "severity", "High"),
        ("category", "threat_category", "Malware"),
        ("threatName", "rule_name", "Trojan.X"),
        ("detectionSource", "rule_name", "AV"),
        ("userName", "username", "alice"),
        ("userPrincipalName", "username", "alice@corp"),
        ("processName", "process_name", "cmd.exe"),
        ("fileName", "process_name", "a.dll"),
        ("filePath", "file_path", "C:\\x"),
        ("commandLine", "command_line", "whoami"),
        ("alertCreationTime", "timestamp", "2026-04-24T08:00:00Z"),
        ("firstEventTime", "timestamp", "2026-04-24T08:00:00Z"),
        ("eventTime", "timestamp", "2026-04-24T08:00:00Z"),
    ],
)
def test_mde_adapter_field_map_entries(raw_key, target_key, sample_value) -> None:
    a = MDEAdapter()
    out = a.adapt({raw_key: sample_value})
    assert out[target_key] == sample_value


@pytest.mark.parametrize(
    "raw_key,target_key,sample_value",
    [
        ("src", "src_ip", "10.0.0.1"),
        ("srcip", "src_ip", "10.0.0.1"),
        ("dst", "dst_ip", "8.8.8.8"),
        ("dstip", "dst_ip", "8.8.8.8"),
        ("srcport", "src_port", 1234),
        ("dstport", "dst_port", 80),
        ("proto", "protocol", "tcp"),
        ("act", "action", "deny"),
        ("cat", "threat_category", "malware"),
        ("category", "threat_category", "malware"),
        ("severity", "severity", "high"),
        ("level", "severity", "high"),
        ("logid", "alert_id", "0001"),
        ("eventtime", "timestamp", "2026-04-24T09:00:00Z"),
        ("devname", "hostname", "fw-1"),
        ("user", "username", "bob"),
    ],
)
def test_fortigate_adapter_field_map_entries(raw_key, target_key, sample_value) -> None:
    a = FortiGateAdapter()
    out = a.adapt({raw_key: sample_value})
    assert out[target_key] == sample_value


def test_adapter_mapping_coverage_report() -> None:
    a = MDEAdapter()
    raw = {"alertId": "x", "machineId": "h", "zzz_unknown": 1}
    cov = a.mapping_coverage(raw)
    assert cov["total"] == 3
    assert cov["mapped"] == 2
    assert "zzz_unknown" in cov["unmapped"]
    assert 0.6 < cov["ratio"] < 0.7


def test_adapter_non_dict_does_not_crash() -> None:
    a = FortiGateAdapter()
    out = a.adapt("not a dict")  # type: ignore[arg-type]
    assert out["vendor"] == "Fortinet FortiGate"
    assert a.get_unmapped_fields() == []


def test_adapter_can_handle_rejects_non_dict() -> None:
    assert MDEAdapter().can_handle(None) is False  # type: ignore[arg-type]
    assert FortiGateAdapter().can_handle("x") is False  # type: ignore[arg-type]


def test_mde_adapter_detects_by_vendor_string() -> None:
    a = MDEAdapter()
    assert a.can_handle({"vendor": "Microsoft Defender for Endpoint"}) is True


def test_fortigate_adapter_detects_by_vendor_string() -> None:
    a = FortiGateAdapter()
    assert a.can_handle({"vendor": "Fortinet"}) is True


@pytest.mark.parametrize("event_id", ["4624", "4625", "4672", "4688"])
def test_windows_event_parser_supported_ids(event_id) -> None:
    parser = WindowsEventParser()
    payload = {
        "EventID": event_id,
        "TimeCreated": "2026-04-24T10:00:00Z",
        "Computer": "WIN",
        "TargetUserName": "u",
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="wef", raw_payload=payload)
    assert res.alert.normalization_failed is False
    assert res.alert.event_id == event_id


def test_windows_event_parser_missing_timestamp_uses_now_and_flags_error() -> None:
    parser = WindowsEventParser()
    payload = {"EventID": "4624", "Computer": "C"}
    res = parser.parse(payload, source="wef", raw_payload=payload)
    assert "timestamp_missing_or_invalid" in res.errors
    assert res.alert.timestamp.tzinfo is timezone.utc


def test_edr_parser_rejects_non_dict() -> None:
    res = EDRParser().parse("not dict", source="t", raw_payload=None)  # type: ignore[arg-type]
    assert res.alert.normalization_failed is True
    assert "payload_not_dict" in res.errors


def test_firewall_parser_rejects_non_dict() -> None:
    res = FirewallParser().parse(None, source="t", raw_payload=None)  # type: ignore[arg-type]
    assert res.alert.normalization_failed is True


def test_edr_parser_can_parse_by_device_type() -> None:
    assert EDRParser().can_parse({"device_type": "EDR"}) is True


def test_firewall_parser_can_parse_by_device_type() -> None:
    assert FirewallParser().can_parse({"device_type": "firewall"}) is True


def test_normalize_service_parser_priority_winevent_beats_edr() -> None:
    svc = NormalizeService()
    raw = {
        "EventID": "4688",
        "TimeCreated": "2026-04-24T10:00:00Z",
        "NewProcessName": "cmd.exe",  # would also match EDR hints
        "CommandLine": "cmd /c x",
    }
    res = svc.normalize(raw, source="wef")
    assert res.alert.device_type == DeviceType.WINDOWS_EVENT


def test_normalize_service_register_custom_adapter() -> None:
    svc = NormalizeService()
    from app.normalize.adapters.base import BaseAdapter

    class CustomAdapter(BaseAdapter):
        vendor = "Acme"
        device_type = "edr"
        FIELD_MAP = {"acme_id": "alert_id"}

        def can_handle(self, raw):
            return isinstance(raw, dict) and "acme_id" in raw

    svc.register_adapter(CustomAdapter())
    res = svc.normalize(
        {"acme_id": "X1", "timestamp": "2026-04-24T10:00:00Z"},
        source="acme",
    )
    assert res.alert.vendor == "Acme"
    assert res.alert.original_alert_id == "X1"


def test_normalize_service_async_handle_without_sink_stores_in_memory() -> None:
    svc = NormalizeService()
    record = {
        "alert_id": None,
        "source": "mde",
        "raw_payload": {
            "alertId": "A",
            "machineId": "h",
            "severity": "Medium",
            "alertCreationTime": "2026-04-24T08:00:00Z",
        },
    }
    alert = asyncio.run(svc.handle(record))
    assert alert in svc.normalized


def test_normalize_service_sink_is_called() -> None:
    captured: list = []

    async def sink(alert) -> None:
        captured.append(alert)

    svc = NormalizeService(sink=sink)
    record = {
        "source": "fg",
        "raw_payload": {
            "devname": "fw",
            "src": "10.0.0.1",
            "dst": "8.8.8.8",
            "eventtime": "2026-04-24T09:00:00Z",
        },
    }
    asyncio.run(svc.handle(record))
    assert captured and captured[0].vendor == "Fortinet FortiGate"


def test_normalize_service_sink_failure_does_not_raise() -> None:
    async def sink(alert) -> None:
        raise RuntimeError("sink down")

    svc = NormalizeService(sink=sink)
    record = {
        "source": "mde",
        "raw_payload": {
            "alertId": "x",
            "machineId": "h",
            "alertCreationTime": "2026-04-24T08:00:00Z",
        },
    }
    # Must not propagate even though sink raises.
    alert = asyncio.run(svc.handle(record))
    assert alert is not None


def test_passthrough_adapter_preserves_canonical_payload() -> None:
    from app.normalize.adapters.base import PassThroughAdapter

    a = PassThroughAdapter()
    raw = {"alert_id": "X", "severity": "High", "timestamp": "2026-04-24T10:00:00Z"}
    out = a.adapt(raw)
    assert out["alert_id"] == "X"
    assert "vendor" in out
    assert a.get_unmapped_fields() == []
    assert "timestamp" in CORE_FIELDS


# ---------------------------------------------------------------------------
# PaloAltoAdapter tests
# ---------------------------------------------------------------------------
from app.normalize.adapters.paloalto import PaloAltoAdapter


def test_paloalto_adapter_maps_core_fields() -> None:
    raw = {
        "source": "10.0.0.1",
        "destination": "8.8.8.8",
        "sport": 1234,
        "dport": 443,
        "proto": "tcp",
        "action": "allow",
        "threat_category": "malware",
        "severity": "high",
        "log_id": "PA-001",
        "time": "2026-04-24T09:00:00Z",
        "user": "alice",
    }
    a = PaloAltoAdapter()
    assert a.can_handle(raw)
    out = a.adapt(raw)
    assert out["src_ip"] == "10.0.0.1"
    assert out["dst_ip"] == "8.8.8.8"
    assert out["src_port"] == 1234
    assert out["dst_port"] == 443
    assert out["action"] == "allow"
    assert out["threat_category"] == "malware"
    assert out["alert_id"] == "PA-001"
    assert out["username"] == "alice"


def test_paloalto_adapter_detects_by_vendor_string() -> None:
    a = PaloAltoAdapter()
    assert a.can_handle({"vendor": "Palo Alto Networks"}) is True
    assert a.can_handle({"vendor": "pan-os"}) is True


def test_paloalto_adapter_rejects_non_dict() -> None:
    assert PaloAltoAdapter().can_handle(None) is False
    assert PaloAltoAdapter().can_handle("x") is False


# ---------------------------------------------------------------------------
# CheckPointAdapter tests
# ---------------------------------------------------------------------------
from app.normalize.adapters.checkpoint import CheckPointAdapter


def test_checkpoint_adapter_maps_core_fields() -> None:
    raw = {
        "src": "192.168.1.100",
        "dst": "10.0.0.1",
        "sport": 8080,
        "dport": 80,
        "proto": "tcp",
        "action": "drop",
        "cat": "virus",
        "severity": "critical",
        "log_id": "CP-002",
        "time": "2026-04-24T09:00:00Z",
        "user": "bob",
    }
    a = CheckPointAdapter()
    assert a.can_handle(raw)
    out = a.adapt(raw)
    assert out["src_ip"] == "192.168.1.100"
    assert out["dst_ip"] == "10.0.0.1"
    assert out["src_port"] == 8080
    assert out["dst_port"] == 80
    assert out["action"] == "drop"
    assert out["threat_category"] == "virus"
    assert out["alert_id"] == "CP-002"


def test_checkpoint_adapter_detects_by_vendor_string() -> None:
    a = CheckPointAdapter()
    assert a.can_handle({"vendor": "Check Point"}) is True
    assert a.can_handle({"product": "Gaia"}) is True


def test_checkpoint_adapter_rejects_non_dict() -> None:
    assert CheckPointAdapter().can_handle(None) is False
    assert CheckPointAdapter().can_handle(123) is False


# ---------------------------------------------------------------------------
# SyslogParser tests
# ---------------------------------------------------------------------------
from app.normalize.parsers.syslog import SyslogParser


def test_syslog_parser_rfc5424() -> None:
    parser = SyslogParser()
    payload = {
        "format": "rfc5424",
        "hostname": "fw-01",
        "app_name": "FortiGate",
        "severity_num": 3,
        "timestamp": "2026-04-24T09:00:00Z",
        "message": "traffic blocked",
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="syslog", raw_payload=payload)
    assert res.ok
    assert res.alert.device_type == "firewall"
    assert res.alert.vendor == "generic/syslog"
    assert res.alert.hostname == "fw-01"
    assert res.alert.severity == "High"


def test_syslog_parser_cef() -> None:
    parser = SyslogParser()
    payload = {
        "format": "cef",
        "vendor": "Fortinet",
        "product": "FortiGate",
        "signature_id": "CEF-001",
        "name": "Blocked Traffic",
        "severity": "5",
        "hostname": "fw-02",
        "extension": {
            "src": "10.0.0.1",
            "dst": "8.8.8.8",
            "spt": 1234,
            "dpt": 80,
            "act": "deny",
            "cat": "malware",
        },
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="fg-syslog", raw_payload=payload)
    assert res.ok
    assert res.alert.vendor == "Fortinet"
    assert res.alert.original_alert_id == "CEF-001"
    assert res.alert.src_ip == "10.0.0.1"
    assert res.alert.dst_ip == "8.8.8.8"
    assert res.alert.action == "deny"
    assert res.alert.threat_category == "malware"


def test_syslog_parser_rfc3164() -> None:
    parser = SyslogParser()
    payload = {
        "format": "rfc3164",
        "hostname": "linux-server",
        "tag": "sshd",
        "severity_num": 4,
        "timestamp": "Apr 24 09:00:00",
        "message": "Failed password",
    }
    assert parser.can_parse(payload)
    res = parser.parse(payload, source="syslog", raw_payload=payload)
    assert res.ok
    assert res.alert.hostname == "linux-server"


def test_syslog_parser_rejects_non_dict() -> None:
    parser = SyslogParser()
    res = parser.parse("not a dict", source="s", raw_payload=None)
    assert res.alert.normalization_failed is True


def test_syslog_parser_unknown_format_falls_back_to_hostname_check() -> None:
    parser = SyslogParser()
    # Unknown format but has hostname + message
    payload = {"hostname": "srv", "message": "hello"}
    assert parser.can_parse(payload) is True
    res = parser.parse(payload, source="test", raw_payload=payload)
    assert res.ok


# ---------------------------------------------------------------------------
# NormalizeService now has 4 adapters + SyslogParser
# ---------------------------------------------------------------------------


def test_normalize_service_has_paloalto_adapter() -> None:
    svc = NormalizeService()
    raw = {
        "source": "10.0.0.1",
        "destination": "8.8.8.8",
        "action": "allow",
        "proto": "tcp",
        "time": "2026-04-24T09:00:00Z",
    }
    res = svc.normalize(raw, source="pan-webhook")
    assert res.alert.vendor == "Palo Alto Networks"
    assert res.alert.device_type == "firewall"


def test_normalize_service_has_checkpoint_adapter() -> None:
    svc = NormalizeService()
    raw = {
        "src": "192.168.1.1",
        "dst": "10.0.0.1",
        "action": "drop",
        "proto": "tcp",
        "time": "2026-04-24T09:00:00Z",
    }
    res = svc.normalize(raw, source="cp-syslog")
    assert res.alert.vendor == "Check Point"
    assert res.alert.device_type == "firewall"


def test_normalize_service_syslog_parser_cef() -> None:
    svc = NormalizeService()
    raw = {
        "format": "cef",
        "vendor": "VendorX",
        "signature_id": "SIG-1",
        "name": "Test Alert",
        "severity": "6",
        "extension": {"src": "1.2.3.4", "dst": "5.6.7.8", "act": "blocked"},
    }
    res = svc.normalize(raw, source="fg-syslog")
    assert res.alert.device_type == "firewall"
    assert res.alert.vendor == "VendorX"
    assert res.alert.src_ip == "1.2.3.4"
    assert res.alert.action == "blocked"


# ---------------------------------------------------------------------------
# YAML field mapping tests
# ---------------------------------------------------------------------------


def test_base_adapter_load_from_yaml_file_not_found_is_silent() -> None:
    from app.normalize.adapters.base import BaseAdapter

    # Should not raise even if file doesn't exist
    BaseAdapter.load_from_yaml("/nonexistent/path/field_mapping.yaml")
    BaseAdapter.reset_yaml_mappings()


def test_base_adapter_load_from_yaml_updates_field_map() -> None:
    from app.normalize.adapters.base import BaseAdapter
    import tempfile, os

    # Create a temp YAML that adds customField mapping to MDE
    yaml_content = """
adapters:
  Microsoft Defender for Endpoint:
    device_type: edr
    field_map:
      customField: alert_id
      customHost: hostname
"""
    with tempfile.NamedTemporaryFile(
        suffix=".yaml", mode="w", delete=False, encoding="utf-8"
    ) as f:
        f.write(yaml_content)
        tmp_path = f.name

    try:
        BaseAdapter.reset_yaml_mappings()
        BaseAdapter.load_from_yaml(tmp_path)

        # Reload normalize service to pick up YAML
        from app.normalize.service import NormalizeService

        svc = NormalizeService()
        # Valid MDE payload that triggers MDEAdapter.can_handle=true,
        # plus custom fields that YAML maps
        raw = {
            "alertId": "AL-STD",         # standard MDE field → can_handle=true
            "machineId": "host-std",      # standard MDE field
            "severity": "High",
            "alertCreationTime": "2026-04-24T08:00:00Z",
            "customField": "CUST-001",   # YAML field → alert_id
            "customHost": "custom-host", # YAML field → hostname
        }
        res = svc.normalize(raw, source="test-yaml")
        assert res.ok
        assert res.alert.original_alert_id == "CUST-001"  # YAML override
        assert res.alert.hostname == "custom-host"        # YAML override
    finally:
        os.unlink(tmp_path)
        BaseAdapter.reset_yaml_mappings()


def test_yaml_field_map_merges_with_hardcoded() -> None:
    from app.normalize.adapters.base import BaseAdapter
    import tempfile, os

    yaml_content = """
adapters:
  Microsoft Defender for Endpoint:
    device_type: edr
    field_map:
      newField: username
"""
    with tempfile.NamedTemporaryFile(
        suffix=".yaml", mode="w", delete=False, encoding="utf-8"
    ) as f:
        f.write(yaml_content)
        tmp_path = f.name

    try:
        BaseAdapter.reset_yaml_mappings()
        BaseAdapter.load_from_yaml(tmp_path)

        adapter = MDEAdapter()
        raw = {"alertId": "X", "newField": "alice"}
        out = adapter.adapt(raw)
        # YAML field should be merged with hardcoded
        assert out["alert_id"] == "X"
        assert out["username"] == "alice"
    finally:
        os.unlink(tmp_path)
        BaseAdapter.reset_yaml_mappings()


def test_yaml_load_skips_without_yaml_lib() -> None:
    from app.normalize.adapters.base import BaseAdapter
    import sys

    # Ensure yaml not present
    saved = None
    if "yaml" in sys.modules:
        saved = sys.modules.pop("yaml")
    try:
        BaseAdapter.reset_yaml_mappings()
        BaseAdapter.load_from_yaml("/fake/path.yaml")  # should not raise
    finally:
        if saved is not None:
            sys.modules["yaml"] = saved
        BaseAdapter.reset_yaml_mappings()


def test_reset_yaml_clears_all_mappings() -> None:
    from app.normalize.adapters.base import BaseAdapter, _YAML_FIELD_MAPS

    BaseAdapter.reset_yaml_mappings()
    assert len(_YAML_FIELD_MAPS) == 0

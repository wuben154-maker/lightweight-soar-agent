"""Generate 50+ MDE alert samples and persist to mde_samples.json.

Used only at test-data-prep time; the resulting JSON is what tests load.
Re-run with: python -m tests.test_data.generate_samples
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

OUT = Path(__file__).parent

SEVERITIES = ["informational", "low", "medium", "high", "critical"]
CATEGORIES = [
    "Malware",
    "SuspiciousActivity",
    "CommandAndControl",
    "InitialAccess",
    "Execution",
    "Persistence",
    "PrivilegeEscalation",
    "DefenseEvasion",
    "CredentialAccess",
    "Discovery",
    "LateralMovement",
    "Collection",
    "Exfiltration",
    "Impact",
]
HOSTS = [f"win-{i:03d}" for i in range(1, 30)] + [f"srv-{i:03d}" for i in range(1, 10)]
USERS = ["alice", "bob", "carol", "dave", "eve", "svc_backup", "svc_sql", "administrator", "SYSTEM"]
INTERNAL_IPS = [f"10.0.{i}.{j}" for i in range(5) for j in range(1, 10)]
EXTERNAL_IPS = ["45.77.1.1", "104.21.2.2", "185.199.3.3", "8.8.8.8", "1.1.1.1"]
FILES = [
    r"C:\Users\Public\mimikatz.exe",
    r"C:\Windows\Temp\rundll32_payload.dll",
    r"C:\ProgramData\svchost_evil.exe",
    r"C:\Users\alice\Downloads\invoice.js",
    r"C:\Temp\cobalt.ps1",
]

BASE = datetime(2026, 4, 20, 0, 0, 0, tzinfo=timezone.utc)


def _ts(offset_min: int) -> str:
    return (BASE + timedelta(minutes=offset_min)).isoformat()


# --------------------------------------------------------------------- #
# MDE
# --------------------------------------------------------------------- #
def gen_mde(n: int = 55) -> list[dict]:
    out = []
    for i in range(n):
        out.append(
            {
                "alertId": f"da637{i:010d}",
                "incidentId": f"mde-inc-{i // 3}",
                "assignedTo": None,
                "severity": random.choice(SEVERITIES),
                "status": random.choice(["New", "InProgress", "Resolved"]),
                "classification": None,
                "determination": None,
                "investigationState": "Unknown",
                "detectionSource": "WindowsDefenderAtp",
                "category": random.choice(CATEGORIES),
                "title": f"MDE alert #{i}",
                "description": f"Synthetic MDE event {i} for test coverage",
                "alertCreationTime": _ts(i),
                "firstEventTime": _ts(i - 1),
                "lastEventTime": _ts(i),
                "resolvedTime": None,
                "machineId": random.choice(HOSTS),
                "computerDnsName": random.choice(HOSTS) + ".corp.local",
                "rbacGroupName": "default",
                "aadTenantId": str(uuid4()),
                "threatFamilyName": random.choice(["Emotet", "Cobalt", "Mimikatz", None]),
                "mitreTechniques": [random.choice(["T1059", "T1003", "T1078", "T1053"])],
                "relatedUser": {"userName": random.choice(USERS)},
                "evidence": [
                    {
                        "entityType": "File",
                        "sha256": "".join(random.choices("0123456789abcdef", k=64)),
                        "fileName": Path(random.choice(FILES)).name,
                        "filePath": random.choice(FILES),
                    },
                    {
                        "entityType": "Ip",
                        "ipAddress": random.choice(INTERNAL_IPS + EXTERNAL_IPS),
                    },
                ],
            }
        )
    # Edge cases
    out.append({"alertId": "malformed-json-missing-severity", "title": "x"})  # missing fields
    out.append({"alertId": "", "severity": "critical", "title": ""})  # empty strings
    out.append({"alertId": "unicode-测试-🔥", "severity": "high", "title": "中文告警"})
    return out


# --------------------------------------------------------------------- #
# FortiGate
# --------------------------------------------------------------------- #
def gen_fortigate(n: int = 55) -> list[dict]:
    out = []
    for i in range(n):
        out.append(
            {
                "logid": f"01000{i:05d}",
                "type": "traffic",
                "subtype": random.choice(["forward", "local", "multicast"]),
                "level": random.choice(["notice", "warning", "error", "critical"]),
                "time": _ts(i),
                "devname": f"FGT-{i % 4}",
                "devid": f"FGT60F{i:010d}",
                "srcip": random.choice(INTERNAL_IPS + EXTERNAL_IPS),
                "dstip": random.choice(INTERNAL_IPS + EXTERNAL_IPS),
                "srcport": random.randint(1024, 65535),
                "dstport": random.choice([22, 80, 443, 3389, 445, 1433]),
                "proto": random.choice([6, 17]),
                "action": random.choice(["deny", "accept", "block"]),
                "policyid": random.randint(1, 50),
                "user": random.choice(USERS),
                "msg": f"Synthetic fortigate event {i}",
                "attack": random.choice(["Brute.Force.SSH", "SQL.Injection", None]),
                "severity": random.choice(SEVERITIES),
            }
        )
    out.append({"logid": "malformed", "srcip": None})  # missing fields
    out.append({"logid": "empty-dst", "srcip": "10.0.0.1", "dstip": ""})
    return out


# --------------------------------------------------------------------- #
# Windows Event
# --------------------------------------------------------------------- #
def gen_windows(n: int = 55) -> list[dict]:
    eids = [4624, 4625, 4672, 4688, 4720, 4726, 1102, 4698]
    out = []
    for i in range(n):
        eid = random.choice(eids)
        out.append(
            {
                "EventID": eid,
                "Channel": random.choice(["Security", "System", "Application"]),
                "Level": random.choice([1, 2, 3, 4]),
                "TimeCreated": _ts(i),
                "Computer": random.choice(HOSTS) + ".corp.local",
                "Provider": "Microsoft-Windows-Security-Auditing",
                "EventData": {
                    "SubjectUserName": random.choice(USERS),
                    "TargetUserName": random.choice(USERS),
                    "LogonType": random.choice([2, 3, 10]),
                    "IpAddress": random.choice(INTERNAL_IPS + EXTERNAL_IPS),
                    "ProcessName": random.choice(FILES),
                    "WorkstationName": random.choice(HOSTS),
                },
            }
        )
    out.append({"EventID": None, "Channel": "Security"})  # missing
    return out


# --------------------------------------------------------------------- #
# Attack chains (5 patterns)
# --------------------------------------------------------------------- #
def gen_attack_chains() -> list[dict]:
    chains = []
    # Pattern 1: Phishing → Execution → C2
    chains.append(
        {
            "pattern_id": "phishing_to_c2",
            "name": "Phishing → 宏执行 → C2 回连",
            "expected_incident": True,
            "alerts": [
                {
                    "source": "mde",
                    "severity": "medium",
                    "category": "InitialAccess",
                    "timestamp": _ts(0),
                    "host": "win-001",
                    "user": "alice",
                    "indicator": "outlook.exe spawned powershell.exe",
                },
                {
                    "source": "mde",
                    "severity": "high",
                    "category": "Execution",
                    "timestamp": _ts(2),
                    "host": "win-001",
                    "user": "alice",
                    "indicator": "powershell.exe -enc ...",
                },
                {
                    "source": "fortigate",
                    "severity": "high",
                    "category": "CommandAndControl",
                    "timestamp": _ts(4),
                    "host": "win-001",
                    "src_ip": "10.0.1.1",
                    "dst_ip": "45.77.1.1",
                    "indicator": "beacon traffic to C2",
                },
            ],
        }
    )
    # Pattern 2: Brute force → successful login → privilege escalation
    chains.append(
        {
            "pattern_id": "bruteforce_to_privesc",
            "name": "SSH 暴破 → 登录成功 → 提权",
            "expected_incident": True,
            "alerts": [
                *[
                    {
                        "source": "fortigate",
                        "severity": "low",
                        "category": "CredentialAccess",
                        "timestamp": _ts(i),
                        "src_ip": "45.77.1.1",
                        "dst_ip": "10.0.2.5",
                        "indicator": "ssh brute force attempt",
                    }
                    for i in range(0, 10)
                ],
                {
                    "source": "windows",
                    "severity": "medium",
                    "category": "InitialAccess",
                    "timestamp": _ts(11),
                    "host": "srv-001",
                    "user": "bob",
                    "event_id": 4624,
                    "indicator": "successful logon",
                },
                {
                    "source": "windows",
                    "severity": "high",
                    "category": "PrivilegeEscalation",
                    "timestamp": _ts(13),
                    "host": "srv-001",
                    "user": "bob",
                    "event_id": 4672,
                    "indicator": "special privileges assigned",
                },
            ],
        }
    )
    # Pattern 3: Malware + lateral movement
    chains.append(
        {
            "pattern_id": "malware_lateral",
            "name": "恶意软件 → 横向移动 → 数据收集",
            "expected_incident": True,
            "alerts": [
                {
                    "source": "mde",
                    "severity": "critical",
                    "category": "Malware",
                    "timestamp": _ts(0),
                    "host": "win-002",
                    "user": "carol",
                    "indicator": "mimikatz.exe detected",
                },
                {
                    "source": "windows",
                    "severity": "high",
                    "category": "LateralMovement",
                    "timestamp": _ts(3),
                    "host": "win-003",
                    "user": "carol",
                    "event_id": 4624,
                    "indicator": "remote logon type 3",
                },
                {
                    "source": "mde",
                    "severity": "high",
                    "category": "Collection",
                    "timestamp": _ts(5),
                    "host": "win-003",
                    "user": "carol",
                    "indicator": "archive creation with sensitive files",
                },
            ],
        }
    )
    # Pattern 4: Persistence chain
    chains.append(
        {
            "pattern_id": "persistence_chain",
            "name": "初始访问 → 持久化 → 隐匿",
            "expected_incident": True,
            "alerts": [
                {
                    "source": "mde",
                    "severity": "medium",
                    "category": "InitialAccess",
                    "timestamp": _ts(0),
                    "host": "win-004",
                    "user": "dave",
                    "indicator": "suspicious email attachment",
                },
                {
                    "source": "windows",
                    "severity": "high",
                    "category": "Persistence",
                    "timestamp": _ts(2),
                    "host": "win-004",
                    "user": "dave",
                    "event_id": 4698,
                    "indicator": "scheduled task created",
                },
                {
                    "source": "mde",
                    "severity": "high",
                    "category": "DefenseEvasion",
                    "timestamp": _ts(4),
                    "host": "win-004",
                    "user": "dave",
                    "indicator": "event log cleared",
                },
            ],
        }
    )
    # Pattern 5: Exfiltration
    chains.append(
        {
            "pattern_id": "exfiltration",
            "name": "凭据访问 → 数据收集 → 外传",
            "expected_incident": True,
            "alerts": [
                {
                    "source": "mde",
                    "severity": "high",
                    "category": "CredentialAccess",
                    "timestamp": _ts(0),
                    "host": "srv-002",
                    "user": "svc_backup",
                    "indicator": "lsass memory access",
                },
                {
                    "source": "mde",
                    "severity": "medium",
                    "category": "Collection",
                    "timestamp": _ts(5),
                    "host": "srv-002",
                    "user": "svc_backup",
                    "indicator": "database dump",
                },
                {
                    "source": "fortigate",
                    "severity": "critical",
                    "category": "Exfiltration",
                    "timestamp": _ts(10),
                    "host": "srv-002",
                    "src_ip": "10.0.2.6",
                    "dst_ip": "185.199.3.3",
                    "indicator": "large upload 2GB to external",
                },
            ],
        }
    )
    # Non-chain: unrelated alerts should NOT become an incident
    chains.append(
        {
            "pattern_id": "unrelated_noise",
            "name": "不相关告警 (负样本, 不应形成事件)",
            "expected_incident": False,
            "alerts": [
                {
                    "source": "fortigate",
                    "severity": "low",
                    "category": "Discovery",
                    "timestamp": _ts(0),
                    "src_ip": "10.0.0.1",
                    "dst_ip": "10.0.0.2",
                    "indicator": "port scan noise",
                },
                {
                    "source": "windows",
                    "severity": "informational",
                    "category": "Discovery",
                    "timestamp": _ts(60),
                    "host": "win-010",
                    "user": "alice",
                    "event_id": 4624,
                    "indicator": "daily logon",
                },
            ],
        }
    )
    return chains


# --------------------------------------------------------------------- #
# Noise / duplicates / whitelisted
# --------------------------------------------------------------------- #
def gen_noise() -> list[dict]:
    """Noise samples: duplicates within 5-min window, whitelisted users, FPs."""
    out = []
    # 10 duplicates (same fingerprint) within 5 min
    base_fp = {
        "source": "mde",
        "category": "SuspiciousActivity",
        "host": "win-005",
        "user": "bob",
        "indicator": "svchost renamed",
    }
    for i in range(10):
        out.append(
            {
                **base_fp,
                "timestamp": _ts(i % 5),
                "expected_decision": "suppressed" if i > 0 else "queued",
                "reason": "dedup_5min_window",
            }
        )
    # Whitelisted scanning host
    for i in range(5):
        out.append(
            {
                "source": "fortigate",
                "severity": "medium",
                "category": "Discovery",
                "src_ip": "10.0.99.99",
                "dst_ip": "10.0.0.5",
                "timestamp": _ts(i),
                "expected_decision": "suppressed",
                "reason": "whitelist_scanner",
            }
        )
    # Known FP signature
    for i in range(5):
        out.append(
            {
                "source": "windows",
                "severity": "low",
                "event_id": 4625,
                "timestamp": _ts(i),
                "host": "win-006",
                "user": "administrator",
                "indicator": "known_false_positive_pattern",
                "expected_decision": "suppressed",
                "reason": "false_positive_signature",
            }
        )
    # Queued (single, no dedup hit)
    out.append(
        {
            "source": "mde",
            "severity": "high",
            "category": "Execution",
            "host": "win-007",
            "user": "eve",
            "timestamp": _ts(20),
            "indicator": "unique exec",
            "expected_decision": "queued",
            "reason": "no_dedup_match",
        }
    )
    # Escalated (critical)
    out.append(
        {
            "source": "mde",
            "severity": "critical",
            "category": "Malware",
            "host": "srv-003",
            "user": "administrator",
            "timestamp": _ts(25),
            "indicator": "ransomware detected",
            "expected_decision": "escalated",
            "reason": "critical_severity",
        }
    )
    # Auto-remediated (known benign response)
    out.append(
        {
            "source": "mde",
            "severity": "high",
            "category": "Execution",
            "host": "win-008",
            "user": "alice",
            "timestamp": _ts(30),
            "indicator": "auto_block_candidate",
            "expected_decision": "auto_remediated",
            "reason": "playbook_auto",
        }
    )
    return out


def main() -> None:
    random.seed(42)
    (OUT / "mde_samples.json").write_text(
        json.dumps(gen_mde(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "fortigate_samples.json").write_text(
        json.dumps(gen_fortigate(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "windows_event_samples.json").write_text(
        json.dumps(gen_windows(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "attack_chain_samples.json").write_text(
        json.dumps(gen_attack_chains(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "noise_samples.json").write_text(
        json.dumps(gen_noise(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Wrote test data to", OUT)


if __name__ == "__main__":
    main()

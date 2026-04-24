"""Locust 性能测试 - SRS 验收: 100 req/s × 10 min, P95 < 10 s.

运行方式:
    locust -f tests/performance/locustfile.py \\
           --headless -u 200 -r 20 -t 10m \\
           --host http://localhost:8000

测试场景:
- AlertIngestionUser: Webhook 接收 (主压测目标)
- DashboardUser: 看板刷新
- QueryUser: 告警/事件分页查询

每条 Webhook 负载 ~2KB, 模拟真实告警大小.

【测试Agent·测试与质量】
"""
from __future__ import annotations

import json
import random
import string
from datetime import datetime, timezone
from pathlib import Path

from locust import HttpUser, between, events, task


# --------------------------------------------------------------------- #
# 测试数据
# --------------------------------------------------------------------- #
TEST_DATA = Path(__file__).resolve().parents[1] / "test_data"


def _load_samples(name: str) -> list:
    p = TEST_DATA / name
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


MDE_SAMPLES = _load_samples("mde_samples.json") or [{"alertId": "x", "severity": "high"}]
FORTI_SAMPLES = _load_samples("fortigate_samples.json") or [{"logid": "x"}]


def _pad_to_2kb(payload: dict) -> dict:
    """将负载填充到约 2KB 以贴近真实告警尺寸."""
    raw = json.dumps(payload, ensure_ascii=False)
    deficit = max(0, 2048 - len(raw))
    if deficit:
        payload = {
            **payload,
            "_padding": "".join(random.choices(string.ascii_letters, k=deficit)),
        }
    return payload


# --------------------------------------------------------------------- #
# SLA 校验 hook
# --------------------------------------------------------------------- #
@events.quitting.add_listener
def _assert_p95_under_10s(environment, **kw):
    """SRS: 告警接收 P95 < 10s"""
    stats = environment.stats
    total = stats.total
    p95_ms = total.get_response_time_percentile(0.95) if total.num_requests else 0
    if total.num_requests and p95_ms >= 10_000:
        print(f"[FAIL] P95={p95_ms:.0f}ms exceeds 10000ms SLA")
        environment.process_exit_code = 1
    else:
        print(f"[PASS] P95={p95_ms:.0f}ms < 10000ms")


# --------------------------------------------------------------------- #
# Users
# --------------------------------------------------------------------- #
class AlertIngestionUser(HttpUser):
    """主压测: Webhook 接收. SRS 目标 100 req/s, P95 < 10s."""

    weight = 10
    wait_time = between(0.01, 0.1)  # ~10-100 rps per user, tune with -u

    @task(7)
    def post_mde_webhook(self):
        payload = _pad_to_2kb(dict(random.choice(MDE_SAMPLES)))
        payload["alertCreationTime"] = datetime.now(timezone.utc).isoformat()
        with self.client.post(
            "/api/v1/ingest/webhook/mde",
            json=payload,
            name="POST /ingest/webhook/mde",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 202):
                r.failure(f"unexpected status {r.status_code}")

    @task(3)
    def post_fortigate_webhook(self):
        payload = _pad_to_2kb(dict(random.choice(FORTI_SAMPLES)))
        payload["time"] = datetime.now(timezone.utc).isoformat()
        with self.client.post(
            "/api/v1/ingest/webhook/fortigate",
            json=payload,
            name="POST /ingest/webhook/fortigate",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 202):
                r.failure(f"unexpected status {r.status_code}")


class DashboardUser(HttpUser):
    """看板刷新用户."""

    weight = 1
    wait_time = between(1.0, 3.0)

    @task
    def get_dashboard(self):
        with self.client.get(
            "/api/v1/dashboard",
            name="GET /dashboard",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 401):  # 401 if auth not disabled in load env
                r.failure(f"unexpected status {r.status_code}")


class QueryUser(HttpUser):
    """告警/事件分页查询用户."""

    weight = 2
    wait_time = between(0.5, 2.0)

    @task(2)
    def list_alerts(self):
        page = random.randint(1, 10)
        with self.client.get(
            f"/api/v1/alerts?page={page}&page_size=50",
            name="GET /alerts",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 401):
                r.failure(f"unexpected status {r.status_code}")

    @task(1)
    def list_incidents(self):
        with self.client.get(
            "/api/v1/incidents?page=1&page_size=50",
            name="GET /incidents",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 401):
                r.failure(f"unexpected status {r.status_code}")

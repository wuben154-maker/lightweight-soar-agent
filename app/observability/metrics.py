"""Prometheus 指标注册与 ASGI 中间件。

【部署Agent·部署与运维】
暴露 SRS 中要求的指标：
- alert_ingestion_latency_seconds  {source, device_type}
- noise_reduction_duration_seconds {rule_type}
- remediation_success_rate         {action_type, executor, result}
- db_pool_active_connections
- db_pool_waiting_queue
- alerts_processed_total           {status}
- http_request_duration_seconds    {method, endpoint, status_code}
"""

from __future__ import annotations

import time
from typing import Any

from prometheus_client import (  # type: ignore
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

REGISTRY = CollectorRegistry(auto_describe=True)

# --- 业务指标 ---
alert_ingestion_latency_seconds = Histogram(
    "alert_ingestion_latency_seconds",
    "告警从采集到落库的端到端延迟",
    labelnames=("source", "device_type"),
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
    registry=REGISTRY,
)

noise_reduction_duration_seconds = Histogram(
    "noise_reduction_duration_seconds",
    "单条告警在降噪引擎的处理耗时",
    labelnames=("rule_type",),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2),
    registry=REGISTRY,
)

remediation_success_rate = Counter(
    "remediation_success_rate",
    "处置动作结果计数（用于计算成功率）",
    labelnames=("action_type", "executor", "result"),
    registry=REGISTRY,
)

alerts_processed_total = Counter(
    "alerts_processed_total",
    "已处理告警计数",
    labelnames=("status",),
    registry=REGISTRY,
)

db_pool_active_connections = Gauge(
    "db_pool_active_connections",
    "数据库连接池活跃连接数",
    registry=REGISTRY,
    multiprocess_mode="livesum",
)

db_pool_waiting_queue = Gauge(
    "db_pool_waiting_queue",
    "等待获取数据库连接的任务数",
    registry=REGISTRY,
    multiprocess_mode="livesum",
)

# --- HTTP 指标 ---
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP 请求端到端耗时",
    labelnames=("method", "endpoint", "status_code"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
    registry=REGISTRY,
)


class PrometheusMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Any):
        start = time.perf_counter()
        response: Response | None = None
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            route = request.scope.get("route")
            endpoint = getattr(route, "path", request.url.path) if route else request.url.path
            # 避免 /metrics 自采样污染
            if endpoint != "/metrics":
                http_request_duration_seconds.labels(
                    method=request.method,
                    endpoint=endpoint,
                    status_code=str(status),
                ).observe(elapsed)


def render_metrics() -> tuple[bytes, str]:
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST

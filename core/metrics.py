"""Prometheus 指标定义。

集中注册所有核心指标，业务模块只能通过该模块暴露的对象打点。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

# 独立 registry，避免与 prometheus_client 默认 registry 冲突
REGISTRY: CollectorRegistry = CollectorRegistry(auto_describe=True)

# --------------------------------------------------------------------- #
# API 层
# --------------------------------------------------------------------- #
http_requests_total = Counter(
    "soar_http_requests_total",
    "HTTP 请求总数",
    labelnames=("method", "path", "status"),
    registry=REGISTRY,
)

http_request_duration_seconds = Histogram(
    "soar_http_request_duration_seconds",
    "HTTP 响应时间（秒）",
    labelnames=("method", "path"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 采集层
# --------------------------------------------------------------------- #
alerts_ingested_total = Counter(
    "soar_alerts_ingested_total",
    "原始告警采集总数",
    labelnames=("source", "device_type"),
    registry=REGISTRY,
)

alert_ingest_latency_seconds = Histogram(
    "soar_alert_ingest_latency_seconds",
    "告警采集端到端延迟（接收→落库）",
    labelnames=("source", "device_type"),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0),
    registry=REGISTRY,
)


def observe_ingest_latency(source: str, device_type: str, seconds: float) -> None:
    """观察采集延迟（从 core.metrics 调用）。"""
    alert_ingest_latency_seconds.labels(source=source, device_type=device_type).observe(seconds)


# --------------------------------------------------------------------- #
# 归一化层
# --------------------------------------------------------------------- #
alerts_normalized_total = Counter(
    "soar_alerts_normalized_total",
    "归一化告警数",
    labelnames=("device_type", "result"),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 降噪层
# --------------------------------------------------------------------- #
denoise_processed_total = Counter(
    "soar_denoise_processed_total",
    "降噪处理告警数",
    labelnames=("decision",),
    registry=REGISTRY,
)

denoise_duration_seconds = Histogram(
    "soar_denoise_duration_seconds",
    "降噪处理时长（秒）",
    labelnames=("rule_type",),
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1.0),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 事件关联层
# --------------------------------------------------------------------- #
incidents_created_total = Counter(
    "soar_incidents_created_total",
    "安全事件创建数",
    labelnames=("severity",),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 处置层
# --------------------------------------------------------------------- #
response_executions_total = Counter(
    "soar_response_executions_total",
    "处置执行总数",
    labelnames=("action_type", "status"),
    registry=REGISTRY,
)

response_execution_duration_seconds = Histogram(
    "soar_response_execution_duration_seconds",
    "处置执行耗时（秒）",
    labelnames=("action_type",),
    buckets=(0.05, 0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
    registry=REGISTRY,
)

response_rollbacks_total = Counter(
    "soar_response_rollbacks_total",
    "处置回滚次数",
    labelnames=("action_type", "status"),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 连接器 / 执行器
# --------------------------------------------------------------------- #
connector_status_gauge = Gauge(
    "soar_connector_status",
    "连接器状态（1=online, 0=offline）",
    labelnames=("source_name", "source_type"),
    registry=REGISTRY,
)

executor_errors_total = Counter(
    "soar_executor_errors_total",
    "执行器异常次数",
    labelnames=("executor", "error_type"),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 限流 / 安全（供 middleware.RateLimitMiddleware 使用）
# --------------------------------------------------------------------- #
rate_limit_hits_total = Counter(
    "soar_rate_limit_hits_total",
    "限流命中次数",
    labelnames=("scope",),
    registry=REGISTRY,
)

# --------------------------------------------------------------------- #
# 数据库连接池
# --------------------------------------------------------------------- #
db_pool_size_gauge = Gauge(
    "soar_db_pool_size",
    "数据库连接池当前大小",
    registry=REGISTRY,
)

db_pool_checked_out_gauge = Gauge(
    "soar_db_pool_checked_out",
    "已检出连接数",
    registry=REGISTRY,
)

db_pool_overflow_gauge = Gauge(
    "soar_db_pool_overflow",
    "连接池溢出数",
    registry=REGISTRY,
)


def render_metrics() -> bytes:
    """渲染 Prometheus 指标文本（供 /metrics 端点返回）。"""
    return generate_latest(REGISTRY)


__all__ = [
    "REGISTRY",
    "http_requests_total",
    "http_request_duration_seconds",
    "alerts_ingested_total",
    "alert_ingest_latency_seconds",
    "alerts_normalized_total",
    "denoise_processed_total",
    "denoise_duration_seconds",
    "incidents_created_total",
    "response_executions_total",
    "response_execution_duration_seconds",
    "response_rollbacks_total",
    "connector_status_gauge",
    "executor_errors_total",
    "rate_limit_hits_total",
    "db_pool_size_gauge",
    "db_pool_checked_out_gauge",
    "db_pool_overflow_gauge",
    "render_metrics",
    "observe_ingest_latency",
]

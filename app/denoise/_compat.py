"""与 core 模块解耦的兼容层。

【降噪Agent·降噪与事件关联】

core.log / core.metrics 由架构Agent 实现。为避免阻塞本模块开发，此处提供
最小可用的回退实现；当 core 模块就绪时，本文件自动转发到 core 实现。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

try:  # pragma: no cover - 由架构Agent 提供时走此路径
    from core.log import get_logger as _core_get_logger  # type: ignore
except Exception:  # noqa: BLE001
    _core_get_logger = None


try:  # pragma: no cover
    from core.metrics import (
        observe_histogram as _core_observe,
        noise_reduction_duration_seconds,
    )  # type: ignore
except Exception:  # noqa: BLE001
    _core_observe = None
    noise_reduction_duration_seconds = None


def get_logger(name: str) -> logging.Logger:
    """获取结构化日志器。若 core.log 可用则复用。"""
    if _core_get_logger is not None:
        return _core_get_logger(name)
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


@contextmanager
def observe_duration(metric_name: str, labels: dict[str, Any] | None = None) -> Iterator[None]:
    """上下文管理器：观测代码块耗时并写入指标。"""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        elapsed_s = elapsed_ms / 1000.0
        if (
            metric_name == "denoise.pipeline.duration_ms"
            and noise_reduction_duration_seconds is not None
        ):
            rule_type = (labels or {}).get("rule_type", (labels or {}).get("source", "unknown"))
            try:
                noise_reduction_duration_seconds.labels(rule_type=rule_type).observe(elapsed_s)
            except (ImportError, AttributeError, TypeError):
                pass
        elif _core_observe is not None:
            try:
                _core_observe(metric_name, elapsed_ms, labels or {})
            except (ImportError, AttributeError, TypeError):
                pass
        else:
            get_logger("metrics").debug(
                "metric %s=%.3fms labels=%s", metric_name, elapsed_ms, labels or {}
            )

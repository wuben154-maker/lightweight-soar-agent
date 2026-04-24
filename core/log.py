"""结构化 JSON 日志模块。

能力：
- 输出 JSON 行日志，含 trace_id、level、logger、timestamp、message。
- 敏感信息脱敏：IP 末段、用户名中段、密码/令牌整段。
- 通过 ContextVar 在协程中传递 trace_id。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from core.config import get_settings

_trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")


def set_trace_id(trace_id: str) -> None:
    """在当前上下文写入 trace_id（由中间件调用）。"""
    _trace_id_var.set(trace_id)


def get_trace_id() -> str:
    """读取当前上下文 trace_id，缺省返回 '-'。"""
    return _trace_id_var.get()


# --------------------------------------------------------------------- #
# 敏感信息脱敏
# --------------------------------------------------------------------- #
_IPV4_RE = re.compile(r"\b(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}\b")
_SENSITIVE_KEYS = {
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "api_key",
    "apikey",
    "private_key",
}


def mask_ip(ip: str) -> str:
    """将 IPv4 末段脱敏为 `***`。非 IPv4 原样返回。"""
    return _IPV4_RE.sub(r"\1.***", ip)


def mask_username(username: str) -> str:
    """用户名：保留前 2 位，其余以 `***` 代替。长度 < 2 时整体 `***`。"""
    if not username:
        return username
    if len(username) <= 2:
        return "***"
    return username[:2] + "***"


def mask_value(key: str, value: Any) -> Any:
    """按字段名规则脱敏。"""
    lowered = key.lower()
    if lowered in _SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        if lowered in {"ip", "src_ip", "dst_ip", "client_ip"}:
            return mask_ip(value)
        if lowered in {"username", "user", "account"}:
            return mask_username(value)
    return value


def mask_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """递归脱敏字典。"""
    result: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, dict):
            result[k] = mask_mapping(v)
        elif isinstance(v, list):
            result[k] = [
                mask_mapping(item) if isinstance(item, dict) else item for item in v
            ]
        else:
            result[k] = mask_value(k, v)
    return result


# --------------------------------------------------------------------- #
# JSON Formatter
# --------------------------------------------------------------------- #
class JSONFormatter(logging.Formatter):
    """将 LogRecord 渲染为单行 JSON。"""

    _RESERVED = {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "asctime",
        "taskName",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": get_trace_id(),
            "module": record.module,
            "line": record.lineno,
        }

        for key, value in record.__dict__.items():
            if key in self._RESERVED or key.startswith("_"):
                continue
            payload[key] = value

        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)

        payload = mask_mapping(payload)
        return json.dumps(payload, ensure_ascii=False, default=str)


class PlainFormatter(logging.Formatter):
    """非 JSON 场景下的文本格式化器。"""

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        return f"[{get_trace_id()}] {base}"


# --------------------------------------------------------------------- #
# 初始化
# --------------------------------------------------------------------- #
_INITIALIZED = False


def setup_logging() -> None:
    """根据 Settings 配置根 logger。多次调用幂等。"""
    global _INITIALIZED
    if _INITIALIZED:
        return

    settings = get_settings()
    level_name = settings.log_level.upper()
    level_name = "WARNING" if level_name == "WARN" else level_name
    level = getattr(logging, level_name, logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    if settings.log_json:
        handler.setFormatter(JSONFormatter())
    else:
        handler.setFormatter(
            PlainFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    for noisy in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _INITIALIZED = True


def get_logger(name: str) -> logging.Logger:
    """获取命名 logger。建议使用 `get_logger(__name__)`。"""
    if not _INITIALIZED:
        setup_logging()
    return logging.getLogger(name)


__all__ = [
    "set_trace_id",
    "get_trace_id",
    "mask_ip",
    "mask_username",
    "mask_value",
    "mask_mapping",
    "setup_logging",
    "get_logger",
    "JSONFormatter",
]

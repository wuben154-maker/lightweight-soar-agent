"""结构化 JSON 日志。

【部署Agent·部署与运维】
字段：timestamp / level / logger / message / trace_id / span_id /
      user_id / alert_id / duration_ms / error / extra

- 生产环境（APP_ENV=production）仅输出到 stdout
- 开发环境同时输出到 /var/log/soar-agent/app.log（每日轮转，保留7天）
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
from datetime import datetime, timezone
from typing import Any

_RESERVED = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "message",
    "module",
    "msecs",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
    "taskName",
}

_EXPLICIT_FIELDS = ("trace_id", "span_id", "user_id", "alert_id", "duration_ms")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "timestamp": ts,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for f in _EXPLICIT_FIELDS:
            val = getattr(record, f, None)
            if val is not None:
                payload[f] = val

        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        elif record.levelno >= logging.ERROR:
            payload.setdefault("error", record.getMessage())

        extra = {
            k: v
            for k, v in record.__dict__.items()
            if k not in _RESERVED and k not in _EXPLICIT_FIELDS and not k.startswith("_")
        }
        if extra:
            payload["extra"] = extra

        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s [%(levelname)s] %(name)s trace=%(trace_id)s: %(message)s",
        )

    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "trace_id"):
            record.trace_id = "-"
        return super().format(record)


def configure_logging(
    level: str | None = None,
    fmt: str | None = None,
    log_file: str | None = None,
) -> None:
    """根日志配置。可多次调用，首次生效。"""
    root = logging.getLogger()
    if getattr(root, "_soar_configured", False):
        return

    level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    fmt = (fmt or os.getenv("LOG_FORMAT", "json")).lower()
    app_env = os.getenv("APP_ENV", "production").lower()

    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    formatter: logging.Formatter = JsonFormatter() if fmt == "json" else TextFormatter()

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    root.addHandler(stdout_handler)

    if app_env != "production":
        file_path = log_file or os.getenv("LOG_FILE", "/var/log/soar-agent/app.log")
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            fh = logging.handlers.TimedRotatingFileHandler(
                file_path,
                when="midnight",
                backupCount=7,
                encoding="utf-8",
                utc=True,
            )
            fh.setFormatter(formatter)
            root.addHandler(fh)
        except OSError:
            # 无权限时仅保留 stdout
            pass

    # 降噪第三方日志
    for noisy in ("uvicorn.access", "urllib3", "botocore", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    root._soar_configured = True  # type: ignore[attr-defined]

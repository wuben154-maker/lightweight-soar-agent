"""健康检查与就绪探针。

【部署Agent·部署与运维】
- GET /health：存活检查（响应 <100ms，不依赖外部资源）
- GET /ready：就绪检查（校验数据库连接、规则引擎、磁盘空间）
任一子检查失败返回 503。
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])

_STARTED_AT = time.time()
_APP_VERSION = os.getenv("APP_VERSION", "v1")

# 磁盘阈值（可用空间占比下限）
_DISK_FREE_RATIO_MIN = float(os.getenv("READY_DISK_FREE_RATIO_MIN", "0.10"))
_DISK_CHECK_PATH = os.getenv("READY_DISK_CHECK_PATH", "/data")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/health", include_in_schema=True, summary="Liveness")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "timestamp": _now_iso(),
        "version": _APP_VERSION,
        "uptime_seconds": round(time.time() - _STARTED_AT, 3),
    }


def _check_database() -> tuple[bool, str]:
    try:
        from sqlalchemy import text  # type: ignore

        from core.db import get_engine  # type: ignore
    except Exception as exc:
        return True, f"skipped: {exc.__class__.__name__}"
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        return False, f"{exc.__class__.__name__}: {exc}"


def _check_rule_engine() -> tuple[bool, str]:
    try:
        from app.denoise.engine import get_engine_status  # type: ignore
    except Exception as exc:
        return True, f"skipped: {exc.__class__.__name__}"
    try:
        status = get_engine_status()
        ok = bool(status.get("loaded", False)) and not status.get("error")
        return ok, str(status.get("message", "ok" if ok else "not ready"))
    except Exception as exc:
        return False, f"{exc.__class__.__name__}: {exc}"


def _check_disk() -> tuple[bool, str]:
    path = _DISK_CHECK_PATH if os.path.isdir(_DISK_CHECK_PATH) else "/"
    try:
        usage = shutil.disk_usage(path)
        free_ratio = usage.free / usage.total if usage.total else 0.0
        ok = free_ratio >= _DISK_FREE_RATIO_MIN
        msg = f"free={usage.free}B ratio={free_ratio:.2%} path={path}"
        return ok, msg
    except Exception as exc:
        return False, f"{exc.__class__.__name__}: {exc}"


_CHECKS: dict[str, Callable[[], tuple[bool, str]]] = {
    "database": _check_database,
    "rule_engine": _check_rule_engine,
    "disk": _check_disk,
}


@router.get("/ready", summary="Readiness")
async def ready() -> JSONResponse:
    results: dict[str, dict[str, Any]] = {}
    all_ok = True
    for name, fn in _CHECKS.items():
        started = time.perf_counter()
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, f"{exc.__class__.__name__}: {exc}"
        results[name] = {
            "ok": ok,
            "message": msg,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        if not ok:
            all_ok = False

    payload = {
        "status": "ready" if all_ok else "not_ready",
        "timestamp": _now_iso(),
        "checks": results,
    }
    return JSONResponse(payload, status_code=200 if all_ok else 503)

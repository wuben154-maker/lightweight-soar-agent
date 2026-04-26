"""轻量化 SOAR 应用入口。

职责：
- 注册 /api/v1/* 路由（由 app.api.router 汇总）
- 挂载 /metrics 端点（Prometheus）
- 挂载 /health、/ready 健康检查
- 启动时执行 Alembic 迁移 + 初始化数据字典 + 启动 APScheduler
- 挂载 web/ 目录为静态站点（根路径）
- 中间件：限流 / 安全响应头 / Prometheus / CORS / Trace
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.api._common import new_trace_id
from app.api.router import api_router

try:
    from core.middleware import install_middleware
except Exception:
    install_middleware = None

try:
    from app.api.health import router as health_router
except Exception:
    health_router = None

try:
    from app.observability.logging import configure_logging
    from app.observability.metrics import PrometheusMiddleware, render_metrics
except Exception:
    configure_logging = None
    PrometheusMiddleware = None
    render_metrics = None

try:
    from app.observability.ratelimit import RateLimitMiddleware, SecurityHeadersMiddleware
except Exception:
    RateLimitMiddleware = None
    SecurityHeadersMiddleware = None

try:
    from scripts.archive_tasks import (
        shutdown_background_scheduler,
        start_background_scheduler,
    )
except Exception:
    start_background_scheduler = None
    shutdown_background_scheduler = None

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"

if configure_logging is not None:
    configure_logging()

_log = logging.getLogger("soar.bootstrap")


def _run_alembic_upgrade() -> None:
    try:
        from alembic import command  # type: ignore
        from alembic.config import Config  # type: ignore
    except Exception as exc:
        _log.info("alembic not installed, skip migrations: %s", exc)
        return
    ini = ROOT / "alembic.ini"
    if not ini.exists():
        _log.info("alembic.ini not found, skip migrations")
        return
    try:
        cfg = Config(str(ini))
        command.upgrade(cfg, "head")
        _log.info("alembic upgrade head: ok")
    except Exception as exc:
        _log.warning("alembic upgrade failed: %s", exc)


def _init_data_dictionary() -> None:
    try:
        from core.bootstrap import init_data_dictionary  # type: ignore
    except Exception as exc:
        _log.info("data dictionary bootstrap skipped: %s", exc)
        return
    try:
        report = init_data_dictionary()
        _log.info("data dictionary initialized: %s", report)
    except Exception as exc:
        _log.warning("data dictionary init failed: %s", exc)


def _init_ingest_service() -> None:
    """Initialize IngestService with database store callback."""
    try:
        from app.ingest.service import IngestService, set_ingest_service, store_to_db
    except Exception as exc:
        _log.info("ingest service bootstrap skipped: %s", exc)
        return
    try:
        service = IngestService(store=store_to_db)
        set_ingest_service(service)
        _log.info("ingest service initialized with database store")
    except Exception as exc:
        _log.warning("ingest service init failed: %s", exc)


async def _init_response_service() -> None:
    """Initialize ResponseService with singleton injection and DB session factory.

    P0-4: ApprovalService and RollbackManager receive the DB session factory
    so their state survives service restarts.
    """
    try:
        from app.response.service import ResponseService
        from app.response.approval_service import ApprovalService
        from app.response.dry_run import DryRunManager
        from app.response.rollback_manager import RollbackManager
        from app.response.router import set_singletons
    except Exception as exc:
        _log.info("response service bootstrap skipped: %s", exc)
        return
    try:
        from core.db import get_sessionmaker

        session_factory = get_sessionmaker
    except Exception as exc:
        _log.warning("database session factory unavailable: %s", exc)
        session_factory = None

    try:
        from executors import build_default_registry

        registry = build_default_registry()
        approval = ApprovalService(audit=get_audit_service(), session_factory=session_factory)
        dry_run = DryRunManager()
        rollback = RollbackManager(
            registry=registry,
            audit=get_audit_service(),
            session_factory=session_factory,
        )
        response = ResponseService(
            registry=registry,
            audit=get_audit_service(),
            approval=approval,
            rollback=rollback,
            dry_run=dry_run,
        )
        set_singletons(approval, dry_run, rollback, response)

        # P0-4: 启动时从 DB 恢复审批任务与回滚候选项的内存缓存
        if session_factory is not None:
            try:
                await approval.reload_from_db()
                await rollback.reload_from_db()
                _log.info(
                    "response service reloaded %d approval tasks from DB",
                    len(approval.list()),
                )
            except Exception as exc_reload:
                _log.warning("response service DB reload failed: %s", exc_reload)

        _log.info("response service initialized")
    except Exception as exc:
        _log.warning("response service init failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("APP_ENV", "production").lower() == "production":
        _run_alembic_upgrade()
    _init_data_dictionary()
    _init_ingest_service()
    await _init_response_service()
    if start_background_scheduler is not None:
        start_background_scheduler()
    try:
        yield
    finally:
        if shutdown_background_scheduler is not None:
            shutdown_background_scheduler()


app = FastAPI(title="Lightweight SOAR Agent", version="0.1.0", lifespan=lifespan)

if install_middleware is not None:
    # core.middleware provides TraceId/SecurityHeaders/RateLimit/HTTPSRedirect/Exception middleware
    install_middleware(app)
else:
    if RateLimitMiddleware is not None:
        app.add_middleware(RateLimitMiddleware)
    if SecurityHeadersMiddleware is not None:
        app.add_middleware(SecurityHeadersMiddleware)

if PrometheusMiddleware is not None:
    app.add_middleware(PrometheusMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id"],
)


@app.middleware("http")
async def trace_id_middleware(request: Request, call_next):
    # core.middleware.TraceIdMiddleware 已注入 trace_id；此处兜底保证未启用时仍可用
    if not getattr(request.state, "trace_id", None):
        request.state.trace_id = request.headers.get("X-Trace-Id") or new_trace_id()
    response = await call_next(request)
    response.headers.setdefault("X-Trace-Id", request.state.trace_id)
    return response


app.include_router(api_router)

if health_router is not None:
    app.include_router(health_router)


@app.get("/metrics")
async def metrics() -> PlainTextResponse:
    if render_metrics is not None:
        body, content_type = render_metrics()
        return PlainTextResponse(body, media_type=content_type)
    fallback = "# HELP soar_up 1 if the service is up\n" "# TYPE soar_up gauge\n" "soar_up 1\n"
    return PlainTextResponse(fallback, media_type="text/plain; version=0.0.4")


@app.get("/healthz", include_in_schema=False)
async def healthz():
    return {"code": 0, "msg": "ok", "data": {"status": "healthy"}}


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(str(WEB_DIR / "index.html"))

    @app.get("/{page_name}.html", include_in_schema=False)
    async def page(page_name: str):
        target = WEB_DIR / f"{page_name}.html"
        if target.exists():
            return FileResponse(str(target))
        return FileResponse(str(WEB_DIR / "index.html"))

"""汇总所有 v1 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter

from app.ingest.router import router as ingest_router

from . import (
    alerts,
    approvals,
    audit,
    auth,
    config_wizard,
    connectors,
    dashboard,
    debug_tools,
    incidents,
    system_config,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(auth.users_router)
api_router.include_router(dashboard.router)
api_router.include_router(alerts.router)
api_router.include_router(incidents.router)
api_router.include_router(approvals.router)
api_router.include_router(audit.router)
api_router.include_router(connectors.router)
api_router.include_router(ingest_router)
api_router.include_router(config_wizard.router)
api_router.include_router(debug_tools.router)
api_router.include_router(system_config.router)

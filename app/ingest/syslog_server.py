"""Syslog server lifecycle helpers used by the FastAPI startup hook."""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.ingest.service import IngestService, get_ingest_service
from connectors.syslog import SyslogConnector

try:
    from core.log import get_logger  # type: ignore
except Exception:  # noqa: BLE001
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)

logger = get_logger("ingest.syslog")

_connector: Optional[SyslogConnector] = None


async def start_syslog_server(
    *,
    host: str = "0.0.0.0",
    udp_port: int = 514,
    tcp_port: int = 514,
    enable_udp: bool = True,
    enable_tcp: bool = True,
    service: Optional[IngestService] = None,
) -> SyslogConnector:
    """Start the Syslog connector and wire it to the ingest service."""
    global _connector
    if _connector is not None:
        return _connector

    svc = service or get_ingest_service()

    async def _handler(env: dict[str, Any]) -> None:
        await svc.accept(
            source="syslog",
            raw=env["raw"],
            meta=env["meta"],
            trace_id=env["meta"].get("trace_id"),
        )

    _connector = SyslogConnector(
        _handler,
        host=host,
        udp_port=udp_port,
        tcp_port=tcp_port,
        enable_udp=enable_udp,
        enable_tcp=enable_tcp,
    )
    try:
        await _connector.start()
        logger.info(
            "syslog.started host=%s udp=%s tcp=%s",
            host, udp_port if enable_udp else None, tcp_port if enable_tcp else None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("syslog.start_failed err=%r", exc)
    return _connector


async def stop_syslog_server() -> None:
    global _connector
    if _connector is None:
        return
    try:
        await _connector.stop()
    finally:
        _connector = None


def get_syslog_connector() -> Optional[SyslogConnector]:
    return _connector

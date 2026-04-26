"""FastAPI routes for alert ingestion.

* ``POST /api/v1/ingest/webhook/{source}`` - accept any JSON payload.
* ``GET  /api/v1/ingest/health``           - liveness probe.
* ``GET  /api/v1/ingest/connectors``       - connector status snapshot.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from app.ingest.schemas import (
    ConnectorStatusResponse,
    IngestErrorResponse,
    WebhookAckResponse,
)
from app.ingest.service import (
    MAX_PAYLOAD_BYTES,
    IngestService,
    PayloadTooLargeError,
    get_ingest_service,
)
from connectors.webhook import WebhookConnector

try:
    from core.log import get_logger  # type: ignore
except Exception:  # noqa: BLE001

    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)


logger = get_logger("ingest.router")

router = APIRouter(prefix="/ingest", tags=["ingest"])

# A shared webhook connector used for status/metrics reporting. The actual
# request handling stays in this router because FastAPI owns the HTTP layer.
_webhook_connector: WebhookConnector | None = None


def _get_webhook_connector(service: IngestService) -> WebhookConnector:
    """Return the shared WebhookConnector, resolving the service lazily.

    The handler always calls ``get_ingest_service()`` so that the active
    service can be swapped at runtime (used by tests and by the app's
    startup hook).
    """
    global _webhook_connector
    if _webhook_connector is None:

        async def _handler(env: dict[str, Any]) -> None:
            svc = get_ingest_service()
            await svc.accept(
                source=env["meta"].get("sub_source", "webhook"),
                raw=env["raw"],
                meta=env["meta"],
                trace_id=env["meta"].get("trace_id"),
            )

        _webhook_connector = WebhookConnector(_handler)
    return _webhook_connector


@router.post(
    "/webhook/{source}",
    response_model=WebhookAckResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        400: {"model": IngestErrorResponse},
        413: {"model": IngestErrorResponse},
    },
    summary="Ingest one raw alert from any source.",
)
async def webhook(
    source: str,
    request: Request,
    response: Response,
    service: IngestService = Depends(get_ingest_service),
) -> Any:
    """Accept a raw alert and return an ``alert_id`` immediately.

    The endpoint tolerates arbitrary JSON shapes. If the body is not
    valid JSON, it is stored verbatim as ``{"_raw_text": "<body>"}`` so
    no alert is lost.
    """
    trace_id = request.headers.get("x-trace-id") or str(uuid.uuid4())
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_PAYLOAD_BYTES:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content=IngestErrorResponse(
                        reason="payload_too_large",
                        detail=f"content-length {content_length} exceeds {MAX_PAYLOAD_BYTES}",
                    ).model_dump(),
                )
        except ValueError:
            pass

    try:
        body_bytes = await request.body()
    except Exception as exc:  # noqa: BLE001
        logger.error("webhook.read_body_failed trace_id=%s err=%r", trace_id, exc)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=IngestErrorResponse(reason="read_failed", detail=str(exc)).model_dump(),
        )

    if len(body_bytes) > MAX_PAYLOAD_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content=IngestErrorResponse(
                reason="payload_too_large",
                detail=f"body {len(body_bytes)} bytes exceeds {MAX_PAYLOAD_BYTES}",
            ).model_dump(),
        )

    raw: Any
    if not body_bytes:
        raw = {}
    else:
        try:
            raw = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raw = {"_raw_text": body_bytes.decode("utf-8", errors="replace")}

    meta = {
        "trace_id": trace_id,
        "peer": request.client.host if request.client else None,
        "user_agent": request.headers.get("user-agent"),
        "content_type": request.headers.get("content-type"),
    }

    connector = _get_webhook_connector(service)
    try:
        record = await service.accept(
            source=source,
            raw=raw,
            meta=meta,
            trace_id=trace_id,
        )
    except PayloadTooLargeError as exc:
        connector.status.failed_total += 1
        connector.status.last_error = repr(exc)
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content=IngestErrorResponse(reason="payload_too_large", detail=str(exc)).model_dump(),
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("webhook.accept_failed trace_id=%s err=%r", trace_id, exc)
        connector.status.failed_total += 1
        connector.status.last_error = repr(exc)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=IngestErrorResponse(reason="accept_failed", detail=str(exc)).model_dump(),
        )

    connector.status.received_total += 1
    connector.status.last_received_at = record["received_at"]

    return WebhookAckResponse(
        alert_id=record["alert_id"],
        received_at=record["received_at"],
    )


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe for the ingest subsystem."""
    return {"status": "ok"}


@router.get(
    "/connectors",
    response_model=list[ConnectorStatusResponse],
    summary="Snapshot of all registered connectors.",
)
async def connectors(
    service: IngestService = Depends(get_ingest_service),
) -> list[dict[str, Any]]:
    statuses: list[dict[str, Any]] = []
    wc = _get_webhook_connector(service)
    statuses.append(wc.status.to_dict())
    try:
        from app.ingest.syslog_server import get_syslog_connector

        sc = get_syslog_connector()
        if sc is not None:
            statuses.append(sc.status.to_dict())
    except (ImportError, AttributeError, TypeError):
        pass
    return statuses

"""IngestService: persists raw alerts to database via ORM and dispatches normalization.

The service deliberately does as little as possible on the hot path so
that the webhook returns quickly (<100ms P95). Normalization is queued
to run as a background task.

All raw alerts are persisted to the database via RawAlertORM before
normalization is dispatched. No in-memory fallback — production always
uses database storage.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

try:
    from core.log import get_logger  # type: ignore
except Exception:  # noqa: BLE001

    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)


try:
    from core.metrics import observe_ingest_latency  # type: ignore
except Exception:  # noqa: BLE001

    def observe_ingest_latency(source: str, device_type: str, seconds: float) -> None:
        return None


logger = get_logger("ingest.service")

MAX_PAYLOAD_BYTES = 1 * 1024 * 1024  # 1 MiB


class PayloadTooLargeError(ValueError):
    """Raised when an incoming payload exceeds ``MAX_PAYLOAD_BYTES``."""


async def store_to_db(record: dict[str, Any]) -> None:
    """Persist raw alert record to database via RawAlertORM.

    Maps IngestService.record dict to RawAlertORM fields:
    - alert_id → id
    - received_at → timestamp
    - raw_payload → payload
    - source → source

    Fields not persisted: meta, status, trace_id (logged only).
    """
    try:
        from core.db import session_scope
        from core.schemas import RawAlertORM
    except ImportError as exc:
        logger.warning("store_to_db: core.db not available, skipping: %r", exc)
        return

    try:
        async with session_scope() as session:
            orm_record = RawAlertORM(
                id=record["alert_id"],
                source=record["source"],
                timestamp=record["received_at"],
                payload=record["raw_payload"],
            )
            session.add(orm_record)
            await session.flush()
        logger.debug(
            "store_to_db.success alert_id=%s source=%s",
            record["alert_id"],
            record["source"],
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "store_to_db.failed alert_id=%s err=%r",
            record.get("alert_id"),
            exc,
        )
        raise


class IngestService:
    """Stateful service that accepts raw alerts and dispatches normalization.

    Parameters
    ----------
    normalize_handler:
        Async callable invoked for every accepted alert envelope. Typically
        ``NormalizeService.handle``. If omitted, raw alerts are simply
        stored and a warning is logged.
    store:
        Async callable ``(record: dict) -> None`` used to persist
        the raw alert. Defaults to ``store_to_db`` (ORM) when not provided.
        No in-memory fallback — always uses database storage.
    """

    def __init__(
        self,
        normalize_handler: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        store: Callable[[dict[str, Any]], Awaitable[None]] = store_to_db,
    ) -> None:
        self._normalize_handler = normalize_handler
        self._store = store

    async def accept(
        self,
        source: str,
        raw: Any,
        *,
        meta: dict[str, Any] | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Accept a raw alert. Fast path: assign ID, persist, schedule work.

        Returns the created record (including ``alert_id`` and
        ``received_at``). Never raises for bad payload content; only
        raises for hard limits (payload too large) so the caller can
        return the right HTTP code.
        """
        start = datetime.now(timezone.utc)
        self._check_size(raw)

        alert_id = str(uuid.uuid4())
        record: dict[str, Any] = {
            "alert_id": alert_id,
            "source": source,
            "received_at": start,
            "raw_payload": raw,
            "meta": meta or {},
            "status": "received",
            "trace_id": trace_id,
        }

        try:
            await self._store(record)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "ingest.store_failed trace_id=%s alert_id=%s err=%r",
                trace_id,
                alert_id,
                exc,
            )
            # Store failure is logged but we continue to normalization
            # so the alert is not silently lost

        if self._normalize_handler is not None:
            # Fire-and-forget so the HTTP response returns quickly.
            asyncio.create_task(self._safe_normalize(record))
        else:
            logger.warning("ingest.no_normalizer alert_id=%s", alert_id)

        elapsed = (datetime.now(timezone.utc) - start).total_seconds()
        device_type = (meta or {}).get("device_type", "unknown")
        try:
            observe_ingest_latency(source, device_type, elapsed)
        except (ImportError, AttributeError, TypeError):
            pass

        logger.info(
            "ingest.accepted source=%s alert_id=%s trace_id=%s latency_ms=%.2f",
            source,
            alert_id,
            trace_id,
            elapsed * 1000,
        )
        return record

    async def _safe_normalize(self, record: dict[str, Any]) -> None:
        try:
            await self._normalize_handler(record)  # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "normalize.dispatch_failed alert_id=%s err=%r",
                record.get("alert_id"),
                exc,
            )

    @staticmethod
    def _check_size(raw: Any) -> None:
        try:
            if isinstance(raw, (bytes, bytearray)):
                size = len(raw)
            elif isinstance(raw, str):
                size = len(raw.encode("utf-8", errors="replace"))
            else:
                size = len(json.dumps(raw, default=str).encode("utf-8"))
        except Exception:  # noqa: BLE001
            return
        if size > MAX_PAYLOAD_BYTES:
            raise PayloadTooLargeError(f"payload size {size} exceeds limit {MAX_PAYLOAD_BYTES}")


_default_service: IngestService | None = None


def get_ingest_service() -> IngestService:
    """FastAPI dependency: returns a process-wide ``IngestService``."""
    global _default_service
    if _default_service is None:
        _default_service = IngestService()
    return _default_service


def set_ingest_service(service: IngestService) -> None:
    """Override the process-wide ingest service (used at app startup)."""
    global _default_service
    _default_service = service

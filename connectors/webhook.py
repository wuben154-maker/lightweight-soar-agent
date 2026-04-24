"""WebhookConnector: thin adapter that the HTTP route calls into.

The actual HTTP server is FastAPI (see app/ingest/router.py). This
connector exists so that webhook-sourced alerts share the same
BaseConnector lifecycle, metrics, and status reporting as socket-based
connectors (Syslog, etc.).
"""
from __future__ import annotations

from typing import Any, Optional

from connectors.base import BaseConnector, ConnectorState


class WebhookConnector(BaseConnector):
    name = "webhook"

    async def start(self) -> None:
        self.status.state = ConnectorState.RUNNING

    async def stop(self) -> None:
        self.status.state = ConnectorState.STOPPED

    async def receive(
        self,
        source: str,
        raw: Any,
        *,
        meta: Optional[dict[str, Any]] = None,
    ) -> None:
        """Called by the HTTP route for each incoming webhook."""
        merged_meta = {"sub_source": source, **(meta or {})}
        await self._emit(raw, meta=merged_meta)

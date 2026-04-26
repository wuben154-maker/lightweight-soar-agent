"""BaseConnector: abstract pluggable source of raw alerts.

A connector ingests raw payloads from an external channel (HTTP webhook,
Syslog socket, file tail, pull API, ...) and hands each payload off to
the ingest service as a normalized envelope:

    {
        "source": "<connector name>",
        "received_at": <utc datetime>,
        "raw": <dict | str>,
        "meta": {...},  # transport-level metadata (peer ip, headers, ...)
    }
"""

from __future__ import annotations

import abc
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ConnectorState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    ERROR = "error"


@dataclass
class ConnectorStatus:
    name: str
    state: ConnectorState = ConnectorState.STOPPED
    received_total: int = 0
    failed_total: int = 0
    last_received_at: datetime | None = None
    last_error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "state": self.state.value,
            "received_total": self.received_total,
            "failed_total": self.failed_total,
            "last_received_at": (
                self.last_received_at.isoformat() if self.last_received_at else None
            ),
            "last_error": self.last_error,
            "extra": self.extra,
        }


HandlerType = Callable[[dict[str, Any]], Awaitable[None]]


class BaseConnector(abc.ABC):
    """Abstract base for any alert source connector."""

    name: str = "base"

    def __init__(self, handler: HandlerType, *, name: str | None = None) -> None:
        self._handler = handler
        self.status = ConnectorStatus(name=name or self.name)

    @abc.abstractmethod
    async def start(self) -> None:
        """Start receiving alerts. Should be non-blocking (spawn tasks)."""

    @abc.abstractmethod
    async def stop(self) -> None:
        """Stop receiving alerts and release resources."""

    async def _emit(self, raw: Any, *, meta: dict[str, Any] | None = None) -> None:
        """Forward a received payload to the handler. Never raises."""
        envelope = {
            "source": self.status.name,
            "received_at": datetime.now(timezone.utc),
            "raw": raw,
            "meta": meta or {},
        }
        try:
            await self._handler(envelope)
            self.status.received_total += 1
            self.status.last_received_at = envelope["received_at"]
        except Exception as exc:  # noqa: BLE001 - connector must not crash
            self.status.failed_total += 1
            self.status.last_error = repr(exc)

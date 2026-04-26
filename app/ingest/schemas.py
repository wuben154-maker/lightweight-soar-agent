"""Pydantic schemas for the ingest API."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class WebhookAckResponse(BaseModel):
    """Response returned by ``POST /api/v1/ingest/webhook/{source}``."""

    status: str = Field("accepted", description="Always ``accepted`` on success.")
    alert_id: UUID = Field(..., description="UUID assigned to this raw alert.")
    received_at: datetime


class ConnectorStatusResponse(BaseModel):
    name: str
    state: str
    received_total: int
    failed_total: int
    last_received_at: datetime | None = None
    last_error: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class IngestErrorResponse(BaseModel):
    status: str = "error"
    reason: str
    detail: str | None = None

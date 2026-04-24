"""【处置Agent·自动化处置】审计日志模块 Pydantic 模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AuditActionType(str, Enum):
    DECISION = "decision"
    IMPACT_CHECK = "impact_check"
    APPROVAL_REQUEST = "approval_request"
    APPROVAL_DECISION = "approval_decision"
    EXECUTION = "execution"
    ROLLBACK = "rollback"
    DRY_RUN = "dry_run"
    MODE_SWITCH = "mode_switch"
    BLOCKED = "blocked"


class AuditLogOut(BaseModel):
    audit_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    action_type: AuditActionType
    incident_id: str | None = None
    requester: str | None = None
    approver: str | None = None
    execution_result: str | None = None
    failure_reason: str | None = None
    rollback_suggestion: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    trace_id: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class AuditQuery(BaseModel):
    start_time: datetime | None = None
    end_time: datetime | None = None
    action_type: AuditActionType | None = None
    incident_id: str | None = None
    requester: str | None = None
    limit: int = 200
    offset: int = 0


class AuditExportFormat(str, Enum):
    CSV = "csv"
    JSON = "json"

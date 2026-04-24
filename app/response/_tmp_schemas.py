"""【处置Agent·自动化处置】处置响应模块 Pydantic 模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SeverityLevel(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ExecutionMode(str, Enum):
    DRY_RUN = "dry_run"
    PRODUCTION = "production"


# ── 请求 ──


class ApproveRequest(BaseModel):
    decision: ApprovalStatus = Field(..., description="approved / rejected")
    approver: str
    comment: str | None = None


class BatchApproveRequest(BaseModel):
    approval_ids: list[str] = Field(..., max_length=50)
    decision: ApprovalStatus
    approver: str
    comment: str | None = None


class ExecutionModeRequest(BaseModel):
    mode: ExecutionMode
    operator: str


# ── 响应 ──


class ApprovalTaskOut(BaseModel):
    approval_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    incident_id: str
    action_type: str
    target: str
    severity: SeverityLevel = SeverityLevel.MEDIUM
    risk_level: str = "Low"
    status: ApprovalStatus = ApprovalStatus.PENDING
    requester: str = ""
    approver: str | None = None
    template_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    timeout_at: datetime | None = None
    decided_at: datetime | None = None
    comment: str | None = None


class BatchApproveResult(BaseModel):
    succeeded: list[str] = Field(default_factory=list)
    failed: list[dict[str, str]] = Field(default_factory=list)


class SuggestedActionOut(BaseModel):
    suggestion_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    incident_id: str
    action_type: str
    target: str
    severity: str
    risk_level: str
    reason: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExecutionResultOut(BaseModel):
    execution_id: str
    action_id: str
    action_type: str
    status: str
    message: str = ""
    rollback_available: bool = False
    attempts: int = 1


class RollbackRecordOut(BaseModel):
    rollback_id: str
    execution_id: str
    action_type: str
    target: str
    status: str
    triggered_at: datetime
    completed_at: datetime | None = None
    reason: str = ""


class ImpactCheckResult(BaseModel):
    risk_level: str
    affected_resources: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    recommendation: str = "proceed"


class ApprovalTemplateOut(BaseModel):
    template_id: str
    name: str
    description: str = ""
    action_types: list[str] = Field(default_factory=list)
    auto_approve: bool = False
    conditions: dict[str, Any] = Field(default_factory=dict)

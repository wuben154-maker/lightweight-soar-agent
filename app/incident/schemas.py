"""事件关联 Pydantic 模型。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AttackStage(str, Enum):
    """ATT&CK 攻击阶段（简化版）。"""

    RECON = "reconnaissance"
    EXPLOIT = "exploitation"
    PRIV_ESC = "privilege_escalation"
    LATERAL = "lateral_movement"
    EXFIL = "exfiltration"


class AttackChainMatch(BaseModel):
    """攻击链模式匹配结果。"""

    pattern_id: str = Field(..., description="模式 ID")
    pattern_name: str = Field(..., description="模式名")
    matched_stages: list[AttackStage]
    score: float = Field(ge=0.0, le=1.0, description="匹配度")
    description: str = ""


class IncidentAlertRef(BaseModel):
    """事件关联的告警引用。"""

    alert_id: str
    severity: str
    attack_stage: str = ""
    occurred_at: datetime


class SecurityIncident(BaseModel):
    """安全事件聚合对象。"""

    incident_id: str
    correlation_key: str
    hostname: str = ""
    username: str = ""
    time_window_start: datetime
    time_window_end: datetime
    severity: str = "Medium"
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    attack_chain: list[AttackChainMatch] = Field(default_factory=list)
    related_alerts: list[IncidentAlertRef] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

"""Pydantic v2 业务/传输模型。

定义跨模块共享的标准数据结构，所有 API 入参/出参必须基于此。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Generic, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, field_validator

from core.exceptions import ErrorCode


# --------------------------------------------------------------------- #
# 枚举
# --------------------------------------------------------------------- #
class SeverityEnum(str, Enum):
    """告警/事件严重级别。"""

    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class DeviceTypeEnum(str, Enum):
    """安全设备类型。"""

    EDR = "EDR"
    FIREWALL = "Firewall"
    IDS = "IDS"
    ENDPOINT = "Endpoint"
    WAF = "WAF"
    OTHER = "Other"


class IncidentStatusEnum(str, Enum):
    """安全事件生命周期。"""

    OPEN = "open"
    INVESTIGATING = "investigating"
    CONTAINED = "contained"
    RESOLVED = "resolved"
    CLOSED = "closed"


class ApprovalStatusEnum(str, Enum):
    """审批任务状态。"""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


class ActionTypeEnum(str, Enum):
    """处置动作类型。"""

    BLOCK_IP = "block_ip"
    DISABLE_ACCOUNT = "disable_account"
    KILL_PROCESS = "kill_process"
    ISOLATE_HOST = "isolate_host"
    QUARANTINE_FILE = "quarantine_file"
    NOTIFY = "notify"
    CUSTOM = "custom"


class ExecutionStatusEnum(str, Enum):
    """处置执行状态。"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    DRY_RUN = "dry_run"


class DenoiseDecisionEnum(str, Enum):
    """降噪决策结果。"""

    KEEP = "keep"
    SUPPRESS = "suppress"
    AGGREGATE = "aggregate"
    ESCALATE = "escalate"


# --------------------------------------------------------------------- #
# 基础配置
# --------------------------------------------------------------------- #
class _BaseModel(BaseModel):
    """项目内统一基类：启用 from_attributes，禁止额外字段。"""

    model_config = ConfigDict(
        from_attributes=True,
        use_enum_values=False,
        extra="forbid",
        str_strip_whitespace=True,
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------- #
# 告警
# --------------------------------------------------------------------- #
class RawAlert(_BaseModel):
    """原始告警（未归一化前的数据）。"""

    id: UUID = Field(default_factory=uuid4, description="原始告警主键")
    source: str = Field(..., min_length=1, max_length=128, description="告警源名称")
    received_at: datetime = Field(
        default_factory=_utcnow, description="采集接收时间 (UTC)"
    )
    payload: dict[str, Any] = Field(..., description="原始报文（JSON）")


class NormalizedAlert(_BaseModel):
    """标准化告警（SRS 定义的核心字段）。"""

    alert_id: UUID = Field(default_factory=uuid4, description="归一化告警ID")
    raw_alert_id: UUID | None = Field(default=None, description="关联原始告警ID")
    source: str = Field(..., min_length=1, max_length=128, description="告警源")
    device_type: DeviceTypeEnum = Field(..., description="设备类型")
    vendor: str | None = Field(default=None, max_length=128, description="厂商")
    original_alert_id: str | None = Field(
        default=None, max_length=256, description="厂商侧告警ID"
    )
    timestamp: datetime = Field(..., description="告警发生时间 (UTC)")
    hostname: str | None = Field(default=None, max_length=255, description="主机名")
    username: str | None = Field(default=None, max_length=128, description="用户名")
    src_ip: IPvAnyAddress | None = Field(default=None, description="源 IP")
    dst_ip: IPvAnyAddress | None = Field(default=None, description="目的 IP")
    src_port: int | None = Field(default=None, description="源端口 [0,65535]")
    dst_port: int | None = Field(default=None, description="目的端口 [0,65535]")
    threat_category: str | None = Field(
        default=None, max_length=128, description="威胁分类"
    )
    severity: SeverityEnum = Field(..., description="严重级别")
    rule_name: str | None = Field(default=None, max_length=255, description="命中规则")
    raw_payload: dict[str, Any] = Field(default_factory=dict, description="原始报文")

    @field_validator("src_port", "dst_port", mode="before")
    @classmethod
    def _coerce_port(cls, v: Any) -> int | None:
        """端口容错：非法/越界/非数字值退化为 None，不抛 ValidationError。

        Why: 告警源数据质量参差，单字段畸形不应使整条告警被拒。
        """
        if v is None or v == "":
            return None
        try:
            iv = int(v)
        except (TypeError, ValueError):
            return None
        return iv if 0 <= iv <= 65535 else None


# --------------------------------------------------------------------- #
# 降噪
# --------------------------------------------------------------------- #
class DenoiseDecision(_BaseModel):
    """降噪引擎对单条告警的决策结果。"""

    alert_id: UUID = Field(..., description="被决策的告警ID")
    decision: DenoiseDecisionEnum = Field(..., description="决策类型")
    matched_rule_id: str | None = Field(default=None, description="命中规则ID")
    confidence: float = Field(
        default=0.0, ge=0.0, le=1.0, description="置信度 [0,1]"
    )
    reason: str | None = Field(default=None, max_length=1024, description="决策原因")
    aggregated_count: int = Field(default=1, ge=1, description="聚合数量")
    decided_at: datetime = Field(default_factory=_utcnow, description="决策时间")


# --------------------------------------------------------------------- #
# 事件
# --------------------------------------------------------------------- #
class SecurityIncident(_BaseModel):
    """安全事件。"""

    id: UUID = Field(default_factory=uuid4)
    title: str = Field(..., min_length=1, max_length=255)
    severity: SeverityEnum = Field(...)
    status: IncidentStatusEnum = Field(default=IncidentStatusEnum.OPEN)
    attack_chain: list[str] = Field(
        default_factory=list, description="攻击链阶段（MITRE ATT&CK tactic）"
    )
    alert_ids: list[UUID] = Field(default_factory=list, description="关联告警ID列表")
    summary: str | None = Field(default=None, max_length=2000)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


# --------------------------------------------------------------------- #
# 处置
# --------------------------------------------------------------------- #
class ImpactAssessment(_BaseModel):
    """处置动作的影响面评估（高风险动作前置检查）。"""

    target: str = Field(..., description="评估目标，如 IP / 账号 / 主机名")
    affected_assets: int = Field(default=0, ge=0, description="受影响资产数")
    risk_level: SeverityEnum = Field(..., description="风险级别")
    blockers: list[str] = Field(
        default_factory=list, description="阻断原因（非空则禁止执行）"
    )
    notes: str | None = Field(default=None, max_length=1024)


class ResponseAction(_BaseModel):
    """处置动作请求。"""

    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID = Field(..., description="关联事件ID")
    action_type: ActionTypeEnum = Field(...)
    target: str = Field(..., min_length=1, max_length=512, description="动作目标")
    params: dict[str, Any] = Field(default_factory=dict, description="动作参数")
    requires_approval: bool = Field(default=True, description="是否需审批")
    requester: str = Field(..., max_length=128, description="申请人")
    created_at: datetime = Field(default_factory=_utcnow)


class ExecutionResult(_BaseModel):
    """处置执行结果。"""

    action_id: UUID = Field(...)
    status: ExecutionStatusEnum = Field(...)
    started_at: datetime = Field(default_factory=_utcnow)
    finished_at: datetime | None = Field(default=None)
    output: dict[str, Any] = Field(default_factory=dict, description="执行器返回数据")
    error: str | None = Field(default=None, max_length=2000)
    rolled_back: bool = Field(default=False)
    rollback_at: datetime | None = Field(default=None)


class ApprovalTask(_BaseModel):
    """审批任务。"""

    id: UUID = Field(default_factory=uuid4)
    incident_id: UUID = Field(...)
    action_id: UUID = Field(...)
    status: ApprovalStatusEnum = Field(default=ApprovalStatusEnum.PENDING)
    approver: str | None = Field(default=None, max_length=128)
    requested_by: str = Field(..., max_length=128)
    reason: str | None = Field(default=None, max_length=1024)
    created_at: datetime = Field(default_factory=_utcnow)
    resolved_at: datetime | None = Field(default=None)


# --------------------------------------------------------------------- #
# 审计
# --------------------------------------------------------------------- #
class AuditRecord(_BaseModel):
    """审计日志（append-only）。"""

    id: UUID = Field(default_factory=uuid4)
    action_type: str = Field(..., max_length=64)
    incident_id: UUID | None = Field(default=None)
    requester: str = Field(..., max_length=128)
    approver: str | None = Field(default=None, max_length=128)
    execution_result: str | None = Field(default=None, max_length=64)
    detail: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=_utcnow)


# --------------------------------------------------------------------- #
# 统一响应
# --------------------------------------------------------------------- #
DataT = TypeVar("DataT")


class APIResponse(BaseModel, Generic[DataT]):
    """统一 API 返回包装。

    驾驭工程规范：`{code, msg, data, trace_id}`。
    """

    code: int = Field(default=int(ErrorCode.SUCCESS), description="业务错误码")
    msg: str = Field(default="success", description="提示信息")
    data: DataT | None = Field(default=None, description="返回数据")
    trace_id: str = Field(default="-", description="全链路追踪ID")

    @classmethod
    def ok(
        cls,
        data: DataT | None = None,
        msg: str = "success",
        trace_id: str = "-",
    ) -> "APIResponse[DataT]":
        """构造成功响应。"""
        return cls(
            code=int(ErrorCode.SUCCESS), msg=msg, data=data, trace_id=trace_id
        )

    @classmethod
    def fail(
        cls,
        code: int,
        msg: str,
        data: Any = None,
        trace_id: str = "-",
    ) -> "APIResponse[Any]":
        """构造失败响应。"""
        return cls(code=code, msg=msg, data=data, trace_id=trace_id)


__all__ = [
    "SeverityEnum",
    "DeviceTypeEnum",
    "IncidentStatusEnum",
    "ApprovalStatusEnum",
    "ActionTypeEnum",
    "ExecutionStatusEnum",
    "DenoiseDecisionEnum",
    "RawAlert",
    "NormalizedAlert",
    "DenoiseDecision",
    "SecurityIncident",
    "ImpactAssessment",
    "ResponseAction",
    "ExecutionResult",
    "ApprovalTask",
    "AuditRecord",
    "APIResponse",
]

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

    INFO = "Info"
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
    EXPIRED = "expired"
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


class AssetImportanceEnum(str, Enum):
    """资产重要性等级。"""

    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class DenoiseActionEnum(str, Enum):
    """降噪决策动作类型。"""

    SUPPRESSED = "suppressed"
    QUEUED = "queued"
    ESCALATED = "escalated"
    AUTO_REMEDIATED = "auto_remediated"


class ExecutionModeEnum(str, Enum):
    """处置执行模式。"""

    DRY_RUN = "dry_run"
    PRODUCTION = "production"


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

    alert_id: str = Field(..., description="归一化告警ID")
    trace_id: str = Field(default="", description="链路追踪ID")
    source_type: str = Field(..., description="设备/日志源类型")
    vendor: str | None = Field(default=None, max_length=128, description="厂商")
    occurred_at: datetime = Field(..., description="告警发生时间 (UTC)")
    hostname: str | None = Field(default=None, max_length=255, description="主机名")
    username: str | None = Field(default=None, max_length=128, description="用户名")
    src_ip: str | None = Field(default=None, description="源 IP")
    dst_ip: str | None = Field(default=None, description="目的 IP")
    dst_domain: str | None = Field(default=None, description="目的域名")
    process_name: str | None = Field(default=None, description="进程名")
    threat_category: str | None = Field(
        default=None, max_length=128, description="威胁分类"
    )
    rule_name: str | None = Field(default=None, max_length=255, description="命中规则")
    severity: SeverityEnum = Field(default=SeverityEnum.MEDIUM, description="严重级别")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="原始置信度")
    asset_importance: AssetImportanceEnum = Field(
        default=AssetImportanceEnum.MEDIUM, description="资产重要性"
    )
    attack_stage: str | None = Field(default=None, description="攻击阶段")
    raw_payload: dict[str, Any] = Field(default_factory=dict, description="原始报文")


# --------------------------------------------------------------------- #
# 降噪
# --------------------------------------------------------------------- #
class RuleHit(_BaseModel):
    """规则命中记录，用于全链路留痕。"""

    rule_id: str = Field(..., description="规则ID")
    rule_name: str = Field(..., description="规则名称")
    rule_type: str = Field(..., description="规则类型")
    reason: str = Field(..., description="命中原因")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="置信度")
    metadata: dict[str, Any] = Field(default_factory=dict, description="规则元数据")


class DenoiseResult(_BaseModel):
    """单条告警降噪流水线结果。"""

    alert_id: str = Field(..., description="告警ID")
    trace_id: str = Field(default="", description="链路追踪ID")
    action: DenoiseActionEnum = Field(..., description="降噪动作")
    reason: str = Field(..., description="决策原因")
    matched_rules: list[RuleHit] = Field(default_factory=list, description="命中规则列表")
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0, description="置信度")
    suggested_actions: list[str] = Field(default_factory=list, description="建议动作")
    dedupe_key: str = Field(default="", description="去重键")
    correlation_key: str = Field(default="", description="关联键")
    aggregated_into: str | None = Field(default=None, description="聚合批次ID")
    severity_before: SeverityEnum = Field(default=SeverityEnum.MEDIUM, description="处理前严重级")
    severity_after: SeverityEnum = Field(default=SeverityEnum.MEDIUM, description="处理后严重级")
    processing_ms: float = Field(default=0.0, description="处理耗时(ms)")
    is_suppressed: bool = Field(default=False, description="是否被抑制")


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
class ApproveRequest(_BaseModel):
    """审批请求。"""

    decision: ApprovalStatusEnum = Field(..., description="审批决策")
    approver: str = Field(..., description="审批人")
    comment: str | None = Field(default=None, description="审批意见")


class BatchApprovalRequest(_BaseModel):
    """批量审批请求。"""

    approval_ids: list[str] = Field(..., max_length=50, description="审批ID列表")
    decision: ApprovalStatusEnum = Field(..., description="审批决策")
    approver: str = Field(..., description="审批人")
    comment: str | None = Field(default=None, description="审批意见")


class ExecutionModeRequest(_BaseModel):
    """执行模式请求。"""

    mode: ExecutionModeEnum = Field(..., description="执行模式")
    operator: str = Field(..., description="操作人")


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


class ApprovalTaskResponse(_BaseModel):
    """审批任务响应。"""

    approval_id: str = Field(default_factory=lambda: uuid4().hex, description="审批ID")
    incident_id: str = Field(..., description="事件ID")
    action_type: str = Field(..., description="动作类型")
    target: str = Field(..., description="目标")
    severity: SeverityEnum = Field(default=SeverityEnum.MEDIUM, description="严重级")
    risk_level: str = Field(default="Low", description="风险级别")
    status: ApprovalStatusEnum = Field(default=ApprovalStatusEnum.PENDING, description="审批状态")
    requester: str = Field(default="", description="申请人")
    approver: str | None = Field(default=None, description="审批人")
    template_id: str | None = Field(default=None, description="模板ID")
    created_at: datetime = Field(default_factory=_utcnow, description="创建时间")
    timeout_at: datetime | None = Field(default=None, description="超时时间")
    decided_at: datetime | None = Field(default=None, description="决策时间")
    comment: str | None = Field(default=None, description="备注")


class BatchApprovalResult(_BaseModel):
    """批量审批结果。"""

    succeeded: list[str] = Field(default_factory=list, description="成功的审批ID")
    failed: list[dict[str, str]] = Field(default_factory=list, description="失败的审批")


class SuggestedActionResponse(_BaseModel):
    """建议动作响应。"""

    suggestion_id: str = Field(default_factory=lambda: uuid4().hex, description="建议ID")
    incident_id: str = Field(..., description="事件ID")
    action_type: str = Field(..., description="动作类型")
    target: str = Field(..., description="目标")
    severity: str = Field(..., description="严重级")
    risk_level: str = Field(..., description="风险级别")
    reason: str = Field(default="", description="原因")
    created_at: datetime = Field(default_factory=_utcnow, description="创建时间")


class ExecutionResultResponse(_BaseModel):
    """执行结果响应。"""

    execution_id: str = Field(..., description="执行ID")
    action_id: str = Field(..., description="动作ID")
    action_type: str = Field(..., description="动作类型")
    status: str = Field(..., description="执行状态")
    message: str = Field(default="", description="执行消息")
    rollback_available: bool = Field(default=False, description="是否可回滚")
    attempts: int = Field(default=1, description="尝试次数")


class RollbackRecordResponse(_BaseModel):
    """回滚记录响应。"""

    rollback_id: str = Field(..., description="回滚ID")
    execution_id: str = Field(..., description="执行ID")
    action_type: str = Field(..., description="动作类型")
    target: str = Field(..., description="目标")
    status: str = Field(..., description="回滚状态")
    triggered_at: datetime = Field(..., description="触发时间")
    completed_at: datetime | None = Field(default=None, description="完成时间")
    reason: str = Field(default="", description="原因")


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


# --------------------------------------------------------------------- #
# 降噪模块专用类型（从 app/denoise/_tmp_schemas.py 迁移）
# --------------------------------------------------------------------- #
class AssetImportanceEnum(str, Enum):
    """资产重要性等级（降噪模块专用）。"""

    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class DenoiseActionEnum(str, Enum):
    """降噪处置动作类型（与 DenoiseDecisionEnum 语义不同）。

    DenoiseDecisionEnum: 降噪决策（keep/suppress/aggregate）
    DenoiseActionEnum: 处置动作（suppressed/queued/escalated/auto_remediated）
    """

    SUPPRESSED = "suppressed"
    QUEUED = "queued"
    ESCALATED = "escalated"
    AUTO_REMEDIATED = "auto_remediated"


class DenoiseNormalizedAlert(_BaseModel):
    """降噪引擎专用的归一化告警（字段比标准 NormalizedAlert 更丰富）。

    该模型保留降噪引擎所需的所有字段，包括：
    - trace_id: 链路追踪ID
    - dst_domain: 目的域名
    - process_name: 关联进程名
    - confidence: 原始置信度
    - asset_importance: 资产重要性
    - attack_stage: 攻击阶段

    与标准 NormalizedAlert 的差异：
    - alert_id 使用 str 而非 UUID（降噪引擎历史原因）
    - source_type 而非 device_type（字段名不同）
    - occurred_at 而非 timestamp（字段名不同）
    """

    alert_id: str = Field(..., description="告警唯一ID（降噪引擎使用字符串）")
    trace_id: str = Field(default="", description="链路追踪ID")
    source_type: str = Field(..., description="设备/日志源类型")
    vendor: str = Field(default="", description="厂商")
    occurred_at: datetime = Field(..., description="告警发生时间")
    hostname: str = Field(default="", description="主机名")
    username: str = Field(default="", description="用户名")
    src_ip: str = Field(default="", description="源IP")
    dst_ip: str = Field(default="", description="目的IP")
    dst_domain: str = Field(default="", description="目的域名")
    process_name: str = Field(default="", description="关联进程名")
    threat_category: str = Field(default="", description="攻击类别")
    rule_name: str = Field(default="", description="命中规则名")
    severity: SeverityEnum = Field(default=SeverityEnum.MEDIUM, description="严重级")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="原始置信度")
    asset_importance: AssetImportanceEnum = Field(
        default=AssetImportanceEnum.MEDIUM, description="资产重要性"
    )
    attack_stage: str = Field(default="", description="攻击阶段")
    raw_payload: dict[str, Any] = Field(default_factory=dict, description="原始负载")


class RuleHit(_BaseModel):
    """降噪规则命中记录，用于全链路留痕。"""

    rule_id: str
    rule_name: str
    rule_type: str
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DenoiseResult(_BaseModel):
    """降噪流水线结果（完整版，保留所有降噪引擎字段）。

    与 DenoiseDecision 的区别：
    - DenoiseDecision: 简化的决策结果（用于跨模块传输）
    - DenoiseResult: 完整的流水线结果（降噪模块内部使用）
    """

    alert_id: str
    trace_id: str = ""
    action: DenoiseActionEnum
    reason: str
    matched_rules: list[RuleHit] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    suggested_actions: list[str] = Field(default_factory=list)
    dedupe_key: str = ""
    correlation_key: str = ""
    aggregated_into: str | None = Field(
        default=None, description="若被聚合，指向聚合批次ID"
    )
    severity_before: SeverityEnum = SeverityEnum.MEDIUM
    severity_after: SeverityEnum = SeverityEnum.MEDIUM
    processing_ms: float = 0.0
    is_suppressed: bool = False


# --------------------------------------------------------------------- #
# 处置模块 API 响应类型（从 app/response/_tmp_schemas.py 迁移）
# --------------------------------------------------------------------- #
class ExecutionModeEnum(str, Enum):
    """处置执行模式。"""

    DRY_RUN = "dry_run"
    PRODUCTION = "production"


class ApprovalRequest(_BaseModel):
    """审批请求。"""

    decision: ApprovalStatusEnum
    approver: str
    comment: str | None = None


class BatchApprovalRequest(_BaseModel):
    """批量审批请求。"""

    approval_ids: list[str] = Field(..., max_length=50)
    decision: ApprovalStatusEnum
    approver: str
    comment: str | None = None


class ExecutionModeRequest(_BaseModel):
    """执行模式切换请求。"""

    mode: ExecutionModeEnum
    operator: str


class ApprovalTaskResponse(_BaseModel):
    """审批任务响应（API 门面层）。

    与 ApprovalTask 的区别：
    - ApprovalTask: ORM 模型（数据库层）
    - ApprovalTaskResponse: API 响应模型（门面层，字段更丰富）
    """

    approval_id: str = Field(default_factory=lambda: uuid4().hex)
    incident_id: str
    action_type: str
    target: str
    severity: SeverityEnum = SeverityEnum.MEDIUM
    risk_level: str = "Low"
    status: ApprovalStatusEnum = ApprovalStatusEnum.PENDING
    requester: str = ""
    approver: str | None = None
    template_id: str | None = None
    created_at: datetime = Field(default_factory=_utcnow)
    timeout_at: datetime | None = None
    decided_at: datetime | None = None
    comment: str | None = None


class BatchApprovalResult(_BaseModel):
    """批量审批结果。"""

    succeeded: list[str] = Field(default_factory=list)
    failed: list[dict[str, str]] = Field(default_factory=list)


class SuggestedActionResponse(_BaseModel):
    """处置建议响应。"""

    suggestion_id: str = Field(default_factory=lambda: uuid4().hex)
    incident_id: str
    action_type: str
    target: str
    severity: str
    risk_level: str
    reason: str = ""
    created_at: datetime = Field(default_factory=_utcnow)


class ExecutionResultResponse(_BaseModel):
    """执行结果响应。"""

    execution_id: str
    action_id: str
    action_type: str
    status: str
    message: str = ""
    rollback_available: bool = False
    attempts: int = 1


class RollbackRecordResponse(_BaseModel):
    """回滚记录响应。"""

    rollback_id: str
    execution_id: str
    action_type: str
    target: str
    status: str
    triggered_at: datetime
    completed_at: datetime | None = None
    reason: str = ""


class ImpactCheckResponse(_BaseModel):
    """影响检查结果响应。"""

    risk_level: str
    affected_resources: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    recommendation: str = "proceed"


class ApprovalTemplateResponse(_BaseModel):
    """审批模板响应。"""

    template_id: str
    name: str
    description: str = ""
    action_types: list[str] = Field(default_factory=list)
    auto_approve: bool = False
    conditions: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "SeverityEnum",
    "DeviceTypeEnum",
    "IncidentStatusEnum",
    "ApprovalStatusEnum",
    "ActionTypeEnum",
    "ExecutionStatusEnum",
    "DenoiseDecisionEnum",
    "AssetImportanceEnum",
    "DenoiseActionEnum",
    "ExecutionModeEnum",
    "RawAlert",
    "NormalizedAlert",
    "RuleHit",
    "DenoiseResult",
    "DenoiseDecision",
    "SecurityIncident",
    "ApproveRequest",
    "BatchApprovalRequest",
    "ExecutionModeRequest",
    "ImpactAssessment",
    "ResponseAction",
    "ExecutionResult",
    "ApprovalTaskResponse",
    "BatchApprovalResult",
    "SuggestedActionResponse",
    "ExecutionResultResponse",
    "RollbackRecordResponse",
    "ImpactCheckResponse",
    "ApprovalTemplateResponse",
    "ApprovalTask",
    "AuditRecord",
    "APIResponse",
]

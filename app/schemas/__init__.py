"""应用层 Pydantic Schema 门面。

按领域拆分后统一再导出 `core.models` 中定义的传输对象，
供 `app.api.*` 路由层直接导入。保持以下原则：

- 模块间通过 Pydantic 模型传参，禁止互相引用 ORM 类。
- 业务字段的单一事实来源仍在 `core.models`；本包只负责分发与扩展。

【架构Agent·架构与核心组件】
"""

from app.schemas.alert import NormalizedAlert, RawAlert
from app.schemas.audit import AuditRecord
from app.schemas.common import APIResponse
from app.schemas.denoise import DenoiseDecision, DenoiseDecisionEnum
from app.schemas.enums import (
    ActionTypeEnum,
    ApprovalStatusEnum,
    DeviceTypeEnum,
    ExecutionStatusEnum,
    IncidentStatusEnum,
    SeverityEnum,
)
from app.schemas.incident import SecurityIncident
from app.schemas.response import (
    ApprovalTask,
    ExecutionResult,
    ImpactAssessment,
    ResponseAction,
)

__all__ = [
    "APIResponse",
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
]

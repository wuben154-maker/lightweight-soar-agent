"""降噪流水线【临时】Pydantic 模型。

【降噪Agent·降噪与事件关联】

⚠️ 临时文件说明（遵循 项目主Agent 契约基线）
    - 本文件遵循 `_tmp_schemas.py` 命名约定，所有类型仅限降噪模块内部使用
    - 架构Agent 交付 `core/schemas.py` 后必须立即迁移并删除本文件
    - 禁止将本模块的类型对外 API 直接暴露

字段参考：docs/00-团队共享上下文.md §4.5 与 SRS §3.1.4
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """告警严重级。"""

    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    INFO = "Info"


class AssetImportance(str, Enum):
    """资产重要性等级。"""

    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class ActionType(str, Enum):
    """处置决策动作类型。"""

    SUPPRESSED = "suppressed"
    QUEUED = "queued"
    ESCALATED = "escalated"
    AUTO_REMEDIATED = "auto_remediated"


class NormalizedAlert(BaseModel):
    """归一化后的标准告警。

    该结构与采集Agent 的输出字段对齐；多余字段放在 raw_payload 中。
    """

    alert_id: str = Field(..., description="原始告警唯一 ID")
    trace_id: str = Field(default="", description="链路追踪 ID")
    source_type: str = Field(..., description="设备/日志源类型")
    vendor: str = Field(default="", description="厂商")
    occurred_at: datetime = Field(..., description="告警发生时间")
    hostname: str = Field(default="", description="主机名")
    username: str = Field(default="", description="用户名")
    src_ip: str = Field(default="", description="源 IP")
    dst_ip: str = Field(default="", description="目的 IP")
    dst_domain: str = Field(default="", description="目的域名")
    process_name: str = Field(default="", description="关联进程名")
    threat_category: str = Field(default="", description="攻击类别")
    rule_name: str = Field(default="", description="命中规则名")
    severity: Severity = Field(default=Severity.MEDIUM, description="严重级")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="原始置信度")
    asset_importance: AssetImportance = Field(
        default=AssetImportance.MEDIUM, description="资产重要性"
    )
    attack_stage: str = Field(default="", description="攻击阶段")
    raw_payload: dict[str, Any] = Field(default_factory=dict, description="原始负载")


class RuleHit(BaseModel):
    """规则命中记录，用于全链路留痕。"""

    rule_id: str
    rule_name: str
    rule_type: str
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DenoiseResult(BaseModel):
    """单条告警降噪流水线结果。"""

    alert_id: str
    trace_id: str = ""
    action: ActionType
    reason: str
    matched_rules: list[RuleHit] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    suggested_actions: list[str] = Field(default_factory=list)
    dedupe_key: str = ""
    correlation_key: str = ""
    aggregated_into: Optional[str] = Field(
        default=None, description="若被聚合，指向聚合批次 ID"
    )
    severity_before: Severity = Severity.MEDIUM
    severity_after: Severity = Severity.MEDIUM
    processing_ms: float = 0.0
    is_suppressed: bool = False

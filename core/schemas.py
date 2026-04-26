"""SQLAlchemy 2.0 ORM 表模型。

共定义 12 张表，其中 `raw_alerts` / `normalized_alerts` / `audit_logs`
采用 Postgres 声明式 RANGE 分区（按月）。分区子表的创建由 alembic
迁移脚本负责；ORM 层仅声明父表。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """项目所有 ORM 模型的基类。"""

    type_annotation_map = {
        dict[str, Any]: JSONB,
    }


class _TimestampMixin:
    """强制所有表包含 created_at / updated_at 字段。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )


# --------------------------------------------------------------------- #
# 1. 原始告警（按月分区）
# --------------------------------------------------------------------- #
class RawAlertORM(Base):
    __tablename__ = "raw_alerts"
    __table_args__ = (
        PrimaryKeyConstraint("id", "timestamp"),
        Index("ix_raw_alerts_source_ts", "source", "timestamp"),
        {"postgresql_partition_by": "RANGE (timestamp)"},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), default=uuid4)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )


# --------------------------------------------------------------------- #
# 2. 归一化告警（按月分区）
# --------------------------------------------------------------------- #
class NormalizedAlertORM(Base):
    __tablename__ = "normalized_alerts"
    __table_args__ = (
        PrimaryKeyConstraint("id", "timestamp"),
        Index("ix_norm_alerts_severity_ts", "severity", "timestamp"),
        Index("ix_norm_alerts_device_type_ts", "device_type", "timestamp"),
        Index("ix_norm_alerts_hostname", "hostname"),
        Index("ix_norm_alerts_src_ip", "src_ip"),
        {"postgresql_partition_by": "RANGE (timestamp)"},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), default=uuid4)
    raw_alert_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False)
    vendor: Mapped[str | None] = mapped_column(String(128))
    original_alert_id: Mapped[str | None] = mapped_column(String(256))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hostname: Mapped[str | None] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(128))
    src_ip: Mapped[str | None] = mapped_column(INET)
    dst_ip: Mapped[str | None] = mapped_column(INET)
    threat_category: Mapped[str | None] = mapped_column(String(128))
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_name: Mapped[str | None] = mapped_column(String(255))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


# --------------------------------------------------------------------- #
# 3. 安全事件
# --------------------------------------------------------------------- #
class SecurityIncidentORM(Base, _TimestampMixin):
    __tablename__ = "security_incidents"
    __table_args__ = (Index("ix_incidents_status_severity", "status", "severity"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    attack_chain: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    alert_ids: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    summary: Mapped[str | None] = mapped_column(Text)


# --------------------------------------------------------------------- #
# 4. 审批任务
# --------------------------------------------------------------------- #
class ApprovalTaskORM(Base, _TimestampMixin):
    __tablename__ = "approval_tasks"
    __table_args__ = (
        Index("ix_approval_status", "status"),
        Index("ix_approval_incident", "incident_id"),
        Index("ix_approval_approval_id", "approval_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    approval_id: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    incident_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("security_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    action_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(512), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="Medium")
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="Low")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    requester: Mapped[str] = mapped_column(String(128), nullable=False)
    approver: Mapped[str | None] = mapped_column(String(128))
    template_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    timeout_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------- #
# 5. 审计日志（append-only, 按月分区）
# --------------------------------------------------------------------- #
class AuditLogORM(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        PrimaryKeyConstraint("id", "timestamp"),
        Index("ix_audit_action_ts", "action_type", "timestamp"),
        Index("ix_audit_incident", "incident_id"),
        {"postgresql_partition_by": "RANGE (timestamp)"},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), default=uuid4)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    incident_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    requester: Mapped[str] = mapped_column(String(128), nullable=False)
    approver: Mapped[str | None] = mapped_column(String(128))
    execution_result: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


# --------------------------------------------------------------------- #
# 6. 规则度量
# --------------------------------------------------------------------- #
class RuleMetricORM(Base, _TimestampMixin):
    __tablename__ = "rule_metrics"
    __table_args__ = (
        UniqueConstraint("rule_id", "date", name="uq_rule_metric_rule_date"),
        Index("ix_rule_metric_date", "date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[str] = mapped_column(String(128), nullable=False)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    false_positive_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


# --------------------------------------------------------------------- #
# 7. 系统配置
# --------------------------------------------------------------------- #
class SystemConfigORM(Base, _TimestampMixin):
    __tablename__ = "system_config"
    __table_args__ = (UniqueConstraint("config_key", name="uq_system_config_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(128), nullable=False)
    config_value: Mapped[str] = mapped_column(Text, nullable=False)
    config_type: Mapped[str] = mapped_column(String(32), nullable=False, default="str")
    description: Mapped[str | None] = mapped_column(Text)


# --------------------------------------------------------------------- #
# 8. 执行历史
# --------------------------------------------------------------------- #
class ExecutionHistoryORM(Base, _TimestampMixin):
    __tablename__ = "execution_history"
    __table_args__ = (
        Index("ix_exec_incident", "incident_id"),
        Index("ix_exec_status", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("security_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    action_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rolled_back: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rollback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------- #
# 8b. 回滚候选项（P0-4 持久化）
# --------------------------------------------------------------------- #
class RollbackCandidateORM(Base, _TimestampMixin):
    __tablename__ = "rollback_candidates"
    __table_args__ = (
        Index("ix_rollback_status", "status"),
        Index("ix_rollback_execution_id", "execution_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    execution_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(512), nullable=False)
    incident_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("security_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    requester: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    human_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_alert_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    correlated_incident: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rolled_back: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------- #
# 9. 连接器状态
# --------------------------------------------------------------------- #
class ConnectorStatusORM(Base, _TimestampMixin):
    __tablename__ = "connector_status"
    __table_args__ = (UniqueConstraint("source_name", name="uq_connector_source_name"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


# --------------------------------------------------------------------- #
# 10. 降噪规则（扩展）
# --------------------------------------------------------------------- #
class DenoiseRuleORM(Base, _TimestampMixin):
    __tablename__ = "denoise_rules"
    __table_args__ = (
        UniqueConstraint("rule_id", name="uq_denoise_rule_id"),
        Index("ix_denoise_rule_enabled", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# --------------------------------------------------------------------- #
# 11. 用户
# --------------------------------------------------------------------- #
class UserORM(Base, _TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username", name="uq_users_username"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="analyst")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------- #
# 12. 角色
# --------------------------------------------------------------------- #
class RoleORM(Base, _TimestampMixin):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("name", name="uq_roles_name"),
        CheckConstraint("name <> ''", name="ck_roles_name_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    permissions: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


__all__ = [
    "Base",
    "RawAlertORM",
    "NormalizedAlertORM",
    "SecurityIncidentORM",
    "ApprovalTaskORM",
    "AuditLogORM",
    "RuleMetricORM",
    "SystemConfigORM",
    "ExecutionHistoryORM",
    "RollbackCandidateORM",
    "ConnectorStatusORM",
    "DenoiseRuleORM",
    "UserORM",
    "RoleORM",
]

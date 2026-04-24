"""initial schema: 12 tables + partitions + audit append-only triggers.

Revision ID: 20260424_0001
Revises:
Create Date: 2026-04-24

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260424_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TS = sa.DateTime(timezone=True)


def _month_bounds(year: int, month: int) -> tuple[str, str]:
    """返回 [YYYY-MM-01, next-month-01) 区间（ISO 格式字符串）。"""
    start = f"{year:04d}-{month:02d}-01"
    if month == 12:
        end = f"{year + 1:04d}-01-01"
    else:
        end = f"{year:04d}-{month + 1:02d}-01"
    return start, end


def _create_monthly_partitions(parent: str, months_ahead: int = 2) -> None:
    """为父表创建当月及未来若干月分区。"""
    now = datetime.now(timezone.utc)
    year, month = now.year, now.month
    for offset in range(months_ahead + 1):
        y = year + (month - 1 + offset) // 12
        m = (month - 1 + offset) % 12 + 1
        child = f"{parent}_{y:04d}{m:02d}"
        start, end = _month_bounds(y, m)
        op.execute(
            sa.text(
                f"CREATE TABLE IF NOT EXISTS {child} PARTITION OF {parent} "
                f"FOR VALUES FROM ('{start}') TO ('{end}')"
            )
        )


def upgrade() -> None:
    # --------------------------------------------------------------- #
    # 1. raw_alerts（按月分区）
    # --------------------------------------------------------------- #
    op.execute(
        """
        CREATE TABLE raw_alerts (
            id UUID NOT NULL,
            source VARCHAR(128) NOT NULL,
            "timestamp" TIMESTAMPTZ NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (id, "timestamp")
        ) PARTITION BY RANGE ("timestamp")
        """
    )
    op.execute(
        "CREATE INDEX ix_raw_alerts_source_ts ON raw_alerts (source, \"timestamp\")"
    )
    op.execute("CREATE INDEX ix_raw_alerts_created_at ON raw_alerts (created_at)")
    _create_monthly_partitions("raw_alerts")

    # --------------------------------------------------------------- #
    # 2. normalized_alerts（按月分区）
    # --------------------------------------------------------------- #
    op.execute(
        """
        CREATE TABLE normalized_alerts (
            id UUID NOT NULL,
            raw_alert_id UUID,
            source VARCHAR(128) NOT NULL,
            device_type VARCHAR(32) NOT NULL,
            vendor VARCHAR(128),
            original_alert_id VARCHAR(256),
            "timestamp" TIMESTAMPTZ NOT NULL,
            hostname VARCHAR(255),
            username VARCHAR(128),
            src_ip INET,
            dst_ip INET,
            threat_category VARCHAR(128),
            severity VARCHAR(16) NOT NULL,
            rule_name VARCHAR(255),
            raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (id, "timestamp")
        ) PARTITION BY RANGE ("timestamp")
        """
    )
    op.execute(
        "CREATE INDEX ix_norm_alerts_severity_ts ON normalized_alerts "
        "(severity, \"timestamp\")"
    )
    op.execute(
        "CREATE INDEX ix_norm_alerts_device_type_ts ON normalized_alerts "
        "(device_type, \"timestamp\")"
    )
    op.execute("CREATE INDEX ix_norm_alerts_hostname ON normalized_alerts (hostname)")
    op.execute("CREATE INDEX ix_norm_alerts_src_ip ON normalized_alerts (src_ip)")
    _create_monthly_partitions("normalized_alerts")

    # --------------------------------------------------------------- #
    # 3. security_incidents
    # --------------------------------------------------------------- #
    op.create_table(
        "security_incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column(
            "attack_chain",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "alert_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("summary", sa.Text()),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_incidents_status_severity",
        "security_incidents",
        ["status", "severity"],
    )
    op.create_index(
        "ix_security_incidents_created_at",
        "security_incidents",
        ["created_at"],
    )

    # --------------------------------------------------------------- #
    # 4. approval_tasks
    # --------------------------------------------------------------- #
    op.create_table(
        "approval_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("security_incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("requested_by", sa.String(128), nullable=False),
        sa.Column("approver", sa.String(128)),
        sa.Column("reason", sa.Text()),
        sa.Column("resolved_at", _TS),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_approval_status", "approval_tasks", ["status"])
    op.create_index("ix_approval_incident", "approval_tasks", ["incident_id"])

    # --------------------------------------------------------------- #
    # 5. audit_logs（按月分区 + append-only 触发器）
    # --------------------------------------------------------------- #
    op.execute(
        """
        CREATE TABLE audit_logs (
            id UUID NOT NULL,
            action_type VARCHAR(64) NOT NULL,
            incident_id UUID,
            requester VARCHAR(128) NOT NULL,
            approver VARCHAR(128),
            execution_result VARCHAR(64),
            detail JSONB NOT NULL DEFAULT '{}'::jsonb,
            "timestamp" TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (id, "timestamp")
        ) PARTITION BY RANGE ("timestamp")
        """
    )
    op.execute(
        "CREATE INDEX ix_audit_action_ts ON audit_logs "
        "(action_type, \"timestamp\")"
    )
    op.execute("CREATE INDEX ix_audit_incident ON audit_logs (incident_id)")
    _create_monthly_partitions("audit_logs")

    # append-only 触发器
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_logs_deny_modify()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only (% denied)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_no_update
        BEFORE UPDATE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_no_delete
        BEFORE DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();
        """
    )

    # --------------------------------------------------------------- #
    # 6. rule_metrics
    # --------------------------------------------------------------- #
    op.create_table(
        "rule_metrics",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("rule_id", sa.String(128), nullable=False),
        sa.Column("date", _TS, nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "false_positive_count", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "avg_confidence", sa.Float(), nullable=False, server_default="0.0"
        ),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("rule_id", "date", name="uq_rule_metric_rule_date"),
    )
    op.create_index("ix_rule_metric_date", "rule_metrics", ["date"])

    # --------------------------------------------------------------- #
    # 7. system_config
    # --------------------------------------------------------------- #
    op.create_table(
        "system_config",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("config_key", sa.String(128), nullable=False),
        sa.Column("config_value", sa.Text(), nullable=False),
        sa.Column(
            "config_type", sa.String(32), nullable=False, server_default="str"
        ),
        sa.Column("description", sa.Text()),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("config_key", name="uq_system_config_key"),
    )

    # --------------------------------------------------------------- #
    # 8. execution_history
    # --------------------------------------------------------------- #
    op.create_table(
        "execution_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("security_incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("target", sa.String(512), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column(
            "result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", _TS),
        sa.Column("finished_at", _TS),
        sa.Column(
            "rolled_back", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("rollback_at", _TS),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_exec_incident", "execution_history", ["incident_id"])
    op.create_index("ix_exec_status", "execution_history", ["status"])

    # --------------------------------------------------------------- #
    # 9. connector_status
    # --------------------------------------------------------------- #
    op.create_table(
        "connector_status",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("source_name", sa.String(128), nullable=False),
        sa.Column("source_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("last_received_at", _TS),
        sa.Column("last_error", sa.Text()),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source_name", name="uq_connector_source_name"),
    )

    # --------------------------------------------------------------- #
    # 10. denoise_rules
    # --------------------------------------------------------------- #
    op.create_table(
        "denoise_rules",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("rule_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "conditions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "window_seconds", sa.Integer(), nullable=False, server_default="300"
        ),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("rule_id", name="uq_denoise_rule_id"),
    )
    op.create_index("ix_denoise_rule_enabled", "denoise_rules", ["enabled"])

    # --------------------------------------------------------------- #
    # 11. users
    # --------------------------------------------------------------- #
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("username", sa.String(128), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255)),
        sa.Column("role", sa.String(32), nullable=False, server_default="analyst"),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("last_login_at", _TS),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    # --------------------------------------------------------------- #
    # 12. roles
    # --------------------------------------------------------------- #
    op.create_table(
        "roles",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("name", name="uq_roles_name"),
        sa.CheckConstraint("name <> ''", name="ck_roles_name_nonempty"),
    )

    # 默认角色种子
    op.execute(
        """
        INSERT INTO roles (name, description, permissions, created_at, updated_at)
        VALUES
            ('admin', '管理员：可配置、审批、执行所有动作',
                '{"admin": true, "approve": true, "execute": true, "view": true}'::jsonb,
                now(), now()),
            ('analyst', '分析员：可查看与执行已授权的动作',
                '{"admin": false, "approve": false, "execute": true, "view": true}'::jsonb,
                now(), now())
        ON CONFLICT (name) DO NOTHING
        """
    )


def downgrade() -> None:
    # 触发器依附于表，表先删就好。这里兜底显式 DROP。
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_deny_modify()")

    op.drop_table("roles")
    op.drop_table("users")
    op.drop_index("ix_denoise_rule_enabled", table_name="denoise_rules")
    op.drop_table("denoise_rules")
    op.drop_table("connector_status")
    op.drop_index("ix_exec_status", table_name="execution_history")
    op.drop_index("ix_exec_incident", table_name="execution_history")
    op.drop_table("execution_history")
    op.drop_table("system_config")
    op.drop_index("ix_rule_metric_date", table_name="rule_metrics")
    op.drop_table("rule_metrics")

    # 分区父表：CASCADE 会同时清理所有子分区
    op.execute("DROP TABLE IF EXISTS audit_logs CASCADE")
    op.drop_index("ix_approval_incident", table_name="approval_tasks")
    op.drop_index("ix_approval_status", table_name="approval_tasks")
    op.drop_table("approval_tasks")
    op.drop_index("ix_security_incidents_created_at", table_name="security_incidents")
    op.drop_index("ix_incidents_status_severity", table_name="security_incidents")
    op.drop_table("security_incidents")
    op.execute("DROP TABLE IF EXISTS normalized_alerts CASCADE")
    op.execute("DROP TABLE IF EXISTS raw_alerts CASCADE")

"""P0-4 审批与回滚候选项持久化.

- approval_tasks 表新增字段：approval_id, action_type, target, risk_level,
  severity, template_id, comment, timeout_at
- 新建 rollback_candidates 表：回滚候选项持久化

Revision ID: 20260526_0004
Revises: 20260520_0003
Create Date: 2026-05-26

【处置Agent·自动化处置】
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260526_0004"
down_revision: str | None = "20260520_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── approval_tasks 新增字段 ───────────────────────────────────────
    # approval_id: 全局唯一字符串 ID（供 API 层引用）
    op.add_column(
        "approval_tasks",
        sa.Column("approval_id", sa.String(64), nullable=True),
    )
    op.execute(
        "UPDATE approval_tasks SET approval_id = id::text WHERE approval_id IS NULL"
    )
    op.alter_column("approval_tasks", "approval_id", nullable=False)
    op.create_index("ix_approval_approval_id", "approval_tasks", ["approval_id"], unique=True)

    # action_type / target: 动作类型和目标（冗余存储，便于独立查询）
    op.add_column(
        "approval_tasks",
        sa.Column("action_type", sa.String(64), server_default="unknown", nullable=False),
    )
    op.add_column(
        "approval_tasks",
        sa.Column("target", sa.String(512), server_default="unknown", nullable=False),
    )

    # severity / risk_level: 严重级别和风险级别
    op.add_column(
        "approval_tasks",
        sa.Column("severity", sa.String(16), server_default="Medium", nullable=False),
    )
    op.add_column(
        "approval_tasks",
        sa.Column("risk_level", sa.String(16), server_default="Low", nullable=False),
    )

    # template_id: 所属审批模板
    op.add_column(
        "approval_tasks",
        sa.Column("template_id", sa.String(64), nullable=True),
    )

    # comment: 审批意见
    op.add_column(
        "approval_tasks",
        sa.Column("comment", sa.Text(), nullable=True),
    )

    # timeout_at: 超时时间（UTC）
    op.add_column(
        "approval_tasks",
        sa.Column("timeout_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── rollback_candidates 表 ───────────────────────────────────────
    op.create_table(
        "rollback_candidates",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("execution_id", sa.String(64), nullable=False, unique=True),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("target", sa.String(512), nullable=False),
        sa.Column(
            "incident_id",
            sa.UUID(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("requester", sa.String(128), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("human_confirmed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("last_alert_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlated_incident", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("rolled_back", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_rollback_status", "rollback_candidates", ["status"])
    op.create_index("ix_rollback_execution_id", "rollback_candidates", ["execution_id"], unique=True)

    # 外键（rollback_candidates.incident_id → security_incidents.id）
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'security_incidents'
            ) THEN
                ALTER TABLE rollback_candidates
                ADD CONSTRAINT fk_rollback_candidates_incident
                FOREIGN KEY (incident_id) REFERENCES security_incidents(id) ON DELETE CASCADE;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("rollback_candidates")
    op.drop_index("ix_approval_approval_id", "approval_tasks")
    op.drop_column("approval_tasks", "timeout_at")
    op.drop_column("approval_tasks", "comment")
    op.drop_column("approval_tasks", "template_id")
    op.drop_column("approval_tasks", "risk_level")
    op.drop_column("approval_tasks", "severity")
    op.drop_column("approval_tasks", "target")
    op.drop_column("approval_tasks", "action_type")
    op.drop_column("approval_tasks", "approval_id")

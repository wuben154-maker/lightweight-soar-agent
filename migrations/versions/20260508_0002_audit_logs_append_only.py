"""audit_logs append-only triggers aligned with deploy/postgres/security.sql

- 用新函数 `soar_audit_logs_block_mutation`（带 ERRCODE insufficient_privilege）
  替换初始迁移中的 `audit_logs_deny_modify`
- 触发器统一命名 `trg_audit_logs_no_update / no_delete / no_truncate`
- 新增 TRUNCATE 防护（R5 要求）

Revision ID: 20260508_0002
Revises: 20260424_0001
Create Date: 2026-05-08

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "20260508_0002"
down_revision: str | None = "20260424_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_UPGRADE_SQL = r"""
-- 1. 移除初始迁移中的旧版触发器 / 函数
DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs;
DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs;
DROP FUNCTION IF EXISTS audit_logs_deny_modify();

-- 2. 等保合规版本：带 ERRCODE，阻断 UPDATE / DELETE / TRUNCATE
CREATE OR REPLACE FUNCTION soar_audit_logs_block_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'audit_logs 表禁止 % 操作（append-only，等保合规要求）', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs;
CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION soar_audit_logs_block_mutation();

DROP TRIGGER IF EXISTS trg_audit_logs_no_delete ON audit_logs;
CREATE TRIGGER trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION soar_audit_logs_block_mutation();

DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs;
CREATE TRIGGER trg_audit_logs_no_truncate
BEFORE TRUNCATE ON audit_logs
FOR EACH STATEMENT EXECUTE FUNCTION soar_audit_logs_block_mutation();
"""


_DOWNGRADE_SQL = r"""
-- 还原到初始迁移的保护策略（仅 UPDATE / DELETE，无 TRUNCATE 与 ERRCODE）
DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs;
DROP TRIGGER IF EXISTS trg_audit_logs_no_delete ON audit_logs;
DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs;
DROP FUNCTION IF EXISTS soar_audit_logs_block_mutation();

CREATE OR REPLACE FUNCTION audit_logs_deny_modify()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only (% denied)', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();

CREATE TRIGGER audit_logs_no_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();
"""


def upgrade() -> None:
    # 拆分为多个语句以兼容 asyncpg
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_deny_modify()")

    op.execute(
        """
CREATE OR REPLACE FUNCTION soar_audit_logs_block_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'audit_logs 表禁止 % 操作（append-only，等保合规要求）', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql
"""
    )

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs")
    op.execute(
        """
CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION soar_audit_logs_block_mutation()
"""
    )

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete ON audit_logs")
    op.execute(
        """
CREATE TRIGGER trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION soar_audit_logs_block_mutation()
"""
    )

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs")
    op.execute(
        """
CREATE TRIGGER trg_audit_logs_no_truncate
BEFORE TRUNCATE ON audit_logs
FOR EACH STATEMENT EXECUTE FUNCTION soar_audit_logs_block_mutation()
"""
    )


def downgrade() -> None:
    # 拆分为多个语句以兼容 asyncpg
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS soar_audit_logs_block_mutation()")

    op.execute(
        """
CREATE OR REPLACE FUNCTION audit_logs_deny_modify()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only (% denied)', TG_OP;
END;
$$ LANGUAGE plpgsql
"""
    )

    op.execute(
        """
CREATE TRIGGER audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify()
"""
    )

    op.execute(
        """
CREATE TRIGGER audit_logs_no_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify()
"""
    )

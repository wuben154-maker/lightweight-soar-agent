"""Alembic 迁移补丁 — audit_logs TRUNCATE 触发器

【安全Agent·安全与合规】致架构 Agent 的补丁片段。
请在初始迁移（或新增 revision）中追加以下 upgrade / downgrade 操作，
以便 Alembic 管控的 schema 与 deploy/postgres/security.sql 完全一致。

放置位置建议：
    alembic/versions/<rev>_audit_logs_append_only.py
或合入已有的初始 migration 的 upgrade() 末尾。
"""

AUDIT_LOGS_TRIGGER_UPGRADE_SQL = r"""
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

AUDIT_LOGS_TRIGGER_DOWNGRADE_SQL = r"""
DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs;
DROP TRIGGER IF EXISTS trg_audit_logs_no_delete ON audit_logs;
DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs;
DROP FUNCTION IF EXISTS soar_audit_logs_block_mutation();
"""


def upgrade_audit_logs_triggers(op) -> None:
    """在 Alembic upgrade() 中调用。"""
    op.execute(AUDIT_LOGS_TRIGGER_UPGRADE_SQL)


def downgrade_audit_logs_triggers(op) -> None:
    """在 Alembic downgrade() 中调用。"""
    op.execute(AUDIT_LOGS_TRIGGER_DOWNGRADE_SQL)

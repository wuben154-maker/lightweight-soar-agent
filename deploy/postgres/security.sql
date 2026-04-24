-- =====================================================================
-- 【安全Agent·安全与合规】
-- PostgreSQL 安全配置：
--   1) audit_logs 表触发器 —— 禁止 UPDATE/DELETE，保证 append-only。
--   2) 应用数据库用户最小权限原则（预留）。
--   3) 可选启用 Row Level Security。
--
-- 在数据库初始化完成（表结构迁移完成）之后执行。
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. audit_logs append-only 触发器
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- 2. 应用用户最小权限（按需启用）
--   假设创建了专用应用账号 soar_app。
-- ---------------------------------------------------------------------
-- REVOKE ALL ON SCHEMA public FROM PUBLIC;
-- GRANT USAGE ON SCHEMA public TO soar_app;
-- GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO soar_app;
-- GRANT INSERT ON audit_logs TO soar_app;  -- 只允许追加
-- REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM soar_app;
-- ALTER DEFAULT PRIVILEGES IN SCHEMA public
--   GRANT SELECT, INSERT, UPDATE ON TABLES TO soar_app;

-- ---------------------------------------------------------------------
-- 3. 可选 Row Level Security（按需启用）
-- ---------------------------------------------------------------------
-- ALTER TABLE security_incidents ENABLE ROW LEVEL SECURITY;
-- CREATE POLICY incident_tenant_isolation ON security_incidents
--   USING (tenant_id = current_setting('app.tenant_id', true));

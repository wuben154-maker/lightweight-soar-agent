BEGIN;

-- Running downgrade 20260424_0001 -> 

DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs;

DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs;

DROP FUNCTION IF EXISTS audit_logs_deny_modify();

DROP TABLE roles;

DROP TABLE users;

DROP INDEX ix_denoise_rule_enabled;

DROP TABLE denoise_rules;

DROP TABLE connector_status;

DROP INDEX ix_exec_status;

DROP INDEX ix_exec_incident;

DROP TABLE execution_history;

DROP TABLE system_config;

DROP INDEX ix_rule_metric_date;

DROP TABLE rule_metrics;

DROP TABLE IF EXISTS audit_logs CASCADE;

DROP INDEX ix_approval_incident;

DROP INDEX ix_approval_status;

DROP TABLE approval_tasks;

DROP INDEX ix_security_incidents_created_at;

DROP INDEX ix_incidents_status_severity;

DROP TABLE security_incidents;

DROP TABLE IF EXISTS normalized_alerts CASCADE;

DROP TABLE IF EXISTS raw_alerts CASCADE;

DELETE FROM alembic_version WHERE alembic_version.version_num = '20260424_0001';

DROP TABLE alembic_version;

COMMIT;


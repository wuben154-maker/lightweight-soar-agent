BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 20260424_0001

CREATE TABLE raw_alerts (
            id UUID NOT NULL,
            source VARCHAR(128) NOT NULL,
            "timestamp" TIMESTAMPTZ NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (id, "timestamp")
        ) PARTITION BY RANGE ("timestamp");

CREATE INDEX ix_raw_alerts_source_ts ON raw_alerts (source, "timestamp");

CREATE INDEX ix_raw_alerts_created_at ON raw_alerts (created_at);

CREATE TABLE IF NOT EXISTS raw_alerts_202604 PARTITION OF raw_alerts FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');

CREATE TABLE IF NOT EXISTS raw_alerts_202605 PARTITION OF raw_alerts FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');

CREATE TABLE IF NOT EXISTS raw_alerts_202606 PARTITION OF raw_alerts FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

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
        ) PARTITION BY RANGE ("timestamp");

CREATE INDEX ix_norm_alerts_severity_ts ON normalized_alerts (severity, "timestamp");

CREATE INDEX ix_norm_alerts_device_type_ts ON normalized_alerts (device_type, "timestamp");

CREATE INDEX ix_norm_alerts_hostname ON normalized_alerts (hostname);

CREATE INDEX ix_norm_alerts_src_ip ON normalized_alerts (src_ip);

CREATE TABLE IF NOT EXISTS normalized_alerts_202604 PARTITION OF normalized_alerts FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');

CREATE TABLE IF NOT EXISTS normalized_alerts_202605 PARTITION OF normalized_alerts FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');

CREATE TABLE IF NOT EXISTS normalized_alerts_202606 PARTITION OF normalized_alerts FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

CREATE TABLE security_incidents (
    id UUID NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    severity VARCHAR(16) NOT NULL, 
    status VARCHAR(32) DEFAULT 'open' NOT NULL, 
    attack_chain JSONB DEFAULT '{}'::jsonb, 
    alert_ids JSONB DEFAULT '{}'::jsonb, 
    summary TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_incidents_status_severity ON security_incidents (status, severity);

CREATE INDEX ix_security_incidents_created_at ON security_incidents (created_at);

CREATE TABLE approval_tasks (
    id UUID NOT NULL, 
    incident_id UUID NOT NULL, 
    action_id UUID NOT NULL, 
    status VARCHAR(32) DEFAULT 'pending' NOT NULL, 
    requested_by VARCHAR(128) NOT NULL, 
    approver VARCHAR(128), 
    reason TEXT, 
    resolved_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(incident_id) REFERENCES security_incidents (id) ON DELETE CASCADE
);

CREATE INDEX ix_approval_status ON approval_tasks (status);

CREATE INDEX ix_approval_incident ON approval_tasks (incident_id);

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
        ) PARTITION BY RANGE ("timestamp");

CREATE INDEX ix_audit_action_ts ON audit_logs (action_type, "timestamp");

CREATE INDEX ix_audit_incident ON audit_logs (incident_id);

CREATE TABLE IF NOT EXISTS audit_logs_202604 PARTITION OF audit_logs FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');

CREATE TABLE IF NOT EXISTS audit_logs_202605 PARTITION OF audit_logs FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');

CREATE TABLE IF NOT EXISTS audit_logs_202606 PARTITION OF audit_logs FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

CREATE OR REPLACE FUNCTION audit_logs_deny_modify()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only (% denied)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;;

CREATE TRIGGER audit_logs_no_update
        BEFORE UPDATE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();;

CREATE TRIGGER audit_logs_no_delete
        BEFORE DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_deny_modify();;

CREATE TABLE rule_metrics (
    id BIGSERIAL NOT NULL, 
    rule_id VARCHAR(128) NOT NULL, 
    date TIMESTAMP WITH TIME ZONE NOT NULL, 
    hit_count INTEGER DEFAULT '0' NOT NULL, 
    false_positive_count INTEGER DEFAULT '0' NOT NULL, 
    avg_confidence FLOAT DEFAULT '0.0' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_rule_metric_rule_date UNIQUE (rule_id, date)
);

CREATE INDEX ix_rule_metric_date ON rule_metrics (date);

CREATE TABLE system_config (
    id BIGSERIAL NOT NULL, 
    config_key VARCHAR(128) NOT NULL, 
    config_value TEXT NOT NULL, 
    config_type VARCHAR(32) DEFAULT 'str' NOT NULL, 
    description TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_system_config_key UNIQUE (config_key)
);

CREATE TABLE execution_history (
    id UUID NOT NULL, 
    incident_id UUID NOT NULL, 
    action_id UUID NOT NULL, 
    action_type VARCHAR(64) NOT NULL, 
    target VARCHAR(512) NOT NULL, 
    status VARCHAR(32) DEFAULT 'pending' NOT NULL, 
    result JSONB DEFAULT '{}'::jsonb, 
    error TEXT, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    rolled_back BOOLEAN DEFAULT false NOT NULL, 
    rollback_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(incident_id) REFERENCES security_incidents (id) ON DELETE CASCADE
);

CREATE INDEX ix_exec_incident ON execution_history (incident_id);

CREATE INDEX ix_exec_status ON execution_history (status);

CREATE TABLE connector_status (
    id BIGSERIAL NOT NULL, 
    source_name VARCHAR(128) NOT NULL, 
    source_type VARCHAR(64) NOT NULL, 
    status VARCHAR(32) DEFAULT 'unknown' NOT NULL, 
    last_received_at TIMESTAMP WITH TIME ZONE, 
    last_error TEXT, 
    config JSONB DEFAULT '{}'::jsonb, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_connector_source_name UNIQUE (source_name)
);

CREATE TABLE denoise_rules (
    id BIGSERIAL NOT NULL, 
    rule_id VARCHAR(128) NOT NULL, 
    name VARCHAR(255) NOT NULL, 
    description TEXT, 
    conditions JSONB NOT NULL, 
    action VARCHAR(32) NOT NULL, 
    priority INTEGER DEFAULT '100' NOT NULL, 
    window_seconds INTEGER DEFAULT '300' NOT NULL, 
    enabled BOOLEAN DEFAULT true NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_denoise_rule_id UNIQUE (rule_id)
);

CREATE INDEX ix_denoise_rule_enabled ON denoise_rules (enabled);

CREATE TABLE users (
    id BIGSERIAL NOT NULL, 
    username VARCHAR(128) NOT NULL, 
    hashed_password VARCHAR(255) NOT NULL, 
    email VARCHAR(255), 
    role VARCHAR(32) DEFAULT 'analyst' NOT NULL, 
    enabled BOOLEAN DEFAULT true NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_users_username UNIQUE (username)
);

CREATE TABLE roles (
    id BIGSERIAL NOT NULL, 
    name VARCHAR(64) NOT NULL, 
    description TEXT, 
    permissions JSONB DEFAULT '{}'::jsonb, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_roles_name UNIQUE (name), 
    CONSTRAINT ck_roles_name_nonempty CHECK (name <> '')
);

INSERT INTO roles (name, description, permissions, created_at, updated_at)
        VALUES
            ('admin', '管理员：可配置、审批、执行所有动作',
                '{"admin": true, "approve": true, "execute": true, "view": true}'::jsonb,
                now(), now()),
            ('analyst', '分析员：可查看与执行已授权的动作',
                '{"admin": false, "approve": false, "execute": true, "view": true}'::jsonb,
                now(), now())
        ON CONFLICT (name) DO NOTHING;

INSERT INTO alembic_version (version_num) VALUES ('20260424_0001') RETURNING alembic_version.version_num;

COMMIT;


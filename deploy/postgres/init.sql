-- 【部署Agent·部署与运维】Postgres 初始化脚本
-- 由 docker-entrypoint-initdb.d 在首次启动时自动执行。
-- 运行用户已经是 POSTGRES_USER，数据库已经是 POSTGRES_DB。

\connect :dbname

-- 必要扩展
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS btree_gin;

-- 应用只读账号（供 BI/巡检使用，可选）
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'soar_readonly') THEN
        CREATE ROLE soar_readonly LOGIN PASSWORD 'readonly-change-me' NOINHERIT;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE :"dbname" TO soar_readonly;
GRANT USAGE ON SCHEMA public TO soar_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO soar_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON SEQUENCES TO soar_readonly;

-- 性能建议
ALTER DATABASE :"dbname" SET timezone TO 'Asia/Shanghai';
ALTER DATABASE :"dbname" SET statement_timeout TO '60s';
ALTER DATABASE :"dbname" SET idle_in_transaction_session_timeout TO '300s';

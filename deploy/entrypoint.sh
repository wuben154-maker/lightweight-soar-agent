#!/usr/bin/env bash
# =============================================================================
# 轻量化SOAR+安全告警降噪Agent V1 - 容器入口脚本
# 【部署Agent·部署与运维】
# 支持子命令：api | syslog-server | scheduler | worker | shell
# =============================================================================
set -euo pipefail

MODE="${1:-api}"
shift || true

APP_HOST="${APP_HOST:-0.0.0.0}"
APP_PORT="${APP_PORT:-8000}"

# =============================================================================
# 辅助函数
# =============================================================================

wait_for_db() {
    local host="${POSTGRES_HOST:-db}"
    local port="${POSTGRES_PORT:-5432}"
    echo "[entrypoint] waiting for postgres ${host}:${port} ..."
    local retries=30
    while ! (echo > "/dev/tcp/${host}/${port}") 2>/dev/null; do
        retries=$((retries - 1))
        if [ "${retries}" -le 0 ]; then
            echo "[entrypoint] postgres not reachable, abort" >&2
            exit 1
        fi
        sleep 1
    done
    echo "[entrypoint] postgres is reachable"
}

wait_for_redis() {
    local host="${REDIS_HOST:-redis}"
    local port="${REDIS_PORT:-6379}"
    echo "[entrypoint] waiting for redis ${host}:${port} ..."
    local retries=30
    while ! (echo > "/dev/tcp/${host}/${port}") 2>/dev/null; do
        retries=$((retries - 1))
        if [ "${retries}" -le 0 ]; then
            echo "[entrypoint] redis not reachable, abort" >&2
            exit 1
        fi
        sleep 1
    done
    echo "[entrypoint] redis is reachable"
}

run_migrations() {
    # 生产环境由 app lifespan 统一执行 alembic；此处仅在 MIGRATE_ON_ENTRYPOINT=true 时兜底
    if [ "${MIGRATE_ON_ENTRYPOINT:-false}" != "true" ]; then
        return 0
    fi
    if [ -f /app/alembic.ini ] || [ -d /app/app/alembic ]; then
        echo "[entrypoint] running alembic upgrade head ..."
        cd /app && alembic upgrade head || echo "[entrypoint][warn] alembic failed, continuing"
    fi
}

init_admin_user() {
    # 首次部署时创建默认管理员账户
    if [ "${SKIP_ADMIN_INIT:-false}" = "true" ]; then
        echo "[entrypoint] SKIP_ADMIN_INIT=true, skipping admin init"
        return 0
    fi
    echo "[entrypoint] initializing admin user ..."
    cd /app && python -m scripts.init_admin \
        --username "${DEFAULT_ADMIN_USERNAME:-admin}" \
        --email "${DEFAULT_ADMIN_EMAIL:-admin@example.com}" \
        --password "${DEFAULT_ADMIN_PASSWORD:-ChangeMeOnFirstLogin!2026}" \
        || echo "[entrypoint][warn] admin init failed, continuing (may already exist)"
}

# =============================================================================
# 子命令处理
# =============================================================================

case "${MODE}" in
    api)
        wait_for_db
        wait_for_redis
        run_migrations
        init_admin_user
        EXTRA_ARGS=()
        for arg in "$@"; do
            [ "${arg}" = "--reload" ] && EXTRA_ARGS+=("--reload")
        done
        exec uvicorn app.main:app \
            --host "${APP_HOST}" --port "${APP_PORT}" \
            --proxy-headers --forwarded-allow-ips='*' \
            "${EXTRA_ARGS[@]}"
        ;;
    syslog-server)
        wait_for_db
        echo "[entrypoint] starting syslog server ..."
        exec python -m app.ingest.syslog_server
        ;;
    scheduler)
        wait_for_db
        echo "[entrypoint] starting scheduler ..."
        exec python -m scripts.archive_tasks
        ;;
    worker)
        wait_for_db
        echo "[entrypoint] starting worker ..."
        exec python -m app.worker
        ;;
    init)
        # 独立初始化命令（不启动服务）
        wait_for_db
        run_migrations
        init_admin_user
        echo "[entrypoint] init completed"
        ;;
    shell)
        exec /bin/bash
        ;;
    *)
        echo "[entrypoint] unknown mode: ${MODE}, executing as: ${MODE} $@" >&2
        exec "${MODE}" "$@"
        ;;
esac

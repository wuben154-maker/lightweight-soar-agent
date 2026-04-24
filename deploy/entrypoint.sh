#!/usr/bin/env bash
# 【部署Agent·部署与运维】容器入口脚本
# 支持子命令：api | syslog-server | scheduler | worker | shell
set -euo pipefail

MODE="${1:-api}"
shift || true

APP_HOST="${APP_HOST:-0.0.0.0}"
APP_PORT="${APP_PORT:-8000}"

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

case "${MODE}" in
    api)
        wait_for_db
        run_migrations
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
        exec python -m app.syslog_server
        ;;
    scheduler)
        wait_for_db
        exec python -m scripts.archive_tasks
        ;;
    worker)
        wait_for_db
        exec python -m app.worker
        ;;
    shell)
        exec /bin/bash
        ;;
    *)
        exec "${MODE}" "$@"
        ;;
esac

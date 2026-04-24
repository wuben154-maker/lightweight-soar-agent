#!/usr/bin/env bash
# 【部署Agent·部署与运维】健康检查脚本
# 调用 /health 与 /ready；任一失败时退出码非0
set -euo pipefail

HOST="${HEALTHCHECK_HOST:-127.0.0.1}"
PORT="${HEALTHCHECK_PORT:-8000}"
BASE="http://${HOST}:${PORT}"
TIMEOUT="${HEALTHCHECK_TIMEOUT:-5}"

check() {
    local path="$1"
    local expect="${2:-200}"
    local body code
    body="$(curl -sS -o /tmp/.hc_body -w '%{http_code}' -m "${TIMEOUT}" "${BASE}${path}" || echo "000")"
    code="${body}"
    if [ "${code}" != "${expect}" ]; then
        echo "[unhealthy] ${path} -> HTTP ${code}"
        cat /tmp/.hc_body 2>/dev/null || true
        echo
        return 1
    fi
    echo "[ok] ${path} -> HTTP ${code}"
}

rc=0
check "/health" 200 || rc=1
check "/ready"  200 || rc=1
exit "${rc}"

#!/usr/bin/env bash
# 【部署Agent·部署与运维】Alembic迁移测试执行脚本
# 在docker-compose环境中执行完整迁移测试，归档日志到docs/milestones/
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

LOG_DIR="${ROOT}/docs/milestones"
LOG_FILE="${LOG_DIR}/P2-alembic-real-run.log"

mkdir -p "${LOG_DIR}"

echo "========================================" | tee "${LOG_FILE}"
echo "Alembic Migration Test - Docker Compose" | tee -a "${LOG_FILE}"
echo "Timestamp: $(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee -a "${LOG_FILE}"
echo "========================================" | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

# 检查docker-compose环境
if ! docker compose ps db &>/dev/null; then
    echo "[ERROR] PostgreSQL container not running. Start with: docker compose up -d db" | tee -a "${LOG_FILE}"
    exit 1
fi

echo "[INFO] PostgreSQL container is running" | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

# 等待数据库就绪
echo "[INFO] Waiting for PostgreSQL to be ready..." | tee -a "${LOG_FILE}"
for i in {1..30}; do
    if docker compose exec -T db pg_isready -U soar -d soar &>/dev/null; then
        echo "[INFO] PostgreSQL is ready" | tee -a "${LOG_FILE}"
        break
    fi
    if [ "$i" -eq 30 ]; then
        echo "[ERROR] PostgreSQL not ready after 30s" | tee -a "${LOG_FILE}"
        exit 1
    fi
    sleep 1
done
echo "" | tee -a "${LOG_FILE}"

# 执行迁移测试
echo "[INFO] Running Alembic migration test..." | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

if docker compose exec -T db psql -U soar -d soar -c "SELECT version();" >> "${LOG_FILE}" 2>&1; then
    echo "[INFO] PostgreSQL version logged" | tee -a "${LOG_FILE}"
fi
echo "" | tee -a "${LOG_FILE}"

# 在容器中执行测试脚本（如果app容器运行）或本地执行
if docker compose ps app | grep -q "Up"; then
    echo "[INFO] Executing test in app container..." | tee -a "${LOG_FILE}"
    docker compose exec -T app python /app/scripts/test_alembic_migrations.py 2>&1 | tee -a "${LOG_FILE}"
    TEST_RC=${PIPESTATUS[0]}
else
    echo "[INFO] Executing test locally..." | tee -a "${LOG_FILE}"
    python scripts/test_alembic_migrations.py 2>&1 | tee -a "${LOG_FILE}"
    TEST_RC=$?
fi

echo "" | tee -a "${LOG_FILE}"
echo "========================================" | tee -a "${LOG_FILE}"
if [ "${TEST_RC}" -eq 0 ]; then
    echo "✓ Alembic Migration Test PASSED" | tee -a "${LOG_FILE}"
else
    echo "✗ Alembic Migration Test FAILED (exit code: ${TEST_RC})" | tee -a "${LOG_FILE}"
fi
echo "========================================" | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"
echo "Log saved to: ${LOG_FILE}" | tee -a "${LOG_FILE}"

exit "${TEST_RC}"

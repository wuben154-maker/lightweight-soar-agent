#!/usr/bin/env bash
# 【部署Agent·部署与运维】docker-compose完整启动验证
# 验证所有服务启动 + /health、/ready、/metrics三端点联通
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

LOG_DIR="${ROOT}/docs/milestones"
LOG_FILE="${LOG_DIR}/P2-I2-docker-compose-startup.log"

mkdir -p "${LOG_DIR}"

echo "========================================" | tee "${LOG_FILE}"
echo "Docker Compose Startup Verification" | tee -a "${LOG_FILE}"
echo "Timestamp: $(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee -a "${LOG_FILE}"
echo "========================================" | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

# 检查.env文件
if [ ! -f .env ]; then
    echo "[WARN] .env not found, copying from .env.example" | tee -a "${LOG_FILE}"
    if [ -f .env.example ]; then
        cp .env.example .env
        echo "[INFO] Please edit .env and set POSTGRES_PASSWORD and JWT_SECRET_KEY" | tee -a "${LOG_FILE}"
        echo "[INFO] Then re-run this script" | tee -a "${LOG_FILE}"
        exit 1
    else
        echo "[ERROR] .env.example not found" | tee -a "${LOG_FILE}"
        exit 1
    fi
fi

# 1. 启动服务
echo "[1/5] Starting docker-compose services..." | tee -a "${LOG_FILE}"
if docker compose up -d >> "${LOG_FILE}" 2>&1; then
    echo "✓ docker-compose up -d completed" | tee -a "${LOG_FILE}"
else
    echo "✗ docker-compose up -d failed" | tee -a "${LOG_FILE}"
    exit 1
fi
echo "" | tee -a "${LOG_FILE}"

# 2. 等待服务就绪
echo "[2/5] Waiting for services to be ready (max 60s)..." | tee -a "${LOG_FILE}"
sleep 5

for i in {1..12}; do
    docker compose ps >> "${LOG_FILE}" 2>&1

    # 检查db健康状态
    DB_HEALTHY=$(docker compose ps db --format json 2>/dev/null | grep -o '"Health":"healthy"' || echo "")

    # 检查app运行状态
    APP_RUNNING=$(docker compose ps app --format json 2>/dev/null | grep -o '"State":"running"' || echo "")

    if [ -n "${DB_HEALTHY}" ] && [ -n "${APP_RUNNING}" ]; then
        echo "✓ Services are ready" | tee -a "${LOG_FILE}"
        break
    fi

    if [ "$i" -eq 12 ]; then
        echo "✗ Services not ready after 60s" | tee -a "${LOG_FILE}"
        docker compose logs >> "${LOG_FILE}" 2>&1
        exit 1
    fi

    sleep 5
done
echo "" | tee -a "${LOG_FILE}"

# 3. 验证服务状态
echo "[3/5] Verifying service status..." | tee -a "${LOG_FILE}"
docker compose ps | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

# 4. 测试三端点
echo "[4/5] Testing endpoints..." | tee -a "${LOG_FILE}"

HOST="127.0.0.1"
PORT="8000"
BASE_URL="http://${HOST}:${PORT}"

test_endpoint() {
    local path="$1"
    local expect_code="${2:-200}"
    local name="$3"

    echo "Testing ${name} (${path})..." | tee -a "${LOG_FILE}"

    HTTP_CODE=$(curl -sS -o /tmp/endpoint_body_$$.txt -w '%{http_code}' -m 10 "${BASE_URL}${path}" 2>>/dev/null || echo "000")

    if [ "${HTTP_CODE}" = "${expect_code}" ]; then
        echo "  ✓ ${name} responded with HTTP ${HTTP_CODE}" | tee -a "${LOG_FILE}"
        cat /tmp/endpoint_body_$$.txt >> "${LOG_FILE}"
        echo "" >> "${LOG_FILE}"
        rm -f /tmp/endpoint_body_$$.txt
        return 0
    else
        echo "  ✗ ${name} failed with HTTP ${HTTP_CODE} (expected ${expect_code})" | tee -a "${LOG_FILE}"
        cat /tmp/endpoint_body_$$.txt >> "${LOG_FILE}" 2>/dev/null || true
        echo "" >> "${LOG_FILE}"
        rm -f /tmp/endpoint_body_$$.txt
        return 1
    fi
}

HEALTH_OK=0
READY_OK=0
METRICS_OK=0

if test_endpoint "/health" 200 "Health Check"; then
    HEALTH_OK=1
fi

if test_endpoint "/ready" 200 "Readiness Check"; then
    READY_OK=1
fi

if test_endpoint "/metrics" 200 "Metrics Endpoint"; then
    METRICS_OK=1
fi

echo "" | tee -a "${LOG_FILE}"

# 5. 汇总结果
echo "[5/5] Test Summary:" | tee -a "${LOG_FILE}"
echo "  /health:  $([ "${HEALTH_OK}" -eq 1 ] && echo PASS || echo FAIL)" | tee -a "${LOG_FILE}"
echo "  /ready:   $([ "${READY_OK}" -eq 1 ] && echo PASS || echo FAIL)" | tee -a "${LOG_FILE}"
echo "  /metrics: $([ "${METRICS_OK}" -eq 1 ] && echo PASS || echo FAIL)" | tee -a "${LOG_FILE}"
echo "" | tee -a "${LOG_FILE}"

echo "========================================" | tee -a "${LOG_FILE}"
if [ "${HEALTH_OK}" -eq 1 ] && [ "${READY_OK}" -eq 1 ] && [ "${METRICS_OK}" -eq 1 ]; then
    echo "✓ P2-I2 Docker Compose Startup Test PASSED" | tee -a "${LOG_FILE}"
    echo "========================================" | tee -a "${LOG_FILE}"
    echo "" | tee -a "${LOG_FILE}"
    echo "Log saved to: ${LOG_FILE}" | tee -a "${LOG_FILE}"
    exit 0
else
    echo "✗ P2-I2 Docker Compose Startup Test FAILED" | tee -a "${LOG_FILE}"
    echo "========================================" | tee -a "${LOG_FILE}"
    echo "" | tee -a "${LOG_FILE}"
    echo "Collecting logs for debugging..." | tee -a "${LOG_FILE}"
    docker compose logs --tail=100 >> "${LOG_FILE}" 2>&1
    echo "" | tee -a "${LOG_FILE}"
    echo "Log saved to: ${LOG_FILE}" | tee -a "${LOG_FILE}"
    exit 1
fi

#!/usr/bin/env bash
# 【部署Agent·部署与运维】Docker镜像构建与性能测试
# 验证镜像大小<500MB，启动时间<30s
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

LOG_DIR="${ROOT}/docs/milestones"
BUILD_LOG="${LOG_DIR}/R4-docker-build.log"
STARTUP_LOG="${LOG_DIR}/R4-docker-startup.log"

mkdir -p "${LOG_DIR}"

IMAGE_NAME="soar-agent:test"
CONTAINER_NAME="soar-test-$$"

echo "========================================" | tee "${BUILD_LOG}"
echo "Docker Image Build & Performance Test" | tee -a "${BUILD_LOG}"
echo "Timestamp: $(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee -a "${BUILD_LOG}"
echo "========================================" | tee -a "${BUILD_LOG}"
echo "" | tee -a "${BUILD_LOG}"

# 1. 构建镜像
echo "[1/4] Building Docker image..." | tee -a "${BUILD_LOG}"
BUILD_START=$(date +%s)

if docker build -t "${IMAGE_NAME}" -f Dockerfile . >> "${BUILD_LOG}" 2>&1; then
    BUILD_END=$(date +%s)
    BUILD_TIME=$((BUILD_END - BUILD_START))
    echo "✓ Build completed in ${BUILD_TIME}s" | tee -a "${BUILD_LOG}"
else
    echo "✗ Build failed" | tee -a "${BUILD_LOG}"
    exit 1
fi
echo "" | tee -a "${BUILD_LOG}"

# 2. 测量镜像大小
echo "[2/4] Measuring image size..." | tee -a "${BUILD_LOG}"
IMAGE_SIZE=$(docker images "${IMAGE_NAME}" --format "{{.Size}}")
IMAGE_SIZE_BYTES=$(docker images "${IMAGE_NAME}" --format "{{.Size}}" | numfmt --from=iec 2>/dev/null || echo "unknown")

echo "Image: ${IMAGE_NAME}" | tee -a "${BUILD_LOG}"
echo "Size: ${IMAGE_SIZE}" | tee -a "${BUILD_LOG}"

# 检查是否<500MB
SIZE_MB=$(echo "${IMAGE_SIZE}" | sed 's/MB//' | sed 's/GB/*1024/' | bc 2>/dev/null || echo "999")
if (( $(echo "${SIZE_MB} < 500" | bc -l 2>/dev/null || echo 0) )); then
    echo "✓ Size check PASSED (<500MB)" | tee -a "${BUILD_LOG}"
    SIZE_OK=1
else
    echo "✗ Size check FAILED (>500MB)" | tee -a "${BUILD_LOG}"
    SIZE_OK=0
fi
echo "" | tee -a "${BUILD_LOG}"

# 3. 测量启动时间
echo "[3/4] Testing container startup time..." | tee "${STARTUP_LOG}"

# 清理旧容器
docker rm -f "${CONTAINER_NAME}" &>/dev/null || true

# 启动容器（使用最小配置，不依赖外部数据库）
STARTUP_START=$(date +%s.%N)

docker run -d \
    --name "${CONTAINER_NAME}" \
    -e APP_ENV=test \
    -e DATABASE_URL=postgresql+psycopg2://soar:soar@localhost:5432/soar \
    -e ENABLE_SCHEDULER=false \
    -p 18000:8000 \
    "${IMAGE_NAME}" api >> "${STARTUP_LOG}" 2>&1

# 等待/health返回200
MAX_WAIT=30
ELAPSED=0
HEALTH_OK=0

echo "Waiting for /health endpoint (max ${MAX_WAIT}s)..." | tee -a "${STARTUP_LOG}"

while [ "${ELAPSED}" -lt "${MAX_WAIT}" ]; do
    if curl -fsS http://127.0.0.1:18000/health &>/dev/null; then
        STARTUP_END=$(date +%s.%N)
        STARTUP_TIME=$(echo "${STARTUP_END} - ${STARTUP_START}" | bc)
        echo "✓ Container started and /health responded in ${STARTUP_TIME}s" | tee -a "${STARTUP_LOG}"
        HEALTH_OK=1
        break
    fi
    sleep 1
    ELAPSED=$((ELAPSED + 1))
done

if [ "${HEALTH_OK}" -eq 0 ]; then
    STARTUP_END=$(date +%s.%N)
    STARTUP_TIME=$(echo "${STARTUP_END} - ${STARTUP_START}" | bc)
    echo "✗ Container failed to respond within ${MAX_WAIT}s (elapsed: ${STARTUP_TIME}s)" | tee -a "${STARTUP_LOG}"
    docker logs "${CONTAINER_NAME}" >> "${STARTUP_LOG}" 2>&1
fi

# 检查启动时间<30s
if [ "${HEALTH_OK}" -eq 1 ] && (( $(echo "${STARTUP_TIME} < 30" | bc -l) )); then
    echo "✓ Startup time check PASSED (<30s)" | tee -a "${STARTUP_LOG}"
    STARTUP_OK=1
else
    echo "✗ Startup time check FAILED (>30s or unhealthy)" | tee -a "${STARTUP_LOG}"
    STARTUP_OK=0
fi
echo "" | tee -a "${STARTUP_LOG}"

# 4. 清理
echo "[4/4] Cleanup..." | tee -a "${STARTUP_LOG}"
docker stop "${CONTAINER_NAME}" >> "${STARTUP_LOG}" 2>&1 || true
docker rm "${CONTAINER_NAME}" >> "${STARTUP_LOG}" 2>&1 || true
echo "" | tee -a "${STARTUP_LOG}"

# 汇总结果
echo "========================================" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
echo "Test Summary:" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
echo "  Image Size: ${IMAGE_SIZE} (target: <500MB) - $([ "${SIZE_OK}" -eq 1 ] && echo PASS || echo FAIL)" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
echo "  Startup Time: ${STARTUP_TIME:-N/A}s (target: <30s) - $([ "${STARTUP_OK}" -eq 1 ] && echo PASS || echo FAIL)" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
echo "========================================" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"

if [ "${SIZE_OK}" -eq 1 ] && [ "${STARTUP_OK}" -eq 1 ]; then
    echo "✓ R4 Docker Performance Test PASSED" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
    exit 0
else
    echo "✗ R4 Docker Performance Test FAILED" | tee -a "${BUILD_LOG}" | tee -a "${STARTUP_LOG}"
    exit 1
fi

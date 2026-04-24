#!/usr/bin/env bash
# 【部署Agent·部署与运维】日志轮转（补充方案，容器内推荐 stdout + docker log driver）
# 针对开发环境 /var/log/soar-agent/app.log 等落盘日志执行轮转与压缩
set -euo pipefail

LOG_DIR="${LOG_DIR:-/var/log/soar-agent}"
KEEP_DAYS="${LOG_KEEP_DAYS:-7}"
MAX_BYTES="${LOG_MAX_BYTES:-104857600}"   # 100MB

[ -d "${LOG_DIR}" ] || { echo "日志目录不存在：${LOG_DIR}"; exit 0; }

rotate_one() {
    local f="$1"
    local size
    size=$(stat -c '%s' "${f}" 2>/dev/null || echo 0)
    if [ "${size}" -ge "${MAX_BYTES}" ]; then
        local ts; ts="$(date +%Y%m%d-%H%M%S)"
        echo "[log_rotate] rotate ${f} (size=${size})"
        mv "${f}" "${f}.${ts}"
        : > "${f}"
        gzip -9 "${f}.${ts}"
    fi
}

export -f rotate_one
find "${LOG_DIR}" -maxdepth 3 -type f -name "*.log" -exec bash -c 'rotate_one "$0"' {} \;

echo "[log_rotate] 清理 ${KEEP_DAYS} 天前的压缩日志"
find "${LOG_DIR}" -type f \( -name "*.log.*.gz" -o -name "*.gz" \) -mtime +"${KEEP_DAYS}" -print -delete

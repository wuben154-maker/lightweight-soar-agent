#!/usr/bin/env bash
# =============================================================================
# 日志轮转与归档脚本（增强版）
# 【部署Agent·部署与运维】P4-S2
# 功能：日志轮转 / 压缩 / 过期清理 / JSON 格式检测 / Loki 上报接口
# 使用：./log_rotate.sh                    # 常规轮转
#       ./log_rotate.sh --loki            # 上报至 Grafana Loki
#       ./log_rotate.sh --compress-all     # 压缩所有未压缩日志
# =============================================================================
set -euo pipefail

LOG_DIR="${LOG_DIR:-/var/log/soar-agent}"
KEEP_DAYS="${LOG_KEEP_DAYS:-7}"
MAX_BYTES="${LOG_MAX_BYTES:-104857600}"   # 100MB
COMPRESS_LEVEL="${COMPRESS_LEVEL:-9}"
LOKI_URL="${LOKI_URL:-}"
LOKI_TENANT="${LOKI_TENANT:-}"

# ---------- 工具函数 ----------
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] [log_rotate] $*"; }
is_json() { head -1 "$1" 2>/dev/null | grep -q '^[[:space:]]*{'; }

# ---------- 日志轮转 ----------
rotate_one() {
    local f="$1"
    local size
    size=$(stat -c '%s' "${f}" 2>/dev/null || echo 0)
    if [ "${size}" -ge "${MAX_BYTES}" ]; then
        local ts; ts="$(date +%Y%m%d-%H%M%S)"
        local rotated="${f}.${ts}"
        log "rotate ${f} (size=${size})"
        mv "${f}" "${rotated}"
        : > "${f}"
        # 检测 JSON 格式并标记
        if is_json "${rotated}"; then
            gzip -"${COMPRESS_LEVEL}" "${rotated}"
            mv "${rotated}.gz" "${rotated}.json.gz"
            log "compressed JSON log: ${rotated}.json.gz"
        else
            gzip -"${COMPRESS_LEVEL}" "${rotated}"
            log "compressed: ${rotated}.gz"
        fi
    fi
}

# ---------- 全量压缩 ----------
compress_all() {
    log "Compressing all uncompressed logs in ${LOG_DIR}"
    find "${LOG_DIR}" -maxdepth 3 -type f \
        \( -name "*.log" -o -name "*.log.*" \) \
        ! -name "*.gz" ! -name "*.json.gz" -print0 | while IFS= read -r -d '' f; do
        if is_json "${f}"; then
            gzip -"${COMPRESS_LEVEL}" "${f}"
            mv "${f}.gz" "${f}.json.gz"
        else
            gzip -"${COMPRESS_LEVEL}" "${f}"
        fi
        log "compressed: ${f}"
    done
}

# ---------- Loki 上报 ----------
push_to_loki() {
    if [ -z "${LOKI_URL}" ]; then
        log "LOKI_URL not configured, skipping Loki push"
        return 0
    fi

    log "Pushing logs to Loki: ${LOKI_URL}"

    local temp_file="/tmp/loki_push_$$.ndjson"
    > "${temp_file}"

    find "${LOG_DIR}" -maxdepth 2 -type f \
        \( -name "*.json.gz" -o -name "*.json" \) -mtime -1 | while read -r f; do
        local labels="filename=$(basename "${f}")"
        if [[ "${f}" == *.gz ]]; then
            zcat "${f}" | while read -r line; do
                echo "{\"streams\":[{\"labels\":\"${labels}\",\"entries\":[{\"ts\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"line\":\"${line}\"}]}]}" >> "${temp_file}"
            done
        else
            while read -r line; do
                echo "{\"streams\":[{\"labels\":\"${labels}\",\"entries\":[{\"ts\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"line\":\"${line}\"}]}]}" >> "${temp_file}"
            done < "${f}"
        fi
    done

    if [ -s "${temp_file}" ]; then
        curl -s -X POST -H "Content-Type: application/json" \
            "${LOKI_URL}/loki/api/v1/push" \
            -H "X-Scope-OrgID: ${LOKI_TENANT:-soar}" \
            --data-binary "@${temp_file}" | head -5
        log "Pushed $(wc -l < "${temp_file}") log entries to Loki"
    else
        log "No recent logs to push to Loki"
    fi

    rm -f "${temp_file}"
}

# ---------- 主入口 ----------
MODE="${1:-rotate}"

case "${MODE}" in
    --loki|-l)
        push_to_loki
        ;;
    --compress-all|-c)
        compress_all
        ;;
    *)
        # 常规轮转
        [ -d "${LOG_DIR}" ] || { log "LOG_DIR not found: ${LOG_DIR}"; exit 0; }

        export -f rotate_one
        find "${LOG_DIR}" -maxdepth 3 -type f -name "*.log" | while read -r f; do
            rotate_one "${f}"
        done

        # 清理过期
        log "Cleaning logs older than ${KEEP_DAYS} days"
        find "${LOG_DIR}" -type f \
            \( -name "*.log.*.gz" -o -name "*.log.*.json.gz" -o -name "*.json.gz" -o -name "*.gz" \) \
            -mtime +"${KEEP_DAYS}" -print -delete

        log "Log rotation complete. Keeping ${KEEP_DAYS} days"
        ;;
esac
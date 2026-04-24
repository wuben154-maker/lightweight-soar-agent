#!/usr/bin/env bash
# 【部署Agent·部署与运维】运行期监控：拉取 /metrics 关键指标并与阈值对比
# 退出码：0 健康；1 有告警；2 脚本错误
set -euo pipefail

HOST="${MONITOR_HOST:-127.0.0.1}"
PORT="${MONITOR_PORT:-8000}"
URL="http://${HOST}:${PORT}/metrics"

# 阈值（可用环境变量覆盖）
TH_DB_WAIT="${TH_DB_WAIT:-10}"                       # 等待队列长度
TH_HTTP_P95="${TH_HTTP_P95:-2.0}"                    # 秒
TH_INGEST_P95="${TH_INGEST_P95:-5.0}"                # 秒
TH_SUCCESS_RATE_MIN="${TH_SUCCESS_RATE_MIN:-0.95}"   # 处置成功率下限

METRICS="$(curl -sS -m 5 "${URL}")" || { echo "[monitor] /metrics 不可达：${URL}"; exit 2; }

metric_value() {
    # 简单的 Prom text 解析：取第一个匹配行的最后一列
    local name="$1"
    echo "${METRICS}" | awk -v k="^${name} " '$0 ~ k {print $NF; exit}'
}

rc=0
warn() { echo "[monitor][WARN] $*"; rc=1; }
ok()   { echo "[monitor][OK]   $*"; }

DB_WAIT="$(metric_value 'db_pool_waiting_queue' || echo 0)"
DB_WAIT="${DB_WAIT:-0}"
awk -v v="${DB_WAIT}" -v t="${TH_DB_WAIT}" 'BEGIN{exit !(v+0 > t+0)}' \
    && warn "db_pool_waiting_queue=${DB_WAIT} > ${TH_DB_WAIT}" \
    || ok "db_pool_waiting_queue=${DB_WAIT}"

# 处置成功率（15m 近似 = 最新 success_total / total_total）
SUCC="$(echo "${METRICS}" | awk '/^remediation_success_rate\{.*result="success"/ {s+=$NF} END{print s+0}')"
TOTAL="$(echo "${METRICS}" | awk '/^remediation_success_rate\{/ {s+=$NF} END{print s+0}')"
if awk -v t="${TOTAL}" 'BEGIN{exit !(t+0 > 0)}'; then
    RATE="$(awk -v s="${SUCC}" -v t="${TOTAL}" 'BEGIN{printf "%.4f", s/t}')"
    awk -v r="${RATE}" -v t="${TH_SUCCESS_RATE_MIN}" 'BEGIN{exit !(r+0 < t+0)}' \
        && warn "remediation_success_rate=${RATE} < ${TH_SUCCESS_RATE_MIN}" \
        || ok "remediation_success_rate=${RATE}"
fi

exit "${rc}"

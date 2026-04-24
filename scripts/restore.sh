#!/usr/bin/env bash
# 【部署Agent·部署与运维】从备份文件恢复 Postgres
# 用法：./restore.sh /data/backups/soar-YYYYMMDD-HHMMSS.sql.gz [--force]
set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "usage: $0 <backup.sql.gz> [--force]" >&2
    exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"
[ -f ".env" ] && { set -a; . ./.env; set +a; }

BACKUP_FILE="$1"
FORCE="${2:-}"
PG_CONTAINER="${PG_CONTAINER:-soar-db}"
PG_DB="${POSTGRES_DB:-soar}"
PG_USER="${POSTGRES_USER:-soar}"

[ -f "${BACKUP_FILE}" ] || { echo "备份文件不存在：${BACKUP_FILE}"; exit 1; }

# 校验 sha256
if [ -f "${BACKUP_FILE}.sha256" ]; then
    echo "[restore] 校验 SHA256"
    (cd "$(dirname "${BACKUP_FILE}")" && sha256sum -c "$(basename "${BACKUP_FILE}").sha256")
fi

if [ "${FORCE}" != "--force" ]; then
    echo "!!! 警告：此操作将 DROP 并重建数据库 ${PG_DB}，不可撤销。"
    read -r -p "确认恢复请输入 'YES': " CONFIRM
    [ "${CONFIRM}" = "YES" ] || { echo "已取消"; exit 0; }
fi

echo "[restore] 停止应用服务"
docker compose stop app syslog scheduler || true

echo "[restore] 重建 schema"
docker exec -i -e PGPASSWORD="${POSTGRES_PASSWORD:-}" "${PG_CONTAINER}" \
    psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE datname = '${PG_DB}' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS ${PG_DB};
CREATE DATABASE ${PG_DB} OWNER ${PG_USER};
SQL

echo "[restore] 导入 ${BACKUP_FILE}"
gunzip -c "${BACKUP_FILE}" | docker exec -i -e PGPASSWORD="${POSTGRES_PASSWORD:-}" "${PG_CONTAINER}" \
    psql -U "${PG_USER}" -d "${PG_DB}" -v ON_ERROR_STOP=1

echo "[restore] 恢复完成，重启服务"
docker compose up -d app syslog scheduler

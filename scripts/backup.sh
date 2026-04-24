#!/usr/bin/env bash
# 【部署Agent·部署与运维】PostgreSQL 备份脚本
# 用 pg_dump 导出 + gzip，按保留天数清理旧备份
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

[ -f ".env" ] && { set -a; . ./.env; set +a; }

BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
PG_CONTAINER="${PG_CONTAINER:-soar-db}"
PG_DB="${POSTGRES_DB:-soar}"
PG_USER="${POSTGRES_USER:-soar}"

TS="$(date +%Y%m%d-%H%M%S)"
OUT="${BACKUP_DIR}/${PG_DB}-${TS}.sql.gz"

mkdir -p "${BACKUP_DIR}"

echo "[backup] dumping ${PG_DB} -> ${OUT}"
docker exec -e PGPASSWORD="${POSTGRES_PASSWORD:-}" "${PG_CONTAINER}" \
    pg_dump -U "${PG_USER}" -d "${PG_DB}" --no-owner --no-privileges \
    | gzip -9 > "${OUT}.tmp"

mv "${OUT}.tmp" "${OUT}"

SIZE="$(du -h "${OUT}" | awk '{print $1}')"
echo "[backup] done, size=${SIZE}"

# 生成校验和
sha256sum "${OUT}" > "${OUT}.sha256"

echo "[backup] 清理 ${RETENTION_DAYS} 天以前的备份"
find "${BACKUP_DIR}" -maxdepth 1 -type f -name "${PG_DB}-*.sql.gz*" -mtime +"${RETENTION_DAYS}" -print -delete

echo "[backup] 当前保留："
ls -lh "${BACKUP_DIR}" | tail -n +2

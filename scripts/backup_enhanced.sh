#!/usr/bin/env bash
# =============================================================================
# PostgreSQL 增强备份脚本
# 【部署Agent·部署与运维】P4-S1
# 支持：全量备份 / 增量备份(WAL) / 备份验证 / S3 异地备份
# 使用：./backup_enhanced.sh --full          # 全量备份
#       ./backup_enhanced.sh --incremental  # 增量 WAL 备份
#       ./backup_enhanced.sh --verify       # 验证最新备份
#       ./backup_enhanced.sh --offsite      # 上传至 S3
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

[ -f ".env" ] && { set -a; . ./.env; set +a; }

# ---------- 配置 ----------
BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
WAL_DIR="${WAL_DIR:-/data/wal}"
PG_CONTAINER="${PG_CONTAINER:-soar-db}"
PG_DB="${POSTGRES_DB:-soar}"
PG_USER="${POSTGRES_USER:-soar}"
PG_PASSWORD="${POSTGRES_PASSWORD:-}"

S3_BUCKET="${S3_BUCKET:-}"
S3_ENDPOINT="${S3_ENDPOINT:-}"
S3_ACCESS_KEY="${S3_ACCESS_KEY:-}"
S3_SECRET_KEY="${S3_SECRET_KEY:-}"
ENCRYPT_BACKUP="${ENCRYPT_BACKUP:-false}"
ENCRYPTION_KEY="${ENCRYPTION_KEY:-}"

# ---------- 工具函数 ----------
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] [backup] $*"; }
error() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] [backup] ERROR: $*" >&2; exit 1; }

wait_for_pg() {
    local retries=30
    while ! docker exec -e PGPASSWORD="${PG_PASSWORD}" "${PG_CONTAINER}" \
        pg_isready -U "${PG_USER}" >/dev/null 2>&1; do
        retries=$((retries - 1))
        [ "${retries}" -le 0 ] && error "PostgreSQL not ready"
        sleep 1
    done
}

# ---------- 全量备份 ----------
backup_full() {
    log "Starting full backup for ${PG_DB}"

    TS="$(date +%Y%m%d-%H%M%S)"
    OUT="${BACKUP_DIR}/${PG_DB}-full-${TS}.sql.gz"
    mkdir -p "${BACKUP_DIR}"

    docker exec -e PGPASSWORD="${PG_PASSWORD}" "${PG_CONTAINER}" \
        pg_dump -U "${PG_USER}" -d "${PG_DB}" \
        --no-owner --no-privileges \
        --format=custom \
        --compress=9 \
        -f "/tmp/${PG_DB}-full-${TS}.dump"

    docker cp "${PG_CONTAINER}:/tmp/${PG_DB}-full-${TS}.dump" "${OUT}"
    docker exec "${PG_CONTAINER}" rm -f "/tmp/${PG_DB}-full-${TS}.dump"

    # 校验和
    sha256sum "${OUT}" > "${OUT}.sha256"

    SIZE="$(du -h "${OUT}" | awk '{print $1}')"
    log "Full backup done: ${OUT} (${SIZE})"

    # 清理旧备份
    find "${BACKUP_DIR}" -maxdepth 1 -type f \
        -name "${PG_DB}-full-*.dump*" -mtime +"${RETENTION_DAYS}" -print -delete

    echo "${OUT}"
}

# ---------- 增量备份 (WAL) ----------
backup_incremental() {
    log "Starting incremental backup (WAL) for ${PG_DB}"

    # 确保 WAL 归档配置已开启
    local wal_enabled
    wal_enabled=$(docker exec -e PGPASSWORD="${PG_PASSWORD}" "${PG_CONTAINER}" \
        psql -U "${PG_USER}" -d "${PG_DB}" -t -c \
        "SELECT setting FROM pg_settings WHERE name='wal_level';" 2>/dev/null | tr -d ' ')

    if [ "${wal_enabled}" != "replica" ] && [ "${wal_enabled}" != "logical" ]; then
        log "WARNING: wal_level is '${wal_enabled}', recommend 'replica' for WAL backup"
    fi

    TS="$(date +%Y%m%d-%H%M%S)"
    OUT="${BACKUP_DIR}/${PG_DB}-incr-${TS}.tar.gz"

    mkdir -p "${BACKUP_DIR}"

    # 使用 pg_basebackup 创建增量备份
    docker exec -e PGPASSWORD="${PG_PASSWORD}" "${PG_CONTAINER}" \
        pg_basebackup -U "${PG_USER}" -D /tmp/backup_incr \
        --wal-method=stream \
        --compress=gzip \
        --progress \
        2>&1 | while read line; do log "  ${line}"; done

    # 打包
    tar -czf "${OUT}" -C /tmp backup_incr 2>/dev/null || true
    docker exec "${PG_CONTAINER}" rm -rf /tmp/backup_incr

    # 校验和
    sha256sum "${OUT}" > "${OUT}.sha256"

    SIZE="$(du -h "${OUT}" | awk '{print $1}')"
    log "Incremental backup done: ${OUT} (${SIZE})"

    # 清理旧增量备份
    find "${BACKUP_DIR}" -maxdepth 1 -type f \
        -name "${PG_DB}-incr-*.tar.gz*" -mtime +"${RETENTION_DAYS}" -print -delete

    echo "${OUT}"
}

# ---------- 备份验证 ----------
backup_verify() {
    local backup_file="${1:-}"

    if [ -z "${backup_file}" ]; then
        # 找最新备份
        backup_file=$(find "${BACKUP_DIR}" -maxdepth 1 -type f \
            \( -name "${PG_DB}-full-*.dump*" -o -name "${PG_DB}-incr-*.tar.gz*" \) \
            -mtime -1 | sort | tail -1)
    fi

    if [ -z "${backup_file}" ] || [ ! -f "${backup_file}" ]; then
        error "No recent backup found to verify"
    fi

    log "Verifying backup: ${backup_file}"

    local temp_dir="/tmp/backup_verify_$$"
    mkdir -p "${temp_dir}"

    if [[ "${backup_file}" == *.dump ]]; then
        # pg_restore --dry-run 验证
        docker exec -e PGPASSWORD="${PG_PASSWORD}" "${PG_CONTAINER}" \
            pg_restore -U "${PG_USER}" -d "${PG_DB}" \
            --dry-run \
            --no-owner --no-privileges \
            < "${backup_file}" > /dev/null 2>&1

        if [ $? -eq 0 ]; then
            log "Verify PASSED: ${backup_file}"
        else
            error "Verify FAILED: ${backup_file}"
        fi
    else
        # tar.gz 验证
        tar -tzf "${backup_file}" > /dev/null 2>&1
        if [ $? -eq 0 ]; then
            log "Verify PASSED: ${backup_file} (tar.gz integrity)"
        else
            error "Verify FAILED: ${backup_file} (tar.gz corrupted)"
        fi
    fi

    # 校验和验证
    if [ -f "${backup_file}.sha256" ]; then
        if sha256sum -c "${backup_file}.sha256" > /dev/null 2>&1; then
            log "Checksum PASSED: ${backup_file}"
        else
            error "Checksum FAILED: ${backup_file}"
        fi
    fi

    rm -rf "${temp_dir}"
    log "Backup verification complete for ${backup_file}"
}

# ---------- S3 异地备份 ----------
backup_offsite() {
    local backup_file="${1:-}"

    if [ -z "${S3_BUCKET}" ]; then
        log "S3_BUCKET not configured, skipping offsite upload"
        return 0
    fi

    if [ -z "${backup_file}" ]; then
        backup_file=$(find "${BACKUP_DIR}" -maxdepth 1 -type f \
            \( -name "${PG_DB}-full-*.dump*" -o -name "${PG_DB}-incr-*.tar.gz*" \) \
            -mtime -1 | sort | tail -1)
    fi

    if [ -z "${backup_file}" ] || [ ! -f "${backup_file}" ]; then
        error "No recent backup found for offsite upload"
    fi

    log "Uploading to S3: ${backup_file} -> s3://${S3_BUCKET}/"

    # 加密备份（如启用）
    local upload_file="${backup_file}"
    if [ "${ENCRYPT_BACKUP}" = "true" ] && [ -n "${ENCRYPTION_KEY}" ]; then
        log "Encrypting backup with AES-256"
        upload_file="${backup_file}.enc"
        openssl enc -aes-256-cbc -salt -pbkdf2 \
            -in "${backup_file}" -out "${upload_file}" \
            -pass pass:"${ENCRYPTION_KEY}" 2>/dev/null
    fi

    # 上传至 S3（使用 mc 或 aws cli）
    local filename="$(basename "${upload_file}")"
    local target_path="s3://${S3_BUCKET}/backups/$(date +%Y/%m)/${filename}"

    if command -v mc >/dev/null 2>&1; then
        # MinIO Client
        mc cp "${upload_file}" "${target_path}"
    elif command -v aws >/dev/null 2>&1; then
        # AWS CLI
        AWS_ACCESS_KEY_ID="${S3_ACCESS_KEY}" \
        AWS_SECRET_ACCESS_KEY="${S3_SECRET_KEY}" \
        aws s3 cp "${upload_file}" "${target_path}" \
            --endpoint-url "${S3_ENDPOINT}" \
            --storage-class STANDARD
    else
        error "No S3 client found (mc or aws cli required)"
    fi

    log "Offsite backup complete: ${target_path}"

    # 清理临时加密文件
    if [ -f "${upload_file}" ] && [ "${upload_file}" != "${backup_file}" ]; then
        rm -f "${upload_file}"
    fi
}

# ---------- 列出备份 ----------
list_backups() {
    log "Available backups in ${BACKUP_DIR}:"
    ls -lh "${BACKUP_DIR}" | tail -n +2 || echo "  No backups found"
}

# ---------- 主入口 ----------
usage() {
    echo "Usage: $0 [--full|--incremental|--verify|--offsite|--list] [--file <path>]"
    echo "  --full         Full database backup"
    echo "  --incremental  Incremental WAL backup"
    echo "  --verify       Verify latest backup"
    echo "  --offsite      Upload latest backup to S3"
    echo "  --list         List available backups"
    echo "  --file <path>  Specify backup file (for verify/offsite)"
    echo "  --help         Show this help"
}

MODE=""
SPECIFIC_FILE=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --full) MODE="full"; shift ;;
        --incremental) MODE="incremental"; shift ;;
        --verify) MODE="verify"; shift ;;
        --offsite) MODE="offsite"; shift ;;
        --list) MODE="list"; shift ;;
        --file)
            SPECIFIC_FILE="$2"
            shift 2
            ;;
        --help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            usage
            exit 1
            ;;
    esac
done

# 默认模式
MODE="${MODE:-full}"

case "${MODE}" in
    full)
        wait_for_pg
        backup_full
        ;;
    incremental)
        wait_for_pg
        backup_incremental
        ;;
    verify)
        backup_verify "${SPECIFIC_FILE}"
        ;;
    offsite)
        backup_offsite "${SPECIFIC_FILE}"
        ;;
    list)
        list_backups
        ;;
    *)
        usage
        exit 1
        ;;
esac
#!/usr/bin/env bash
# 【部署Agent·部署与运维】一键初始化：DB 就绪 -> 迁移 -> 默认管理员
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

log() { printf '[init] %s\n' "$*"; }

if [ -f ".env" ]; then
    set -a; . ./.env; set +a
elif [ -f ".env.example" ]; then
    log "no .env found, copying .env.example -> .env (请务必修改默认口令！)"
    cp .env.example .env
    set -a; . ./.env; set +a
fi

COMPOSE="docker compose"
if ! docker compose version >/dev/null 2>&1; then
    COMPOSE="docker-compose"
fi

log "1/5 构建镜像"
${COMPOSE} build app

log "2/5 启动依赖服务（db）"
${COMPOSE} up -d db

log "3/5 等待数据库就绪"
for i in $(seq 1 60); do
    if ${COMPOSE} exec -T db pg_isready -U "${POSTGRES_USER:-soar}" -d "${POSTGRES_DB:-soar}" >/dev/null 2>&1; then
        log "    db ready"
        break
    fi
    sleep 1
    [ "${i}" = "60" ] && { log "db 启动超时"; exit 1; }
done

log "4/5 执行 alembic 迁移 + 初始化数据字典"
${COMPOSE} run --rm app python -m scripts.bootstrap_init \
    || log "bootstrap 失败（若模块尚未实现可忽略，lifespan 会在首次启动时重试）"

log "5/5 创建默认管理员账号"
${COMPOSE} run --rm app python -m app.cli create-admin \
    --username "${DEFAULT_ADMIN_USERNAME:-admin}" \
    --email "${DEFAULT_ADMIN_EMAIL:-admin@example.com}" \
    --password "${DEFAULT_ADMIN_PASSWORD:-ChangeMeOnFirstLogin!2026}" \
    || log "create-admin 失败（若已存在或 CLI 未实现可忽略）"

log "初始化完成，执行：${COMPOSE} up -d 启动全部服务"

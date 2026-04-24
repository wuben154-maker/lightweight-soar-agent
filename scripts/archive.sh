#!/usr/bin/env bash
# 【部署Agent·部署与运维】手动触发数据归档（与每日03:00 APScheduler 任务等价）
# 归档审计日志 -> /data/archives/{year}/{month}/audit_{date}.jsonl.gz
# 按保留策略清理过期数据
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

docker compose exec -T app python -m scripts.archive_tasks --run-once "$@"

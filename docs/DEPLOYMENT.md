# SOAR Agent V1 部署与运维手册

> 【部署Agent·部署与运维】  
> 本文档面向运维工程师，描述从裸机到生产运行的完整部署、验证、备份、归档、升级与故障排除流程。

## 1. 目标与前置要求

### 1.1 硬件与系统

| 项目 | 最低 | 推荐 |
|---|---|---|
| CPU | 4 核 | 8 核 |
| 内存 | 8 GB | 16 GB |
| 磁盘 | 100 GB | 500 GB（含归档） |
| OS | Ubuntu 20.04+ / CentOS 8+ / Debian 11+ | Ubuntu 22.04 LTS |
| Docker | 20.10+ | 24.0+ |
| Docker Compose | 2.0+ | 2.20+ |

### 1.2 网络端口

| 端口 | 协议 | 用途 | 开放范围 |
|---|---|---|---|
| 80/443 | TCP | Web UI / API（经 Nginx） | 对业务网 |
| 8000 | TCP | 应用直连（调试用） | 仅内网 |
| 514 | UDP | Syslog 采集 | 设备/日志源 |
| 6514 | TCP | Syslog-over-TLS | 设备/日志源 |
| 5432 | TCP | PostgreSQL | 仅本机 |
| 6379 | TCP | Redis | 仅本机 |

## 2. 一键部署

```bash
git clone <repo> soar-agent && cd soar-agent
cp .env.example .env
# 必须修改：POSTGRES_PASSWORD / JWT_SECRET_KEY / DEFAULT_ADMIN_PASSWORD
openssl rand -hex 32                # 用作 JWT_SECRET_KEY
vim .env

# 一键初始化（构建镜像、拉起 db/redis、迁移、创建管理员）
make init

# 启动全部服务
make up
make ps
```

启动成功判据：
- `make health` 返回 `{"status":"ok",...}`
- `make ready` 返回 `{"status":"ready",...}`，子检查均 `ok`

预期启动时间 < 30 秒（镜像已构建的情况下）。

## 3. 核心组件与职责

| 服务 | 容器名 | 说明 |
|---|---|---|
| app | soar-app | FastAPI 应用：REST API / Web UI / 健康检查 / 指标 / APScheduler（归档·分区·指标·回滚） |
| syslog | soar-syslog | Syslog UDP/TCP 采集进程 |
| db | soar-db | PostgreSQL 14（持久化卷 `pgdata`） |
| nginx | soar-nginx | （可选）HTTPS 终止与反代。用 `--profile with-nginx` 启用 |

> 基线限定三大核心服务 `app + db + syslog`；归档与定时任务嵌入 app 生命周期，避免独立 scheduler 容器。
> Redis 作为可选加速器：当前未启用，若未来需要分布式限流或缓存可追加。

## 4. 健康检查

| 接口 | 说明 | 合格标准 |
|---|---|---|
| `GET /health` | 存活检查 | 200 且 `status=ok`，响应 <100 ms |
| `GET /ready` | 就绪检查 | 200 且 `checks.database/rule_engine/disk` 全部 `ok`；任一失败返回 503 |
| `GET /metrics` | Prometheus 指标 | text/plain；仅允许内网访问 |

外部探活示例（Prometheus blackbox / K8s probes）：
```yaml
livenessProbe:
  httpGet: { path: /health, port: 8000 }
  periodSeconds: 30
readinessProbe:
  httpGet: { path: /ready, port: 8000 }
  initialDelaySeconds: 10
  periodSeconds: 15
```

## 5. 数据保留与归档

| 数据类型 | 保留策略 | 动作 |
|---|---|---|
| 原始告警 `raw_alerts` | 30 天 | 直接删除 |
| 归一化告警 `normalized_alerts` | 30 天 | 直接删除 |
| 安全事件 `security_events` | 90 天 | 直接删除 |
| 审计日志 `audit_log` | 1 年 | 归档至 `/data/archives/{YYYY}/{MM}/audit_{YYYYMMDD}.jsonl.gz`，压缩率 ≥70% |

调度：`scheduler` 服务内 APScheduler

| 任务 | 默认 Cron | 环境变量 |
|---|---|---|
| 规则指标计算 | `0 2 * * *` | `SCHEDULE_RULE_METRICS` |
| 分区维护（预创建下月分区） | `15 2 * * *` | `SCHEDULE_PARTITION_MAINTENANCE` |
| 数据归档 | `0 3 * * *` | `SCHEDULE_DATA_ARCHIVE` |
| 自动回滚检查 | `*/5 * * * *` | `SCHEDULE_AUTO_ROLLBACK_CHECK` |

调度器嵌入 app 进程（`ENABLE_SCHEDULER=true`），通过 FastAPI lifespan 启停，无需独立容器。

手动触发：
```bash
make archive                             # 调 scripts/archive.sh -> archive_tasks --run-once
docker compose exec scheduler python -m scripts.archive_tasks --rule-metrics
```

## 6. 备份与恢复

### 6.1 日常备份（每日建议）
```bash
# cron: 0 1 * * *  cd /opt/soar-agent && bash scripts/backup.sh
make backup
```

特性：
- `pg_dump | gzip -9` 产出 `soar-YYYYMMDD-HHMMSS.sql.gz` 与同名 `.sha256`
- 默认保留 14 天（`BACKUP_RETENTION_DAYS`）
- 输出目录 `${BACKUP_DIR}`，默认挂载在命名卷 `data`

### 6.2 灾难恢复
```bash
# 1) 检查备份完整性
sha256sum -c /data/backups/soar-YYYYMMDD-HHMMSS.sql.gz.sha256

# 2) 恢复（脚本会提示确认，DROP/CREATE DB 后恢复）
make restore FILE=/data/backups/soar-20260420-010001.sql.gz
```

数据库重启数据不丢失依赖于命名卷 `pgdata`，切勿用 `docker compose down -v` 否则卷会被删除。

## 7. 监控与日志

### 7.1 指标
Prometheus 拉取 `app:8000/metrics`，关键指标：
- `alert_ingestion_latency_seconds{source,device_type}`
- `noise_reduction_duration_seconds{rule_type}`
- `remediation_success_rate{action_type,executor,result}`
- `db_pool_active_connections` / `db_pool_waiting_queue`
- `alerts_processed_total{status}`
- `http_request_duration_seconds{method,endpoint,status_code}`

预置 Grafana 面板位于 `deploy/grafana/dashboard.json`，导入即可。

### 7.2 日志
- 生产：JSON 格式，输出到 stdout，由 Docker 日志驱动收集；字段含 `trace_id / span_id / user_id / alert_id / duration_ms / error / extra`。
- 开发：同时写 `/var/log/soar-agent/app.log`，每日轮转保留 7 天。
- 补充脚本 `scripts/log_rotate.sh` 用于宿主机落盘场景。

### 7.3 运行时巡检
`scripts/monitor.sh` 定期抓取 `/metrics` 并与阈值比较：
```bash
*/5 * * * * cd /opt/soar-agent && bash scripts/monitor.sh >> /var/log/soar-agent/monitor.log 2>&1
```

## 8. 升级与回滚

### 8.1 滚动升级
```bash
git pull                              # 获取新版本
docker compose build app              # 构建新镜像
docker compose up -d app syslog
make health && make ready             # 验证
```
应用启动时自动执行 `alembic upgrade head`，无需人工干预。

### 8.2 回滚
```bash
git checkout <previous-tag>
docker compose build app
docker compose up -d app
# 如涉及不兼容的数据库迁移：
docker compose exec app alembic downgrade <rev>
```

## 9. 故障排除

| 现象 | 排查步骤 |
|---|---|
| `/ready` 返回 503，`database` fail | `docker compose logs db`；检查 `pgdata` 卷权限与密码；`pg_isready` |
| `/ready` 返回 503，`disk` fail | `df -h`；清理 `/data/archives` 旧归档或扩容卷 |
| 告警采集无数据 | `docker compose logs syslog`；宿主 `514/udp` 是否被占用；防火墙 |
| 处置成功率骤降 | 查 Grafana `remediation_success_rate` 面板，按 `action_type/executor` 拆分；查审计日志 |
| 容器频繁重启 | `docker compose ps`；`docker inspect --format '{{json .State.Health}}' soar-app` |

## 10. 安全基线

- `.env` 必须包含强口令的 `POSTGRES_PASSWORD` 与 `JWT_SECRET_KEY`，且禁止入库。
- 生产启用 Nginx 配置 (`--profile with-nginx`) 终止 TLS，HSTS、登录限流、/metrics 仅限内网。
- 容器以非 root 用户 `soar (uid 1000)` 运行。
- PostgreSQL、Redis 仅监听 127.0.0.1。
- 定期旋转 `JWT_SECRET_KEY`；旋转后所有已签发 Token 立即失效。

## 11. CI/门禁流水线

`.github/workflows/ci.yml` 定义四个 job，任一红灯即禁止合入：

| Job | 内容 |
|---|---|
| `lint-type-test` | black(line=100) / isort / flake8 / mypy / pytest --cov --cov-fail-under=80 |
| `alembic-roundtrip` | `alembic upgrade head` 后 `downgrade base` 再 `upgrade head`，保证迁移可逆 |
| `security-scan` | bandit 源码扫描 + safety 依赖漏洞扫描 |
| `docker-build` | Buildx 构建镜像并检查 <500MB 预算 |

本地对齐：`pip install -r requirements-dev.txt` 后执行 `black . && isort . && flake8 && mypy app core && pytest --cov`。

## 12. 目录速查

```
/
├── Dockerfile                # 多阶段构建，最终镜像 <500MB
├── docker-compose.yml        # 生产编排
├── docker-compose.dev.yml    # 开发覆盖
├── .env.example              # 环境变量模板
├── Makefile                  # 常用运维命令
├── deploy/
│   ├── entrypoint.sh         # 容器入口
│   ├── postgres/init.sql     # DB 初始化
│   ├── nginx/nginx.conf      # 反代 + HTTPS
│   ├── prometheus/           # Prometheus 配置
│   └── grafana/              # 预置面板
├── scripts/
│   ├── init.sh               # 一键初始化
│   ├── health_check.sh       # 健康检查
│   ├── backup.sh             # 备份
│   ├── restore.sh            # 恢复
│   ├── archive.sh            # 手动归档
│   ├── log_rotate.sh         # 日志轮转
│   ├── monitor.sh            # 指标巡检
│   └── archive_tasks.py      # APScheduler 入口
└── app/
    ├── api/health.py         # /health /ready
    └── observability/        # metrics.py / logging.py
```

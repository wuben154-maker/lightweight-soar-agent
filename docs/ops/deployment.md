# 部署与运维文档

【部署Agent·部署与运维】

## 一键部署

### 前置要求

- Docker Engine ≥ 20.10
- Docker Compose ≥ 2.0
- CPU 4核 / 内存 8GB / 磁盘 100GB（最低）
- Linux（Ubuntu 20.04+ / CentOS 8+ / Debian 11+）或 Windows + WSL2

### 快速启动

```bash
# 1. 克隆仓库
git clone <repo-url> lightweight-soar-agent
cd lightweight-soar-agent

# 2. 准备环境变量
cp .env.example .env

# 编辑.env，至少设置以下变量：
#   POSTGRES_PASSWORD=<strong-password>
#   JWT_SECRET_KEY=$(openssl rand -hex 32)

# 3. 一键启动
docker compose up -d

# 4. 验证服务
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl http://localhost:8000/metrics

# 5. 访问Web UI
# http://<服务器IP>:8000/
# 默认账号：admin
# 初始密码：见容器日志或 /data/initial_password.txt
```

---

## 服务架构

docker-compose启动以下服务：

| 服务 | 容器名 | 端口 | 说明 |
|------|--------|------|------|
| db | soar-db | 5432 | PostgreSQL 14数据库 |
| app | soar-app | 8000 | FastAPI应用（含APScheduler） |
| syslog | soar-syslog | 514/udp, 6514/tcp | Syslog采集服务 |
| nginx | soar-nginx | 80, 443 | 反向代理（可选，profile: with-nginx） |

---

## 健康检查

### /health - 存活检查

快速响应（<100ms），不依赖外部资源。

```bash
curl http://localhost:8000/health
```

响应示例：
```json
{
  "status": "ok",
  "timestamp": "2026-04-24T10:00:00.000Z",
  "version": "v1",
  "uptime_seconds": 123.456
}
```

### /ready - 就绪检查

校验数据库连接、规则引擎、磁盘空间。任一子检查失败返回503。

```bash
curl http://localhost:8000/ready
```

响应示例：
```json
{
  "status": "ready",
  "timestamp": "2026-04-24T10:00:00.000Z",
  "checks": {
    "database": {"ok": true, "message": "ok", "duration_ms": 5.2},
    "rule_engine": {"ok": true, "message": "ok", "duration_ms": 2.1},
    "disk": {"ok": true, "message": "free=50GB ratio=50.00% path=/data", "duration_ms": 0.8}
  }
}
```

### /metrics - Prometheus指标

```bash
curl http://localhost:8000/metrics
```

---

## 数据持久化

### 卷挂载

- `pgdata`：PostgreSQL数据目录
- `data`：应用数据（归档、备份、日志）

### 数据归档

自动归档任务（每日03:00）：
- 审计日志：保留1年，归档到 `/data/archives/{year}/{month}/audit_{date}.jsonl.gz`
- 原始告警：保留30天后删除
- 归一化告警：保留30天后删除
- 安全事件：保留90天后删除

手动触发归档：
```bash
bash scripts/archive.sh
# 或
make archive
```

### 数据库备份

手动备份：
```bash
bash scripts/backup.sh
# 或
make backup
```

备份文件：`/data/backups/{db}-{timestamp}.sql.gz`

恢复备份：
```bash
bash scripts/restore.sh /data/backups/soar-20260424-120000.sql.gz
# 或
make restore FILE=/data/backups/soar-20260424-120000.sql.gz
```

---

## 运维脚本

所有脚本位于 `scripts/` 目录：

| 脚本 | 功能 |
|------|------|
| `health_check.sh` | 健康检查（/health + /ready） |
| `backup.sh` | PostgreSQL备份 |
| `restore.sh` | 从备份恢复 |
| `archive.sh` | 手动触发数据归档 |
| `archive_tasks.py` | APScheduler归档任务（嵌入app） |
| `monitor.sh` | 监控脚本（CPU/内存/磁盘/服务状态） |

---

## Makefile快捷命令

```bash
make help              # 显示所有命令
make build             # 构建镜像
make up                # 启动服务
make down              # 停止服务
make restart           # 重启app/syslog
make logs              # 查看日志（svc=app）
make ps                # 服务状态
make health            # 调用/health
make ready             # 调用/ready
make metrics           # 打印/metrics前50行
make backup            # 数据库备份
make archive           # 立即归档
make shell             # 进入app容器bash

# M2-S1部署测试
make test-alembic      # R2: Alembic迁移测试
make test-docker-perf  # R4: Docker性能测试
make test-compose-startup  # P2-I2: 启动验证
make test-m2s1         # 运行所有M2-S1测试
```

---

## Docker镜像优化

### 镜像大小

目标：<500MB

优化措施：
- 多阶段构建（builder + runtime）
- python:3.10-slim基础镜像
- 清理apt缓存
- 仅复制必要文件

验证：
```bash
docker images soar-agent:v1
```

### 启动时间

目标：<30s（从容器启动到/health返回200）

优化措施：
- 非root用户运行
- tini作为init进程
- 延迟加载非关键模块
- 数据库连接池预热

验证：
```bash
bash scripts/test_docker_performance.sh
```

---

## 故障排查

### 服务无法启动

```bash
# 查看服务状态
docker compose ps

# 查看日志
docker compose logs app
docker compose logs db

# 检查配置
cat .env | grep -v "^#" | grep -v "^$"
```

### 数据库连接失败

```bash
# 检查PostgreSQL健康状态
docker compose exec db pg_isready -U soar -d soar

# 测试连接
docker compose exec db psql -U soar -d soar -c "SELECT version();"

# 检查网络
docker compose exec app ping -c 3 db
```

### /ready返回503

```bash
# 查看详细检查结果
curl -sS http://localhost:8000/ready | jq .

# 常见原因：
# - database.ok=false：数据库未就绪
# - rule_engine.ok=false：规则引擎未加载
# - disk.ok=false：磁盘空间不足（<10%）
```

---

## M2-S1验收测试

### R2: Alembic迁移测试

```bash
make test-alembic
# 查看日志：docs/milestones/P2-alembic-real-run.log
```

### R4: Docker性能测试

```bash
make test-docker-perf
# 查看日志：
#   docs/milestones/R4-docker-build.log
#   docs/milestones/R4-docker-startup.log
```

### P2-I2: 启动验证

```bash
make test-compose-startup
# 查看日志：docs/milestones/P2-I2-docker-compose-startup.log
```

### 一键运行所有测试

```bash
make test-m2s1
```

---

**责任Agent**：部署与运维Agent  
**最后更新**：2026-04-24  
**M2-S1硬截止**：2026-05-08

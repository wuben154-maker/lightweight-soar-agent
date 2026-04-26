# SOAR Agent V1 部署手册

> 本手册适用于 Linux 服务器环境，使用 Docker Compose 进行单实例部署。

## 目录

1. [环境要求](#环境要求)
2. [快速部署](#快速部署)
3. [详细配置](#详细配置)
4. [服务管理](#服务管理)
5. [健康检查](#健康检查)
6. [数据备份](#数据备份)
7. [监控配置](#监控配置)
8. [升级与回滚](#升级与回滚)
9. [故障排查](#故障排查)

---

## 环境要求

### 硬件规格

| 组件 | 最低配置 | 推荐配置 |
|------|----------|----------|
| CPU | 2核 | 4核+ |
| 内存 | 4GB | 8GB+ |
| 磁盘 | 50GB SSD | 100GB+ SSD |
| 网络 | 100Mbps | 1Gbps |

### 软件依赖

- **操作系统**：Ubuntu 20.04+ / Debian 11+ / CentOS 8+
- **Docker**：20.10+
- **Docker Compose**：2.0+
- **Git**：2.30+

### 端口要求

| 端口 | 服务 | 说明 |
|------|------|------|
| 8000 | SOAR API | Web UI 和 API 访问 |
| 5432 | PostgreSQL | 数据库（仅本地访问） |
| 6379 | Redis | 缓存（仅本地访问） |
| 514 | Syslog UDP | 日志采集 |
| 6514 | Syslog TCP | 日志采集 |

---

## 快速部署

### 1. 下载源码

```bash
git clone https://github.com/example/soar.git
cd soar
```

### 2. 配置环境变量

```bash
cp .env.example .env
vim .env  # 编辑关键配置
```

**必须配置项**：

```env
# 数据库密码（必须修改）
POSTGRES_PASSWORD=YourSecurePassword123!

# JWT密钥（必须修改，最少32字节）
JWT_SECRET_KEY=your-super-secret-key-at-least-32-bytes-long

# 管理员默认密码（首次登录后请修改）
DEFAULT_ADMIN_PASSWORD=ChangeMeOnFirstLogin!2026
```

### 3. 一键部署

```bash
# 构建镜像并启动所有服务
docker compose up -d --build

# 查看服务状态
docker compose ps

# 查看日志
docker compose logs -f app
```

### 4. 验证部署

```bash
# 健康检查
curl http://localhost:8000/health

# 访问 Web UI
open http://localhost:8000

# 登录凭证
# 用户名: admin
# 密码: ChangeMeOnFirstLogin!2026  （请首次登录后立即修改）
```

---

## 详细配置

### 环境变量说明

#### 数据库配置

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `POSTGRES_DB` | `soar` | 数据库名 |
| `POSTGRES_USER` | `soar` | 数据库用户 |
| `POSTGRES_PASSWORD` | - | **必须设置** 数据库密码 |
| `DATABASE_URL` | 自动构建 | 数据库连接字符串 |

#### 应用配置

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `APP_ENV` | `production` | 运行环境 |
| `APP_PORT` | `8000` | API 服务端口 |
| `JWT_SECRET_KEY` | - | **必须设置** JWT签名密钥 |
| `ENABLE_SCHEDULER` | `true` | 是否启用定时任务 |

#### 保留策略

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `RETENTION_RAW_ALERTS_DAYS` | `30` | 原始告警保留天数 |
| `RETENTION_NORMALIZED_ALERTS_DAYS` | `30` | 归一化告警保留天数 |
| `RETENTION_SECURITY_INCIDENTS_DAYS` | `90` | 安全事件保留天数 |
| `RETENTION_AUDIT_LOG_DAYS` | `365` | 审计日志保留天数 |

#### Syslog 配置

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `SYSLOG_UDP_PORT` | `514` | Syslog UDP 端口 |
| `SYSLOG_TCP_PORT` | `6514` | Syslog TCP 端口 |

### 数据目录

生产环境建议将数据目录挂载到宿主机的独立磁盘或 NFS 存储。

---

## 服务管理

### 启动/停止/重启

```bash
# 启动所有服务
docker compose up -d

# 停止所有服务
docker compose down

# 重启所有服务
docker compose restart

# 重启特定服务
docker compose restart app
```

### 查看日志

```bash
# 实时查看所有日志
docker compose logs -f

# 查看特定服务日志
docker compose logs -f app
docker compose logs -f db
docker compose logs -f syslog

# 查看最近 100 行日志
docker compose logs --tail=100 app
```

### 进入容器

```bash
# 进入应用容器
docker compose exec app bash

# 进入数据库容器
docker compose exec db psql -U soar -d soar
```

### 初始化管理员

```bash
# 手动创建管理员账户
docker compose exec app python -m scripts.init_admin \
    --username admin \
    --email admin@example.com \
    --password "YourSecurePassword123!"
```

---

## 健康检查

### 端点说明

| 端点 | 方法 | 说明 |
|------|------|------|
| `/health` | GET | 服务存活检查 |
| `/ready` | GET | 服务就绪检查（含 DB 连接） |
| `/metrics` | GET | Prometheus 指标 |

### 验证检查

```bash
# 服务存活
curl http://localhost:8000/health

# 服务就绪（含依赖检查）
curl http://localhost:8000/ready

# Prometheus 指标
curl http://localhost:8000/metrics | head -50

# 使用健康检查脚本
docker compose exec app /usr/local/bin/health_check.sh
```

---

## 数据备份

### 自动备份

定时任务每日凌晨执行自动备份。

```bash
# 手动触发备份
docker compose exec app /usr/local/bin/backup.sh

# 查看备份文件
ls -la /data/backups/
```

### 备份策略建议

| 数据类型 | 备份频率 | 保留策略 | 存储位置 |
|----------|----------|----------|----------|
| 数据库全量 | 每日 | 7天 | 本地 + 远程 |
| 配置文件 | 每次变更 | 30天 | Git/配置管理 |
| 审计日志 | 实时同步 | 1年 | 对象存储 |

---

## 监控配置

### Prometheus（可选）

启动 Prometheus 监控栈：

```bash
# 启动包含监控的完整栈
docker compose --profile with-monitoring up -d

# 访问 Prometheus
open http://localhost:9090
```

### Grafana（可选）

```bash
# 访问 Grafana
open http://localhost:3000

# 登录凭证
# 用户名: admin
# 密码: admin（首次登录后请修改）
```

Grafana Dashboard 导入：
1. 点击左侧菜单 → Dashboards → Import
2. 上传 `deploy/grafana/dashboard.json`
3. 选择 Prometheus 数据源
4. 点击 Import

---

## 升级与回滚

### 版本升级

```bash
# 1. 拉取新版本代码
git pull origin main

# 2. 重新构建镜像
docker compose build app

# 3. 滚动更新
docker compose up -d --build

# 4. 验证服务
curl http://localhost:8000/health
```

### 数据库迁移

```bash
# 查看当前版本
docker compose exec app alembic current

# 执行数据库迁移
docker compose exec app alembic upgrade head
```

---

## 故障排查

### 服务无法启动

```bash
# 1. 查看应用日志
docker compose logs app

# 2. 检查端口占用
netstat -tlnp | grep 8000

# 3. 检查配置
docker compose exec app env | grep -E "DATABASE_URL|JWT_SECRET"
```

### 数据库连接问题

```bash
# 1. 检查数据库容器状态
docker compose ps db

# 2. 测试数据库连接
docker compose exec db pg_isready -U soar
```

### 分区表问题

```bash
# 1. 查看当前分区状态
docker compose exec app python -m scripts.partition --status

# 2. 手动创建缺失分区
docker compose exec app python -m scripts.partition --create 2026 05

# 3. 预创建下月分区
docker compose exec app python -m scripts.partition --create-next-month
```

---

## 安全加固建议

### 生产环境必做

1. **修改所有默认密码**
2. **限制数据库端口访问** - 仅本地访问
3. **配置 HTTPS** - 使用 Nginx 反向代理
4. **启用防火墙**
5. **定期更新镜像**

---

*最后更新：2026-04-25*

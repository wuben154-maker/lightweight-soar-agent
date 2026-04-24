# 轻量化 SOAR + 安全告警降噪 Agent V1

面向中小企业的私有化单实例安全运营辅助工具，提供 `告警采集 → 归一化 → 智能降噪 → 事件关联 → 自动化处置 → 可视化展示 → 审计留痕` 的完整闭环。

---

## 快速开始

```bash
# 1. 克隆仓库并进入目录
git clone <repo-url> lightweight-soar-agent
cd lightweight-soar-agent

# 2. 复制环境变量模板并按需修改
cp .env.example .env
# 至少设置：POSTGRES_PASSWORD、JWT_SECRET_KEY（≥32 字节）

# 3. 一键启动
docker compose up -d

# 4. 查看启动状态
docker compose ps
curl http://localhost:8000/health

# 5. 浏览器访问
#    http://<服务器IP>:8000/   默认账号 admin，初始密码见 /data/initial_password.txt
```

启动后包含服务：`soar-app`（API）、`soar-syslog`（Syslog 采集）、`soar-scheduler`（调度）、`soar-db`（PostgreSQL）、`soar-redis`。

---

## 功能特性

- **多源采集**：Webhook / Syslog（RFC 3164/5424 + CEF），内置 MDE、FortiGate、Windows Event 适配器。
- **标准归一化**：统一字段模型，支持扩展 `BaseAdapter`。
- **智能降噪**：白名单、去重、时间窗聚合、噪声抑制、严重级重算；内置 20+ 基线规则，可热更新。
- **事件关联**：`correlation_key` + 攻击链模式识别（侦察 → 利用 → 提权 → 横移 → 外传）。
- **自动化处置**：防火墙封禁 / EDR 主机处置 / 通知 / Webhook；支持影响范围检查与自动回滚。
- **审批流**：中高危人工审批，支持批量审批、审批模板、自动降级。
- **试运行模式**：默认启用，规则验证完成再切换生产模式。
- **Web UI**：看板 / 告警 / 事件 / 审批 / 审计 / 连接器 / 规则调试。
- **审计合规**：append-only 审计日志（触发器保护），支持 CSV / JSON 导出，保留 1 年。
- **可观测性**：Prometheus 指标（`/metrics`）、结构化 JSON 日志、`trace_id` 全链路追踪。
- **单实例部署**：不依赖外部 LLM、消息队列、微服务；Docker Compose 一键起。

---

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端 | Python 3.10+、FastAPI ≥0.100、SQLAlchemy 2.0 (async)、Pydantic v2、APScheduler |
| 数据库 | PostgreSQL 14（按月分区） |
| 缓存 | Redis 7 |
| 前端 | Vue.js 3 + Element Plus（静态文件服务） |
| 部署 | Docker Compose ≥2.0 |
| 观测性 | Prometheus、结构化 JSON 日志、可对接 Grafana / ELK / Loki |
| 迁移 | Alembic |

---

## 文档导航

| 类型 | 文档 |
|------|------|
| 需求规格 | [docs/01-需求规格说明书SRS.md](docs/01-需求规格说明书SRS.md) |
| 团队协作 | [docs/00-团队共享上下文.md](docs/00-团队共享上下文.md) |
| 工程规范 | [docs/02-驾驭工程强制规范.md](docs/02-驾驭工程强制规范.md) |
| 任务与里程碑 | [docs/03-项目实施任务拆解与里程碑计划.md](docs/03-项目实施任务拆解与里程碑计划.md) |
| 架构概览 | [docs/arch/01-架构设计文档.md](docs/arch/01-架构设计文档.md) |
| 设计：系统架构 | [docs/design/01-系统架构设计.md](docs/design/01-系统架构设计.md) |
| 设计：数据库 | [docs/design/02-数据库设计.md](docs/design/02-数据库设计.md) |
| 设计：接口契约 | [docs/design/03-接口契约规范.md](docs/design/03-接口契约规范.md) |
| API 参考 | [docs/api/API参考手册.md](docs/api/API参考手册.md) |
| 用户手册 | [docs/user/用户手册.md](docs/user/用户手册.md) |
| 开发文档 | [docs/dev/开发文档.md](docs/dev/开发文档.md) |
| 问题排查 | [docs/ops/问题排查手册.md](docs/ops/问题排查手册.md) |

在线 API 文档（服务启动后）：
- Swagger UI：`http://<host>:8000/docs`
- ReDoc：`http://<host>:8000/redoc`
- OpenAPI JSON：`http://<host>:8000/openapi.json`

---

## 目录结构

```
lightweight-soar-agent/
├── app/                  # FastAPI 业务层（ingest/normalize/denoise/incident/response/audit/api）
├── core/                 # 核心层（config/db/models/schemas/auth/log/metrics/middleware/security）
├── connectors/           # 采集适配器（webhook/syslog/vendor adapters）
├── executors/            # 处置执行器（firewall/edr/notification/webhook）
├── web/                  # Vue.js 3 前端
├── deploy/               # 部署配置（init.sql / nginx / postgres / healthcheck）
├── scripts/              # 运维脚本
├── tests/                # 测试用例
├── docs/                 # 项目文档（按类型分目录）
├── docker-compose.yml    # 生产编排
├── docker-compose.dev.yml# 本地开发依赖（db + redis）
├── Dockerfile
└── pyproject.toml
```

---

## 部署环境要求

- CPU 4 核 / 内存 8GB / 磁盘 100GB（最低）
- Linux（Ubuntu 20.04+ / CentOS 8+ / Debian 11+）
- Docker Engine ≥ 20.10、Docker Compose ≥ 2.0

---

## 许可证

本项目采用 MIT License。详见 `LICENSE`（待补）。

---

## 贡献

欢迎通过 Issue / PR 参与贡献。提交代码前请阅读 [开发文档](docs/dev/开发文档.md) 中的代码规范与测试要求。

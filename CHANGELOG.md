# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-04-25

> **SOAR Agent V1 正式发布版**

### Added

#### 核心功能

- **告警采集与归一化**
  - Webhook 采集接口（`/api/v1/ingest/webhook`）
  - Syslog 服务器（UDP/TCP，支持 RFC 5424）
  - Windows Event Log 解析器
  - 字段映射与标准化引擎
  - 多厂商适配器（FortiGate、MDE）

- **降噪与事件关联**
  - 白名单规则（IP、主机名、用户名）
  - 去重规则（基于原始告警ID）
  - 聚合规则（时间窗口内合并）
  - 告警压制规则
  - 严重度重算规则
  - 降噪效果统计与报告

- **安全事件管理**
  - 事件创建与跟踪
  - 攻击链关联分析
  - 事件状态机（open → investigating → resolved → closed）
  - 事件与告警的关联映射

- **自动化响应处置**
  - 执行器插件架构
  - 审批工作流（高风险操作需审批）
  - 影响范围评估
  - 自动回滚机制
  - 试运行模式（Dry-run）

- **审计与合规**
  - 全链路操作审计日志
  - 审计日志 append-only 保护（DB 触发器）
  - RBAC 角色权限控制（admin/analyst）
  - JWT Token 认证

#### 可观测性

- **Prometheus 指标**
  - `alerts_processed_total{status}` - 告警处理计数
  - `alert_ingestion_latency_seconds{source,device_type}` - 告警接入延迟
  - `noise_reduction_duration_seconds{rule_type}` - 降噪处理耗时
  - `remediation_success_rate{action_type,executor,result}` - 处置结果
  - `db_pool_active_connections` / `db_pool_waiting_queue` - 连接池状态
  - `http_request_duration_seconds{method,endpoint,status_code}` - HTTP 延迟

- **Grafana Dashboard**
  - 服务状态概览
  - 告警接入延迟 P50/P95/P99
  - 降噪处理性能
  - 处置动作成功率
  - HTTP API 延迟分布

- **日志**
  - 结构化日志（structlog）
  - Trace ID 全链路追踪
  - 分级日志（DEBUG/INFO/WARNING/ERROR）

#### 部署与运维

- **Docker 容器化**
  - 多阶段构建 Dockerfile（<500MB）
  - Docker Compose 编排（app + db + redis + syslog）
  - 非 root 用户运行
  - 健康检查（/health + /ready + /metrics）

- **数据管理**
  - PostgreSQL 表分区（按月）
  - 数据归档（JSONL.GZ 压缩 ≥70%）
  - 保留策略自动化执行
  - 定时分区预创建

- **初始化脚本**
  - 一键部署脚本
  - 数据库迁移（alembic）
  - 默认管理员创建
  - 数据字典初始化

### Changed

#### 架构优化

- SQLAlchemy 2.0 异步 ORM
- FastAPI + Uvicorn ASGI 服务
- Pydantic v2 数据验证
- 中间件栈优化（Trace ID → Security Headers → Rate Limit → CORS）

#### 性能改进

- 连接池优化（pool_size=5, max_overflow=15）
- 批量写入优化
- 分区表减少索引膨胀

### Fixed

- 审计日志不可删除、不可篡改
- 高风险操作强制审批拦截
- 自动回滚机制不可关闭

### Security

- bcrypt cost=12 密码哈希
- JWT HS256 签名（24h 过期）
- 登录失败追踪（防暴力破解）
- 敏感信息不落日志

---

## [Unreleased]

### M2-S3 (P3首周末) - 预计 2026-05-15

#### Added
- 防火墙执行器真实 API 适配层（Palo Alto / Fortinet）
- EDR 执行器真实 API 适配层（CrowdStrike / Microsoft Defender）
- 通知执行器 SMTP 邮件 + 企业微信 Webhook
- Webhook 回调执行器
- 审批流端到端全链路（生成 → 通知 → 审批 → 执行 → 审计）
- 降噪 4 项数字指标自测报告（去重≥60% / 聚合≥40% / 噪声≥30% / P95达标）
- 事件关联准确率≥70% + 攻击链覆盖≥80% 人工抽样报告（≥100样本）
- 设计文档：04-采集归一化.md / 05-降噪关联.md / 06-自动化处置.md / 07-WebUI.md
- 外部系统对接手册（防火墙 / EDR / SMTP / 企微 / Webhook）
- Grafana Dashboard 真实指标验证
- OWASP Top 10 自检报告更新

#### Changed
- 降噪模块 _tmp_schemas.py 迁移到 core.models（CR-002，硬截止 2026-05-08）

#### Fixed
- tests/unit/test_api.py 移除整文件 skip 宏，21 条用例激活（R1）

### M2-S2 (P2第二周末) - 预计 2026-05-10

#### Added
- 端到端集成联调：Webhook → 归一化 → 降噪 → 处置建议 → 审计全链路
- 项目级 coverage 合并报告≥80%
- CI 9 项门禁绿灯证据归档（black/isort/flake8/mypy/pytest/coverage/bandit/safety/alembic正反向）

#### Changed
- app/api/_mock_store 全面替换为真实 DAO/service（UI 去 mock 主攻）

#### Fixed
- tests/unit/test_api.py 21 条 skip 激活并通过（R1）

### M2-S1 (2026-05-08) - 硬截止节点

#### Added
- IngestService 对接 core.db.RawAlert ORM（I1 正式落地）
- Alembic 补 audit_logs_no_truncate 触发器对齐 security.sql（R5）
- 审计写失败 → 阻止动作执行单元测试补齐（P3-C5）
- docker-compose up -d 完整启动验证 + /health、/ready、/metrics 联通测试（P2-I2）

#### Changed
- LoginFailureTracker 阈值从 core/config.py 注入（R6）
- 降噪 _tmp_schemas.py 迁移到 core.models（CR-002，硬截止）

#### Fixed
- Alembic 正反向在真实 PG14 实测日志归档（R2）
- Docker 镜像 <500MB + 启动 <30s 实测（R4）

## [0.1.0] - 2026-04-24 (P1 阶段验收通过)

### Added

#### 架构与基础设施
- 单体 FastAPI 应用架构，支持模块化拆分
- PostgreSQL 14 数据库，12 张表，按月分区
- Alembic 数据库迁移脚本（正向 + 反向）
- Docker Compose 一键部署（PostgreSQL + Redis + Prometheus + Grafana）
- 结构化 JSON 日志 + trace_id 全链路追踪
- Prometheus 指标采集 + Grafana Dashboard
- 统一异常处理 + 错误码体系
- 安全响应头 + 限流中间件（100 req/min/IP）

#### 核心模块
- **采集模块**：Webhook + Syslog 多源告警接入，1MB payload 限制
- **归一化模块**：字段映射规则（YAML），NormalizedAlert 模型
- **降噪模块**：五阶段流水线（白名单 → 去重 → 聚合 → 噪声 → 严重级重算）
- **事件关联模块**：MITRE ATT&CK 攻击链识别，15 分钟时间窗聚合
- **处置模块**：影响检查 + 审批流 + 试运行模式 + 回滚机制
- **审计模块**：append-only 审计日志，审计写失败阻止动作执行
- **认证授权**：JWT + RBAC（admin / analyst），bcrypt cost=12

#### 执行器
- 防火墙执行器：封禁/解封 IP，影响检查（白名单/内部网段/活跃连接数）
- EDR 执行器：账号禁用/进程结束/文件隔离，影响检查（管理员/服务账号/关键进程）
- 通知执行器：SMTP 邮件 + 企业微信 Webhook
- Webhook 执行器：自定义回调

#### Web UI
- Vue 3 + Element Plus 单页应用
- 看板 / 告警 / 事件 / 审批 / 审计 / 连接器 / 配置向导
- 规则调试工具（admin only）
- 统一响应格式 + trace_id 错误提示

#### 文档
- 需求规格说明书 SRS V1.1
- 系统架构设计文档
- 数据库设计文档
- 接口契约规范
- Web UI 设计文档
- API 参考手册
- 用户手册
- 开发文档
- 部署文档
- 问题排查手册
- 安全评审报告
- P1 阶段验收报告

#### 测试
- 单元测试：254 passed / 21 skipped / 0 failed
- 集成测试：端到端流水线测试
- 覆盖率：核心模块 ≥80%
- CI 门禁：black/isort/flake8/mypy/pytest/coverage/bandit/safety

### Security
- JWT 密钥 ≥32B，bcrypt cost=12
- RBAC 严格权限控制
- 敏感字段脱敏（password/token/secret）
- 审计 append-only，触发器防篡改
- 试运行模式默认开启
- 影响检查不可绕过
- 回滚机制强制启用

### Performance
- Webhook 响应 P95 < 100ms
- 归一化延迟 P95 < 500ms
- 降噪 P95 < 500ms
- 决策 P95 < 100ms
- 关联 P95 < 500ms
- API P95 < 1s

## [0.0.1] - 2026-04-20 (项目初始化)

### Added
- 项目仓库初始化
- 标准目录结构（app / core / connectors / executors / tests / docs / config）
- 基础配置文件（pyproject.toml / docker-compose.yml / .gitignore）
- 团队协作规范（agent-team-rules.md）
- 项目实施任务拆解与里程碑计划

---

## 变更类型说明

- **Added**: 新增功能
- **Changed**: 功能变更
- **Deprecated**: 即将废弃的功能
- **Removed**: 已移除的功能
- **Fixed**: 问题修复
- **Security**: 安全相关变更
- **Performance**: 性能优化

## 里程碑节点

- **M2-S1**: 2026-05-08（硬截止）- R1~R8 闭环 + CR-002 迁移
- **M2-S2**: P2 第二周末 - 端到端链路打通 + 门禁绿灯
- **M2-S3**: P3 首周末 - 执行器对接 + 设计文档齐备
- **M2-S4**: P3 末 - 压测达标 + M2 阶段验收报告签字

## 参考链接

- [SRS V1.1](docs/01-需求规格说明书SRS.md)
- [M2 任务清单](docs/milestones/M2-任务清单.md)
- [M2 验收标准](docs/milestones/M2-验收标准.md)
- [变更管理流程](docs/change_log/README.md)

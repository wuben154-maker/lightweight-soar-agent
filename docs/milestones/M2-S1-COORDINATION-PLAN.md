# M2-S1 全局协调计划（硬截止 2026-05-08）

**发布时间**：2026-04-24  
**项目主Agent**：team-lead@soar-m2-team  
**状态**：等待各Agent计划提交

---

## 一、M2-S1 关键路径分析

### 1.1 硬截止任务（必须完成）

| 优先级 | 任务 | 责任Agent | 依赖 | 风险等级 |
|---|---|---|---|---|
| **P0** | CR-002：_tmp_schemas.py迁移到core.models | arch-agent + denoise-agent | 无 | 🔴 高 |
| **P0** | R5：Alembic补audit_logs_no_truncate触发器 | arch-agent | 无 | 🟡 中 |
| **P0** | P2-C1：IngestService对接RawAlert ORM | ingest-agent + arch-agent | CR-002完成 | 🟡 中 |
| **P0** | R6：LoginFailureTracker阈值注入 | security-agent | 无 | 🟢 低 |
| **P0** | P3-C5：审计写失败阻止动作执行单测 | dispose-agent + security-agent | 无 | 🟡 中 |
| **P1** | R2：Alembic正反向PG14实测 | deploy-agent | 无 | 🟡 中 |
| **P1** | R4：Docker镜像<500MB + 启动<30s | deploy-agent | 无 | 🟡 中 |
| **P1** | P2-I2：docker-compose完整启动验证 | deploy-agent | R2/R4完成 | 🟡 中 |

### 1.2 关键路径（Critical Path）

```
CR-002迁移 ──→ P2-C1采集对接 ──→ P2-C3端到端联调（M2-S2）
    ↓
denoise-agent + arch-agent 协作
    ↓
降噪模块单测全绿 ──→ 降噪设计文档（M2-S3）
```

**关键路径长度**：14天（2026-04-24 ~ 2026-05-08）  
**浮动时间**：0天（无浮动，任何延迟都会影响M2-S2）

---

## 二、各Agent整改计划框架

### 2.1 架构Agent（arch-agent）

**核心职责**：CR-002迁移 + R5触发器 + P2-C1支持

**当前状态分析**：
- ✅ core/models.py 已定义基础Pydantic模型（SeverityEnum、DeviceTypeEnum等）
- ⚠️ core/models.py 缺少降噪相关模型（NormalizedAlert、RuleHit、DenoiseResult等）
- ⚠️ app/denoise/_tmp_schemas.py 中有8个临时模型需迁移
- ⚠️ migrations/versions/ 中缺少audit_logs_no_truncate触发器迁移

**CR-002迁移方案**：
1. 在core/models.py中新增降噪模型（NormalizedAlert、RuleHit、DenoiseResult等）
2. 更新app/denoise/中所有导入，从_tmp_schemas改为core.models
3. 删除app/denoise/_tmp_schemas.py
4. 运行降噪单测验证全绿
5. 与denoise-agent协作完成

**R5触发器方案**：
1. 在migrations/versions/中新增migration文件
2. 定义audit_logs_no_truncate触发器（对齐deploy/security.sql）
3. 单测验证触发器功能
4. 正反向迁移实测通过

**P2-C1支持**：
1. 确保core.db.RawAlert ORM定义完整
2. 与ingest-agent协作验证字段映射

**预计完成时间**：3-4天（2026-04-24 ~ 2026-04-28）

---

### 2.2 降噪Agent（denoise-agent）

**核心职责**：CR-002迁移协作 + 降噪模块整改

**当前状态分析**：
- ✅ 降噪规则引擎已实现（engine.py、decision.py）
- ⚠️ 使用app/denoise/_tmp_schemas.py中的临时模型
- ⚠️ 降噪单测需要激活（R1任务）

**CR-002迁移方案**：
1. 列出_tmp_schemas.py中的所有模型（NormalizedAlert、RuleHit、DenoiseResult等）
2. 与arch-agent协作，确认迁移到core.models的字段映射
3. 更新app/denoise/中所有导入语句
4. 运行降噪单测验证全绿
5. 删除_tmp_schemas.py

**预计完成时间**：2-3天（2026-04-26 ~ 2026-04-28）

---

### 2.3 采集Agent（ingest-agent）

**核心职责**：P2-C1采集对接 + 与架构Agent协作

**当前状态分析**：
- ✅ IngestService已实现基础框架（service.py）
- ⚠️ 当前使用in-memory存储（self.records）
- ⚠️ 缺少与core.db.RawAlert ORM的对接

**P2-C1对接方案**：
1. 确认core.db.RawAlert ORM定义（与arch-agent协作）
2. 实现IngestService._store方法，直接写入RawAlert ORM
3. 验证Webhook/Syslog/Windows Event采集端点
4. 单测覆盖采集→ORM全链路
5. 与arch-agent协作完成

**预计完成时间**：2-3天（2026-04-26 ~ 2026-04-28）

---

### 2.4 部署Agent（deploy-agent）

**核心职责**：R2/R4/P2-I2部署验证

**当前状态分析**：
- ✅ Dockerfile已定义
- ✅ docker-compose.yml已定义
- ⚠️ 缺少真实PG14环境的Alembic实测日志
- ⚠️ Docker镜像大小、启动时间未实测

**R2实测方案**：
1. 准备真实PostgreSQL 14环境（本地或Docker）
2. 运行Alembic upgrade head（正向迁移）
3. 验证所有表、触发器、索引创建成功
4. 运行Alembic downgrade base（反向迁移）
5. 验证数据完整性
6. 归档完整日志到docs/milestones/P2-alembic-real-run.log

**R4优化方案**：
1. 分析当前Dockerfile分层（base、dependencies、app）
2. 优化：多阶段构建、依赖缓存、精简镜像
3. 构建并测量镜像大小（目标<500MB）
4. 测量启动时间（目标<30s）
5. 归档构建日志

**P2-I2验证方案**：
1. docker-compose up -d启动所有服务
2. 验证/health、/ready、/metrics端点
3. 验证所有服务状态（running）
4. 归档启动日志

**预计完成时间**：3-4天（2026-04-24 ~ 2026-04-28）

---

### 2.5 安全Agent（security-agent）

**核心职责**：R6登录阈值注入 + P3-C5支持

**当前状态分析**：
- ✅ core/config.py已定义login_max_failures、login_failure_window_seconds
- ⚠️ LoginFailureTracker可能硬编码了阈值
- ⚠️ 需要验证Settings注入是否生效

**R6实现方案**：
1. 检查LoginFailureTracker当前实现（core/security.py或core/auth.py）
2. 确认Settings字段已定义（login_max_failures、login_failure_window_seconds）
3. 更新LoginFailureTracker，从Settings读取阈值
4. 登录API验证阈值生效
5. 单测覆盖配置注入场景

**P3-C5支持**：
1. 与dispose-agent协作
2. 确保处置执行器在审计写失败时正确阻止动作

**预计完成时间**：1-2天（2026-04-24 ~ 2026-04-26）

---

### 2.6 处置Agent（dispose-agent）

**核心职责**：P3-C5审计风控单测

**当前状态分析**：
- ✅ 处置执行器框架已实现
- ⚠️ 审计写失败时的处理逻辑需要完整测试

**P3-C5单测方案**：
1. 分析当前处置执行器实现（app/response/service.py）
2. 设计单元测试：
   - 审计写失败场景（mock审计服务异常）
   - 验证处置动作被阻止（不执行）
   - 验证错误日志记录
3. 实现单元测试
4. 所有单测全绿

**预计完成时间**：2-3天（2026-04-26 ~ 2026-04-28）

---

### 2.7 测试Agent（test-agent）

**核心职责**：R1激活 + P2-C4覆盖率（M2-S2任务）

**当前状态分析**：
- ✅ tests/unit/test_api.py已定义21条用例
- ⚠️ 整文件skip宏导致用例未激活
- ⚠️ 覆盖率需要提升到≥80%

**R1激活方案**（M2-S2）：
1. 移除test_api.py中的skip宏
2. 激活所有21条用例
3. 与UI/采集/降噪/处置/审计Agent协作修复失败用例
4. pytest运行结果：21条全绿

**P2-C4覆盖率方案**（M2-S2）：
1. 运行coverage合并报告
2. 识别低覆盖模块
3. 补充单测
4. 覆盖率≥80%

**预计完成时间**：M2-S2（P2第二周末）

---

### 2.8 UI Agent（ui-agent）

**核心职责**：P2-C2去mock（M2-S2任务）

**当前状态分析**：
- ✅ WebUI页面框架已实现
- ⚠️ 使用app/api/_mock_store mock数据
- ⚠️ 需要接入真实API

**P2-C2去mock方案**（M2-S2）：
1. 分析当前_mock_store使用
2. 移除_mock_store相关代码
3. 所有页面接入真实API
4. 前后端接口对齐契约验证
5. 页面交互功能验证

**预计完成时间**：M2-S2（P2第二周末）

---

### 2.9 文档Agent（doc-agent）

**核心职责**：CHANGELOG更新 + 设计文档编写（M2-S3任务）

**当前状态分析**：
- ✅ 设计文档框架已建立
- ⚠️ CHANGELOG.md需要在各里程碑更新

**CHANGELOG更新方案**：
1. M2-S1节点（2026-05-08）：CR-002迁移、R5触发器、P2-C1采集、R6登录、P3-C5审计
2. M2-S2节点（P2第二周末）：R1激活、P2-C2去mock、P2-C3联调、P2-C4覆盖率
3. M2-S3节点（P3首周末）：R7/R8降噪指标、设计文档、执行器适配
4. M2-S4节点（P3末）：R3压测、M2验收报告

**设计文档方案**（M2-S3）：
1. P2-C5：降噪设计文档（与denoise-agent协作）
2. P2-C6：采集设计文档（与ingest-agent协作）
3. P3-C7：处置设计文档（与dispose-agent协作）
4. P3-C8：WebUI设计文档（与ui-agent协作）

**预计完成时间**：M2-S3（P3首周末）

---

## 三、协作规则与风险管理

### 3.1 跨Agent协作点

| 协作 | 主Agent | 支持Agent | 交付物 | 截止 |
|---|---|---|---|---|
| CR-002迁移 | arch-agent | denoise-agent | 差异对照表 + 单测全绿 | 2026-05-08 |
| P2-C1对接 | ingest-agent | arch-agent | RawAlert ORM + 单测 | 2026-05-08 |
| P3-C5单测 | dispose-agent | security-agent | 单元测试 + 单测全绿 | 2026-05-08 |
| R1激活 | test-agent | UI/采集/降噪/处置/审计 | 21条用例全绿 | M2-S2 |
| P2-C3联调 | 全员 | test-agent | 端到端链路验证 | M2-S2 |

### 3.2 风险评估与缓解

| 风险 | 等级 | 缓解措施 |
|---|---|---|
| CR-002迁移范围不清 | 🔴 高 | arch-agent先输出差异对照表，denoise-agent确认 |
| 降噪单测失败 | 🟡 中 | 提前激活R1，发现问题早处理 |
| Alembic正反向失败 | 🟡 中 | 提前在本地PG14测试，归档日志 |
| Docker镜像超大 | 🟡 中 | 提前分析Dockerfile，优化分层 |
| 采集ORM对接延迟 | 🟡 中 | arch-agent优先完成RawAlert ORM定义 |

### 3.3 每日同步机制

**时间**：每天下午3点（北京时间）  
**参与**：team-lead + 各Agent  
**内容**：
1. 各Agent进度汇报（完成/阻塞/风险）
2. 跨Agent协作问题协调
3. 里程碑调整（如有必要）

---

## 四、验收标准（M2-S1）

### 4.1 CR-002迁移验收

- [ ] _tmp_schemas.py中所有模型迁移到core/models.py
- [ ] app/denoise/中所有导入更新
- [ ] _tmp_schemas.py已删除
- [ ] 降噪单测全绿（pytest tests/unit/test_denoise.py）
- [ ] 差异对照表已归档

### 4.2 R5触发器验收

- [ ] migrations/versions/中新增migration文件
- [ ] audit_logs_no_truncate触发器已创建
- [ ] 单测验证触发器功能
- [ ] 正反向迁移实测通过
- [ ] 实测日志已归档

### 4.3 P2-C1采集验收

- [ ] IngestService._store方法对接RawAlert ORM
- [ ] Webhook/Syslog/Windows Event采集端点验证通过
- [ ] 数据正确写入数据库
- [ ] 单测覆盖采集→ORM全链路
- [ ] 采集单测全绿（pytest tests/unit/test_ingest.py）

### 4.4 R6登录验收

- [ ] Settings新增login_max_failures、login_failure_window_seconds字段
- [ ] LoginFailureTracker从Settings读取阈值
- [ ] 登录API验证阈值生效
- [ ] 单测覆盖配置注入场景
- [ ] 安全单测全绿（pytest tests/unit/test_security.py）

### 4.5 P3-C5审计验收

- [ ] 单元测试：审计写失败场景
- [ ] 单元测试：处置动作被阻止
- [ ] 单元测试：错误日志记录
- [ ] 所有单测全绿（pytest tests/unit/test_audit.py）

### 4.6 R2/R4/P2-I2部署验收

- [ ] docs/milestones/P2-alembic-real-run.log已归档
- [ ] Docker镜像<500MB
- [ ] Docker启动<30s
- [ ] docker-compose up -d完整启动
- [ ] /health、/ready、/metrics端点验证通过

---

## 五、后续行动

1. **架构Agent**：立即提交《架构整改计划》（包括CR-002差异对照表）
2. **降噪Agent**：立即提交《降噪整改计划》（包括_tmp_schemas.py模型清单）
3. **部署Agent**：立即提交《部署整改计划》（包括PG14环境准备）
4. **其他Agent**：在24小时内提交各自的《整改计划》

**所有计划确认后**，team-lead将统一协调并启动实施。

---

**签字**：team-lead@soar-m2-team  
**日期**：2026-04-24

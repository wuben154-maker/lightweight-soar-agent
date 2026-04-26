# 文档总索引

> 【文档Agent·文档】
> 版本：v1.0 · 日期：2026-04-26

本文档是 SOAR 项目所有文档的入口索引，按类别组织。

---

## 一、需求与规范

| 文档 | 版本 | 说明 |
|------|------|------|
| `01-需求规格说明书SRS.md` | v1.1 | 产品需求规格，V1.0 基线 |
| `02-驾驭工程强制规范.md` | v1.1 | 编码/接口/测试/安全/部署/文档强制规范 |
| `00-团队共享上下文.md` | v1.1 | 团队基准上下文，技术栈基线 |

---

## 二、设计文档（design/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `design/01-系统架构设计.md` | - | 系统架构、数据流、模块边界 |
| `design/02-数据库设计.md` | - | 12 张表结构、分区策略、索引设计 |
| `design/03-接口契约规范.md` | - | URL 规范、认证、响应格式、错误码 |
| `design/04-采集归一化.md` | v1.1 | 采集流程、适配器/解析器模式、字段映射 |
| `design/05-降噪关联.md` | v1.1 | 五阶段降噪流水线、攻击链识别、指标基线 |
| `design/06-自动化处置.md` | - | 执行器架构、审批流、回滚机制 |
| `design/07-WebUI.md` | - | Web UI 页面结构、路由、组件 |

---

## 三、API 文档（api/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `api/API参考手册.md` | v1.0 | 全部 API 接口的请求/响应格式、示例 |
| `api/API使用示例.md` | v1.1 | curl + Python httpx + JavaScript fetch 三种调用方式 |
| `api/openapi.json` | - | OpenAPI 3.1.0 schema（CI 自动导出） |

---

## 四、用户手册（user/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `user/用户手册.md` | v1.0 | 功能配置向导、告警/事件/审批操作指南 |
| `user/场景化操作手册.md` | v1.0 | 3 个高频场景的完整操作步骤 |

---

## 五、运维手册（ops/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `ops/问题排查手册.md` | - | 9 大场景排查 + 第 10 章分区表运维 |
| `ops/外部系统对接手册.md` | - | 防火墙/EDR/SMTP/企微/Webhook 对接说明 |
| `ops/deployment.md` | - | 部署详细步骤（已由 DEPLOYMENT.md 整合） |

---

## 六、开发文档（dev/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `dev/开发文档.md` | - | 环境搭建、模块架构、测试指南、第 12 章性能调优基线 |

---

## 七、安全文档（security/）

| 文档 | 版本 | 说明 |
|------|------|------|
| `security/安全加固指南.md` | v1.0 | OWASP A01-A10、等保 2.0 三级、安全检查清单 |
| `security/owasp-check.md` | - | OWASP Top 10 自检报告（P4 阶段原始报告） |
| `security/合规检查报告模板.md` | - | 合规检查报告模板 |

---

## 八、部署文档

| 文档 | 版本 | 说明 |
|------|------|------|
| `DEPLOYMENT.md` | - | Docker Compose 一键部署、配置参考 |
| `docs/deploy/` | - | Docker/Nginx/PostgreSQL 初始化配置模板 |

---

## 九、变更管理（change_log/）

| 文档 | 说明 |
|------|------|
| `change_log/CHANGELOG.md` | 项目全局变更日志（版本 + 里程碑双维度） |
| `change_log/README.md` | CR 变更记录索引与流程说明 |
| `change_log/CR-001-命名契约修正.md` | 命名契约修正（models/schemas） |
| `change_log/CR-002-降噪兼容层保留裁决.md` | 降噪 _tmp_schemas 迁移裁决 |
| `change_log/CR-003-api-doc-sync.md` | 接口文档同步规范（6.x 条款） |
| `change_log/CR-004-p4-docs-integration.md` | P4 报告归档整合 |
| `change_log/P4-01-openapi-automation-verification.md` | OpenAPI 静态文件验证报告 |
| `change_log/P4-01-openapi-automation-spec.md` | CI openapi-export job 规格说明书 |
| `change_log/P4-02-api-change-sync-spec.md` | API 变更同步机制规格说明书 |
| `change_log/P4-DOC-SYNC-MANAGEMENT.md` | 文档与代码同步管理办法 |

---

## 十、里程碑文档（milestones/）

| 文档 | 说明 |
|------|------|
| `milestones/M2-任务清单.md` | M2 阶段任务分配与里程碑节点 |
| `milestones/M2-验收标准.md` | M2 阶段验收标准（A/B/C/D 四类） |
| `milestones/M2-阶段验收报告.md` | M2 最终验收报告 |
| `milestones/P4-owasp-report.md` | P4 OWASP Top 10 自检报告 |
| `milestones/P4-06-partition-report.md` | P4 分区表验证报告 |
| `milestones/P4-perf-report.md` | P4 性能验证报告 |

---

## 十一、文档模板与检查清单（_templates/ / _checklists/）

| 文档 | 说明 |
|------|------|
| `_templates/DESIGN_DOC_TEMPLATE.md` | 设计文档模板 |
| `_templates/API_DOC_TEMPLATE.md` | API 文档模板 |
| `_templates/USER_GUIDE_TEMPLATE.md` | 用户手册模板 |
| `_checklists/API_CHANGE_CHECKLIST.md` | API 变更同步检查清单 |
| `_checklists/NEW_MODULE_CHECKLIST.md` | 新模块开发检查清单 |

---

**索引维护**：每次新增文档后同步更新本文档。

**【文档Agent·文档】发布**

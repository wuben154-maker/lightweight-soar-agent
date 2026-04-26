# CR-003 - 接口文档同步规范

- 编号：CR-003
- 日期：2026-04-26
- 类型：工程规范增补
- 申请人：文档 Agent
- 审核人：team-lead

## 变更描述

在 `docs/02-驾驭工程强制规范.md` 中新增 6.6-6.10 条款，正式建立文档与代码的同步机制。

## 变更原因

当前 `docs/api/openapi.json` 为静态维护文件，接口变更依赖人工同步，容易出现文档与代码不一致的问题。M2 验收后进入 P4 持续运营阶段，需要建立可持续的文档维护机制。

## 同步文件

- `docs/02-驾驭工程强制规范.md`（本 CR）
- `docs/change_log/P4-DOC-SYNC-MANAGEMENT.md`（完整管理办法）
- `docs/change_log/P4-01-openapi-automation-verification.md`（验证报告）
- `docs/change_log/P4-01-openapi-automation-spec.md`（CI 自动化规格）
- `docs/change_log/P4-02-api-change-sync-spec.md`（变更同步机制规格）

## 变更内容摘要

1. **6.6 变更分类矩阵**：A/B/C/D/E/F/G 七类，强制同步要求明确
2. **6.7 PR 文档同步检查清单**：8 项逐项确认，强制填写
3. **6.8 触发审查的代码路径**：9 个路径，覆盖所有接口变更场景
4. **6.9 OpenAPI 自动化工房**：CI openapi-export job 验证 schema 一致性
5. **6.10 违规处理**：CI warning / 上报 team-lead / CI error 三级处理

## 审核状态

- [x] team-lead 评审通过（2026-04-26）
- [x] 架构 Agent 确认 app 导入方案（已确认，方案可行）

## 实施状态

- [x] `docs/02-驾驭工程强制规范.md` 6.x 条款已写入
- [ ] CI `openapi-export` job 待 arch-core 确认后实施
- [x] 《文档与代码同步管理办法》已归档

**CR-003 完成**

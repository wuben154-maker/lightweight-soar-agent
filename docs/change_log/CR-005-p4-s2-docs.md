# CR-005 - P4-S2 文档资产与 API 示例扩充

- 编号：CR-005
- 日期：2026-04-26
- 类型：文档增强
- 申请人：文档 Agent
- 审核人：team-lead

## 变更描述

P4-S2 阶段文档资产建设和 API 使用示例扩充。

## 变更内容

### API 示例扩充（curl + Python httpx + JavaScript fetch）

| 章节 | 扩充内容 |
|------|---------|
| 第 1-2 章 | 认证流程：三种调用方式完整示例（curl / Python httpx / JavaScript fetch） |
| 第 3 章 | 告警管理：查询列表 + 详情，三种调用方式 |
| 第 8 章 | 告警采集：Webhook 推送，三种调用方式 |
| 第 14 章（新增） | 完整场景示例：告警→归一化→审批→执行→审计全流程 Python httpx + JavaScript 双版本 |

### 文档资产目录（新建）

| 文件 | 说明 |
|------|------|
| `docs/INDEX.md` | 文档总索引，十一大类目，112 个文档入口 |
| `docs/_templates/DESIGN_DOC_TEMPLATE.md` | 设计文档模板 |
| `docs/_templates/API_DOC_TEMPLATE.md` | API 文档模板（含三种调用方式） |
| `docs/_templates/USER_GUIDE_TEMPLATE.md` | 用户手册模板 |
| `docs/_checklists/API_CHANGE_CHECKLIST.md` | API 变更同步检查清单 |
| `docs/_checklists/NEW_MODULE_CHECKLIST.md` | 新模块开发检查清单 |

### 版本更新

- `docs/api/API使用示例.md`：`v1.0` → `v1.1`（三种调用方式全覆盖）

## 审核状态

- [x] team-lead 评审通过（2026-04-26）

**CR-005 完成**

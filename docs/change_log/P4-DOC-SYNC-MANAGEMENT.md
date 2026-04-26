# 文档与代码同步管理办法

> 【文档Agent·文档】
> 版本：v1.0.0
> 日期：2026-04-26
> 适用范围：P4 阶段及后续所有版本

---

## 一、总则

### 1.1 目的

确保文档（设计文档、API 文档、用户手册等）与代码变更保持同步，防止文档债务随版本迭代累积，建立可持续的文档维护机制。

### 1.2 适用范围

所有代码变更涉及以下内容时，必须按照本办法执行文档同步：
- 接口签名变更（路径、方法、参数、响应结构）
- 数据模型变更（Pydantic 模型、数据库 Schema）
- 业务逻辑变更（错误码含义、限流阈值、处置流程）
- 新增功能模块
- 配置项变更（影响用户/运维行为）

### 1.3 核心原则

1. **同步优先**：代码变更与文档更新必须在同一 PR 中完成
2. **可追溯**：每次文档变更有明确的变更记录（CR 条目）
3. **自动化验证**：CI 自动验证 OpenAPI schema 与代码一致
4. **人工审查**：PR reviewer 负责验证文档同步完整性

---

## 二、变更分类与同步要求

### 2.1 变更分类矩阵

| 类别 | 变更内容 | 必须同步的文件 | 强制级别 |
|------|----------|----------------|----------|
| **A 类** | 新增接口 | `openapi.json` + `API参考手册.md` + `API使用示例.md` | 强制 |
| **B 类** | 接口签名变更（路径/方法/参数/响应） | `openapi.json` + `API参考手册.md` + `API使用示例.md`（如涉及） | 强制 |
| **C 类** | 删除/废弃接口 | `openapi.json` + `API参考手册.md`（标注 deprecated） | 强制 |
| **D 类** | 业务逻辑变更（错误码/限流/处置流） | `API参考手册.md` + `change_log/CR` | 强制 |
| **E 类** | 数据模型变更（Pydantic/SQLAlchemy） | `design/03-接口契约规范.md`（如涉及接口字段） | 强制 |
| **F 类** | 新增功能模块 | 对应设计文档 + `API参考手册.md` + `CHANGELOG.md` | 强制 |
| **G 类** | 仅内部重构（不涉及接口/模型） | 不需要文档更新 | 不适用 |

### 2.2 同步检查清单（PR 必须逐项确认）

```
## 文档同步检查清单

- [ ] `docs/api/openapi.json` 已更新（A/B/C 类必填）
- [ ] `docs/api/API参考手册.md` 相关接口已同步（A/B/C/D 类必填）
- [ ] `docs/api/API使用示例.md` 已补充新接口/变更接口示例（A/B 类必填）
- [ ] `docs/design/03-接口契约规范.md` 已同步（E 类必填）
- [ ] `docs/change_log/` 中有对应 CR 条目（所有强制类必填）
- [ ] `CHANGELOG.md` 或 `docs/change_log/CHANGELOG.md` 已更新（所有类必填）
- [ ] 相关设计文档已更新（F 类必填）
```

### 2.3 触发审查的代码路径

PR 变更涉及以下路径时，必须完成文档同步检查清单：

```
app/api/*.py              → API 路由
core/models.py            → Pydantic 模型（接口契约）
core/schemas.py           → ORM Schema（如涉及接口字段）
app/ingest/              → 采集接口
app/normalize/           → 归一化字段
app/denoise/             → 降噪接口
app/incident/            → 事件接口
app/response/           → 处置接口
app/audit/               → 审计接口
app/config/              → 配置接口
```

---

## 三、OpenAPI 自动化工房

### 3.1 机制说明

`docs/api/openapi.json` 通过 CI 自动导出，具体机制见 `docs/change_log/P4-01-openapi-automation-spec.md`。

### 3.2 CI 验证流程

```
代码合入 main
    │
    ▼
openapi-export job（并行，不阻塞合入）
    │
    ├── 启动 FastAPI app（最小化启动，不依赖 DB）
    ├── curl http://localhost:8000/openapi.json
    ├── 比对与 docs/api/openapi.json 差异
    │
    ├── 无差异 → 无操作
    │
    └── 有差异 → 自动创建 PR（openapi-sync/<run_id>）
                    │
                    └── Reviewer 确认后合并
```

### 3.3 CI 检查步骤

在 `openapi-export` job 中增加文档目录检查：

```bash
# 检查是否有 API 代码变更但无文档变更
DOCS_CHANGED=$(git diff --name-only base..HEAD | grep -E "^docs/")
API_CODE_CHANGED=$(git diff --name-only base..HEAD | grep -E "^(app/api/|core/models.py|...)")

if [ -n "$API_CODE_CHANGED" ] && [ -z "$DOCS_CHANGED" ]; then
  echo "::warning ::API 代码已变更但 docs/ 目录未同步更新"
fi
```

此检查为警告，不阻塞合入，但会在 PR 中留下记录。

---

## 四、变更记录（CR）流程

### 4.1 CR 触发条件

以下情况必须创建 CR 条目：
- A/B/C/D/E/F 类变更
- 接口契约（路径/方法/模型）变更
- 任何影响外部用户的变更

### 4.2 CR 条目格式

```markdown
## [CR-XXX] — YYYY-MM-DD

**类型**：[A/B/C/D/E/F 类]

**变更描述**：
> 简要说明变更内容

**涉及接口/模型**：
- `POST /api/v1/xxx`（如适用）
- `core/models.py::XxxModel`（如适用）

**同步文件**：
- `docs/api/openapi.json`
- `docs/api/API参考手册.md`

**变更原因**：[简述 Why]

**审核人**：[Reviewer 姓名]
```

### 4.3 CR 存放位置

- 短期变更（单个版本内）：`docs/change_log/CR-XXX-<short-desc>.md`
- 版本发布时汇总：`docs/change_log/CHANGELOG.md` 的对应版本节

---

## 五、PR 审查要点

### 5.1 代码变更审查

代码 Reviewer 应检查：
1. 变更是否涉及 A/B/C/D/E/F 类（参见 2.1）
2. 变更是否在触发审查的代码路径内（参见 2.3）
3. PR body 是否包含文档同步检查清单（参见 2.2）

### 5.2 文档变更审查

文档 Reviewer（文档 Agent 或指定成员）应检查：
1. `docs/api/openapi.json` 与代码路由是否一致
2. `docs/api/API参考手册.md` 的接口描述是否与代码行为一致
3. `docs/api/API使用示例.md` 示例是否可执行
4. 错误码变更是否同步到 `API参考手册.md`
5. CR 条目格式是否正确

### 5.3 违规处理

| 违规场景 | 处理方式 |
|----------|----------|
| PR 合入后 24h 内未补充文档更新 | CI warning + 文档 Agent 提醒 |
| 连续 2 次触发 warning | 文档 Agent 上报 team-lead |
| OpenAPI schema 与代码严重不一致 | 阻止合入（CI error），需立即修复 |

---

## 六、角色与职责

| 角色 | 职责 |
|------|------|
| 代码变更开发者 | 在同一 PR 中完成文档同步更新 |
| PR Reviewer | 验证文档同步检查清单完整性 |
| CI 系统 | 验证 openapi.json 与代码一致，warning 提醒 |
| 文档 Agent | 定期审计文档同步执行情况，维护同步机制 |
| team-lead | 审批重大接口变更，处理违规升级 |

---

## 七、例外管理

### 7.1 紧急修复例外

紧急 hotfix（需要立即合入且不能等待文档更新）时：
1. 在 PR body 中标注 `[URGENT-HOTFIX]`
2. 在 24h 内补充文档更新 PR（标注 `[HOTFIX-DOCS]`，引用原 hotfix PR）
3. CI 发出 warning 但不阻止合入

### 7.2 文档暂时不可知例外

若新接口行为尚未完全确定（如正在 A/B 测试），可以：
1. 先标注 `deprecated` 或 `experimental`
2. 在 CR 条目中说明"行为待确认"
3. 在行为稳定后 7 天内补充完整文档

---

## 八、度量与回顾

| 指标 | 计算方式 | 目标值 |
|------|----------|--------|
| OpenAPI 一致率 | 有差异的自动 PR 数 / 总合入次数 | < 5% |
| 文档同步 PR 平均延迟 | 从代码 PR 合入到文档 PR 合入的平均小时数 | < 24h |
| CR 条目完整率 | 有 CR 的 A/B/C/D/E/F 类变更数 / 总 A/B/C/D/E/F 类变更数 | 100% |

每版本发布前，文档 Agent 出具《文档同步健康度报告》。

---

## 九、附则

### 9.1 生效日期

本办法自 P4 阶段启动之日起生效。

### 9.2 解释权

本办法解释权归 team-lead。

### 9.3 更新流程

本办法的更新需要 team-lead 审批，并在 `docs/change_log/` 中创建对应 CR 条目。

---

**【文档Agent·文档】发布**

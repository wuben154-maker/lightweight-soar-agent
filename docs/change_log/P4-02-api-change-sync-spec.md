# P4-02-API-变更同步机制规格说明书

> 【文档Agent·文档】
> 日期：2026-04-26
> 状态：草稿，待 team-lead 评审

## 1. 背景

当前 `docs/api/openapi.json` 为静态文件维护，接口变更依赖人工同步，容易出现文档与代码不一致的问题。P4-01 解决了"自动导出"问题，P4-02 解决"变更触发"和"同步义务"问题。

## 2. 目标

建立完整的 API 变更同步机制，确保接口变更与文档更新在同一 PR 中完成，消除文档债务累积。

## 3. 同步机制设计

### 3.1 变更分类与同步要求

| 变更类型 | 示例 | 同步范围 | 强制级别 |
|----------|------|----------|----------|
| **A 类：接口签名变更** | 新增参数/返回值字段、修改路径、修改 HTTP 方法 | `docs/api/openapi.json` + `docs/design/03-接口契约规范.md` + `docs/api/API参考手册.md` | 强制 |
| **B 类：新增接口** | 新增 endpoint | `docs/api/openapi.json` + `docs/api/API参考手册.md` + `docs/api/API使用示例.md` | 强制 |
| **C 类：删除/废弃接口** | 删除 endpoint | `docs/api/openapi.json` + `docs/api/API参考手册.md`（标注 deprecated） | 强制 |
| **D 类：业务逻辑变更** | 错误码含义变化、限流阈值调整 | `docs/api/API参考手册.md` + `docs/change_log/` CR | 强制 |
| **E 类：仅内部重构** | 路由重组、DAO 层重构 | 不需要文档更新 | 不适用 |

### 3.2 触发审查的关键词

PR 标题或代码变更涉及以下路径时，自动触发文档审查：

```
app/api/*.py          # API 路由变更
core/models.py        # Pydantic 模型变更（影响请求/响应结构）
app/ingest/           # 采集接口变更
app/normalize/        # 归一化字段变更
app/denoise/          # 降噪接口变更
app/incident/         # 事件接口变更
app/response/         # 处置接口变更
app/audit/            # 审计接口变更
```

### 3.3 PR 审查清单

对于 A/B/C/D 类变更，PR 必须包含以下检查项：

1. `docs/api/openapi.json` 已更新（openapi-export CI 会自动验证）
2. `docs/api/API参考手册.md` 已同步更新（同一 PR）
3. `docs/api/API使用示例.md` 已补充新接口示例（A/B 类必填）
4. `docs/change_log/` 中有对应 CR 条目
5. 接口变更说明已添加到 PR body

### 3.4 CI 集成

在 `openapi-export` job 中增加文档同步检查：

```yaml
- name: Check docs in same PR
  run: |
    # 检查 docs/ 目录是否有变更
    DOCS_CHANGED=$(git diff --name-only ${{ github.base_ref }}..HEAD | grep -E "^docs/" || true)
    API_CODE_CHANGED=$(git diff --name-only ${{ github.base_ref }}..HEAD | grep -E "^(app/api/|core/models.py|app/ingest/|app/normalize/|app/denoise/|app/incident/|app/response/|app/audit/)" || true)

    if [ -n "$API_CODE_CHANGED" ] && [ -z "$DOCS_CHANGED" ]; then
      echo "::warning ::API code changed but docs/ not updated in this PR"
    fi
```

此检查为 warning 而非 error，确保不阻塞紧急修复。

## 4. 工程规范增补

在 `docs/02-驾驭工程强制规范.md` 末尾新增：

---

### 6.x 接口文档同步规范（新增）

**6.x.1** 接口/模型变更（A/B/C/D 类）必须在同一 PR 中更新以下文件：
- `docs/api/openapi.json`（由 CI openapi-export job 验证）
- `docs/api/API参考手册.md`（同一 PR 中手动更新）
- `docs/api/API使用示例.md`（A/B 类变更必须补充）

**6.x.2** PR 标题包含以下前缀时，自动触发文档审查：
- `feat:` → 检查新增接口文档
- `fix:` → 检查接口行为变更
- `refactor:` → 检查模型变更
- `api:` → 强制文档审查

**6.x.3** `docs/change_log/` 中的 CR 条目记录格式：
```markdown
## [CR-XXX] — YYYY-MM-DD

| 变更类型 | 接口/模型 | 变更描述 | 同步文件 |
|----------|-----------|----------|----------|
| A 类 | `POST /api/v1/xxx` | 新增接口 | openapi.json, API参考手册 |
```

**6.x.4** openapi-export CI job 失败（schema 有变更但未同步）时，由变更发起人在 24h 内补充文档更新 PR。

---

## 5. 角色与职责

| 角色 | 职责 |
|------|------|
| 代码变更开发者 | 在同一 PR 中完成文档同步更新 |
| PR Reviewer | 审查代码变更是否包含必要的文档更新 |
| CI 系统 | 验证 openapi.json 与代码一致 |
| 文档 Agent | 定期检查文档同步机制执行情况，报告违规 |

## 6. 实施计划

| 阶段 | 任务 | 产出 | 时间 |
|------|------|------|------|
| Phase 1 | 在 `docs/02-驾驭工程强制规范.md` 中新增 6.x 条款 | 规范文件更新 | 第 1 周 |
| Phase 2 | 在 ci.yml openapi-export job 中增加 docs 检查步骤 | CI 更新 | 第 1 周 |
| Phase 3 | 更新 `docs/change_log/README.md` 增加 CR 格式要求 | CR 流程更新 | 第 2 周 |
| Phase 4 | 向全团队通报同步机制，答疑 | 团队沟通 | 第 2 周 |

---

**规格说明书 | 待 team-lead 评审**

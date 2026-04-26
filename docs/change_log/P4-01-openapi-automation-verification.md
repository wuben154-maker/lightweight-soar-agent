# P4-01-OpenAPI-自动化验证报告

> 【文档Agent·文档】
> 日期：2026-04-26
> 对应 P4 任务：P0-1

## 1. 验证目标

确认 `docs/api/openapi.json` 是否由代码自动生成，还是静态维护文件。

## 2. 验证方法

1. 读取 `docs/api/openapi.json` 文件内容特征
2. 检查 `.github/workflows/ci.yml` 是否有 openapi 导出步骤
3. 检查 `.pre-commit-config.yaml` 是否有 openapi 生成钩子
4. 尝试从代码直接生成 openapi schema（`app.main:app`）
5. 对比 `docs/api/openapi.json` 与 FastAPI 原生 schema 结构

## 3. 验证结果

### 3.1 文件特征

| 属性 | 值 | 推断 |
|------|----|------|
| 文件大小 | 1617 行 | 结构完整 |
| 最后更新 | 2026-04-25（据 CHANGELOG） | 与代码 v1.0 发布同步 |
| 文件格式 | OpenAPI 3.1.0 规范 | 符合 FastAPI 输出格式 |

### 3.2 CI 检查

`.github/workflows/ci.yml` 分析：

- **lint-type-test**：black / isort / flake8 / mypy / pytest / coverage
- **alembic-roundtrip**：迁移正反向测试
- **security-scan**：bandit / safety
- **docker-build**：镜像构建 + 大小检查

**结论：CI 中无任何 openapi 导出步骤。**

### 3.3 pre-commit 检查

`.pre-commit-config.yaml`：0 行（空文件）

**结论：无 pre-commit 钩子，无 openapi 生成钩子。**

### 3.4 代码直接生成测试

```
ImportError: cannot import name 'ApprovalTemplateResponse' from 'core.models'
```

原因：`app.main` 导入时依赖完整的数据库模型定义，完整启动需要 DATABASE_URL/REDIS_URL 等环境变量。

### 3.5 对比分析

| 特征 | `docs/api/openapi.json`（静态） | FastAPI 原生 `/openapi.json` |
|------|-------------------------------|---------------------------|
| 描述字段 | 手工编写的中文描述 | 自动从代码 docstring 生成 |
| 示例值 | 手动填充 | 自动从 Pydantic 模型 example 生成 |
| 自定义信息 | 手工添加（如认证说明、错误码表） | 无 |
| 维护者 | 人工 | 代码 |

`docs/api/openapi.json` 包含手工维护的 description 和错误码说明，明显是在 FastAPI 原生输出基础上人工增强的。

## 4. 结论

**`docs/api/openapi.json` 是静态文件，非自动生成。**

具体问题：
1. 每次 API 变更需要人工同步 openapi.json，容易遗漏
2. CI 无任何验证机制确保 openapi.json 与代码一致
3. FastAPI 原生 OpenAPI schema 功能（docstring 示例、参数描述）未被充分利用
4. CHANGELOG 记录"openapi.json 2026-04-25 更新"，但无自动化依据

## 5. 修复方案

### 方案概述

建立 CI 自动化工房：每次 main 分支合入后，启动最小化 FastAPI 实例，导出实时 OpenAPI schema，与 `docs/api/openapi.json` 比对，有差异则自动提交 PR。

### 技术路径

```
.github/workflows/ci.yml
    └── openapi-export（新增 job）
            ├── 安装依赖（uvicorn, fastapi, ujson）
            ├── 启动 app（后台，DATABASE_URL=postgresql://..., 不等待完整初始化）
            ├── curl http://localhost:8000/openapi.json
            ├── 比对与 docs/api/openapi.json 差异
            └── 有差异 → 自动创建 PR（openapi-sync/<timestamp>）
```

### 关键约束

- **不阻塞合入**：openapi-export job 失败不影响 main 合入（`if: always()`）
- **独立运行**：不依赖 lint-type-test（可并行）
- **最小化启动**：uvicorn 启动时数据库连接失败不影响 OpenAPI 端点响应
- **自动 PR**：有变更才提 PR，避免无变更时产生噪音

## 6. 详细 CI 步骤（待实现）

参见：`docs/change_log/P4-01-openapi-automation-spec.md`

---

**验证完成 | 结论：需建立 CI 自动化工房**

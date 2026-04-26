# 新模块开发检查清单

> 【文档Agent·文档】
> 版本：v1.0 · 日期：2026-04-26
> 适用于：在 app/、core/、connectors/、executors/ 下新增模块

本文档是新增模块时的完整检查清单，涵盖从代码到文档的全套交付要求。

---

## 模块基本信息（填写）

| 字段 | 内容 |
|------|------|
| 模块名称 | |
| 所在目录 | app/xxx 或 core/xxx 或 connectors/xxx |
| 负责人 | |
| 开始日期 | |
| 预计完成 | |

---

## 一、代码实现检查

### 1.1 接口与路由

- [ ] 模块有 FastAPI 路由（`router.py`），路径符合 `/api/v1/xxx`
- [ ] 路由已注册到 `app/api/router.py` 的 `api_router`
- [ ] 所有接口有 Pydantic 请求/响应模型
- [ ] 响应格式符合统一格式 `{code, msg, data, trace_id}`

### 1.2 数据模型

- [ ] Pydantic 模型定义在 `core/models.py` 或模块内 `schemas.py`
- [ ] SQLAlchemy ORM 模型定义在 `core/schemas.py`
- [ ] 所有字段有类型注解
- [ ] 所有公共函数有 docstring

### 1.3 错误处理

- [ ] 无裸 `except`，捕获具体异常
- [ ] 所有异常记录日志（`exc_info=True` for ERROR）
- [ ] 异常返回对应的 HTTP 状态码和业务码

### 1.4 数据库

- [ ] 数据库变更通过 Alembic 迁移（`alembic revision --autogenerate`）
- [ ] 迁移脚本可正向可反向
- [ ] 新表有主键、created_at、updated_at

### 1.5 配置

- [ ] 配置项通过 `core/config.py` 的 Settings 注入
- [ ] 无硬编码值（时间窗、阈值、IP 段等）

---

## 二、测试检查

### 2.1 单元测试

- [ ] `tests/unit/test_<module>.py` 存在
- [ ] 覆盖率 ≥ 80%（核心模块 ≥ 90%）
- [ ] 测试覆盖：正常路径、边界条件、异常场景

### 2.2 集成测试

- [ ] `tests/integration/test_<module>_e2e.py` 存在（如适用）
- [ ] 端到端链路测试通过

---

## 三、文档检查

### 3.1 设计文档

- [ ] `docs/design/` 下有对应设计文档（参见 `_templates/DESIGN_DOC_TEMPLATE.md`）
- [ ] 设计文档包含：目标与边界、技术栈、代码结构、数据模型、接口列表、错误处理、测试策略、性能指标

### 3.2 API 文档

- [ ] 新增/变更的接口已在 `docs/api/API参考手册.md` 中更新
- [ ] 新增/变更的接口已在 `docs/api/API使用示例.md` 中补充示例
- [ ] `docs/api/openapi.json` 已更新（CI openapi-export 会自动验证）

### 3.3 用户文档（如适用）

- [ ] 新功能有对应用户手册章节或更新现有章节

### 3.4 变更记录

- [ ] `docs/change_log/` 中有对应 CR 条目
- [ ] `docs/change_log/CHANGELOG.md` 或 `CHANGELOG.md` 已更新

---

## 四、安全与合规检查

- [ ] 无 SQL 注入风险（使用 ORM 参数化）
- [ ] 无命令注入风险（`shell=True` 未使用）
- [ ] 敏感数据脱敏（日志中无明文密码/Token）
- [ ] RBAC 权限正确（admin/analyst 分工明确）
- [ ] 高风险操作有审计日志

---

## 五、依赖检查

- [ ] 新增依赖已评估安全性（Bandit + Safety）
- [ ] 新增依赖已记录到 requirements.txt 或 pyproject.toml
- [ ] 无引入禁止的依赖（MQ、外部 LLM 等）

---

## 六、提交检查

- [ ] commit message 格式正确：`type: description`（feat/fix/docs 等）
- [ ] 分支命名正确：`feat/xxx` 或 `fix/xxx`
- [ ] CI 全部绿灯（lint / type / test / coverage）
- [ ] 至少一位 reviewer 通过

---

## 审核记录

| 审核角色 | 审核人 | 日期 | 签字 |
|----------|--------|------|------|
| 代码 Reviewer | | | |
| 文档 Reviewer | | | |
| 安全 Reviewer | | | |

---

**【文档Agent·文档】发布**

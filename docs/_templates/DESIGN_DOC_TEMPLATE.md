# 设计文档模板

> 【文档Agent·文档】
> 用于创建新的设计文档（design/ 目录）

---

## 标题

> 文档简短描述
> 版本：v1.0 · 日期：YYYY-MM-DD
> 面向：读者角色
> 配套：`相关文档链接`

---

## 1. 目标与边界

本模块负责 [简述职责]。

边界：
- 负责：[模块职责]
- 不负责：[其他模块职责]
- 性能目标：P95 < Xms

---

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 数据持久化 | PostgreSQL 14 + SQLAlchemy 2.0 async | ... |
| 业务逻辑 | ... | ... |

---

## 3. 代码结构

```
模块/
├── router.py          # FastAPI 路由
├── service.py         # 业务逻辑
├── models.py          # Pydantic 模型
├── schemas.py         # ORM 模型
└── __init__.py
```

---

## 4. 数据模型

### 4.1 模型 A

```python
class ModelA(BaseModel):
    field1: str
    field2: int
```

---

## 5. 接口列表

| 方法 | 路径 | 职责 |
|------|------|------|
| GET | /resource | 获取列表 |
| GET | /resource/{id} | 获取详情 |

---

## 6. 错误处理

| 场景 | 处理方式 |
|------|----------|
| 资源不存在 | 404 + code=100002 |
| 参数校验失败 | 422 + code=100001 |

---

## 7. 测试策略

- `tests/unit/test_module.py`：核心逻辑单元测试
- `tests/integration/test_module_e2e.py`：端到端测试

---

## 8. 性能指标

| 指标 | 目标值 |
|------|--------|
| P95 延迟 | < 100ms |

---

**文档结束**

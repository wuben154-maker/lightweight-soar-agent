# API 文档模板

> 【文档Agent·文档】
> 用于创建新的 API 接口文档

---

## 接口名称

> 简要描述接口职责

**路径**：`METHOD /api/v1/resource`

**认证**：需要 / 不需要

### 请求

**路径参数**：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|

**查询参数**：

| 参数 | 类型 | 必填 | 默认 | 说明 |
|------|------|------|------|------|

**请求体**（JSON）：

```json
{
  "field1": "string",
  "field2": 0
}
```

### 响应

**200 OK**：

```json
{
  "code": 200,
  "data": {
    "id": "uuid",
    "field1": "value"
  },
  "trace_id": "uuid"
}
```

**400 Bad Request**（`code=100001`）：

```json
{
  "code": 100001,
  "msg": "参数校验失败",
  "data": null
}
```

### 示例

#### curl

```bash
curl -X POST http://localhost:8000/api/v1/resource \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"field1": "value"}'
```

#### Python httpx

```python
import httpx

resp = await httpx.AsyncClient().post(
    "http://localhost:8000/api/v1/resource",
    json={"field1": "value"},
    headers={"Authorization": f"Bearer {token}"}
)
```

#### JavaScript fetch

```javascript
const resp = await fetch('http://localhost:8000/api/v1/resource', {
  method: 'POST',
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  },
  body: JSON.stringify({ field1: 'value' })
});
```

---

**文档结束**

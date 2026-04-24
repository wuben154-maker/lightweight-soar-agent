# UI ↔ 安全 Agent：`require_auth` 对接示例

> 编制 Agent：安全Agent·安全与合规
> 致：UI Agent
> 日期：2026-04-24
> 集成阻塞项：I2（`app/api/_common.py::require_auth` 占位 → 真实 JWT 鉴权）

## 1. 当前状态

`app/api/_common.py` 已将 `require_auth` 别名到 `core.auth.get_current_user`：

```python
from core.auth import get_current_user, require_admin, require_analyst
require_auth = get_current_user
```

因此 **UI Agent 无需修改自己的路由代码**，所有 `Depends(require_auth)` 自动启用真实 JWT 校验。以下是对接要点。

## 2. 后端路由使用方式

```python
# 任意登录用户可访问
from app.api._common import require_auth
@router.get("/incidents")
async def list_incidents(user = Depends(require_auth)):
    return {"username": user.username, "role": user.role}

# 仅 admin
from app.api._common import require_admin
@router.post("/rules")
async def upsert_rule(body: RuleIn, _ = Depends(require_admin)):
    ...

# admin 或 analyst（analyst 可读，admin 全权）
from app.api._common import require_analyst
@router.get("/audit")
async def list_audit(_ = Depends(require_analyst)):
    ...
```

`user` 对象为 `core.auth.CurrentUser`，字段：

| 字段 | 说明 |
| --- | --- |
| `username` | JWT `sub` |
| `role` | `"admin"` / `"analyst"` |
| `jti` | Token 唯一 ID，用于主动撤销 |
| `exp` | 过期时间戳（秒） |

## 3. 前端接入

### 3.1 登录 → 存 Token

```ts
// POST /api/v1/auth/login
const res = await fetch('/api/v1/auth/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username, password }),
});
const { access_token, expires_in } = await res.json();
// 建议 HttpOnly Cookie；若放 localStorage 请搭配 CSP
localStorage.setItem('soar_token', access_token);
```

### 3.2 统一请求头

```ts
// axios 拦截器示例
axios.interceptors.request.use((cfg) => {
  const t = localStorage.getItem('soar_token');
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  cfg.headers['X-Trace-Id'] = cfg.headers['X-Trace-Id'] ?? crypto.randomUUID();
  return cfg;
});
```

### 3.3 统一错误处理

错误响应格式（由 `ExceptionHandlingMiddleware` 统一返回）：

```json
{ "code": 110001, "msg": "Token 已过期", "data": null, "trace_id": "…" }
```

| HTTP | `code` | 前端处理 |
| --- | --- | --- |
| 401 | 110001 UNAUTHORIZED | 跳登录页；清除本地 token |
| 403 | 110002 FORBIDDEN | 提示"权限不足"；不要重复请求 |
| 429 | 100004 RATE_LIMITED | 提示"请稍后重试"；登录接口显示锁定倒计时 |

### 3.4 登出

```ts
await fetch('/api/v1/auth/logout', {
  method: 'POST',
  headers: { Authorization: `Bearer ${token}` },
});
localStorage.removeItem('soar_token');
```

登出后 **相同 token 会立即被服务端黑名单拒绝**。

### 3.5 刷新 Token（可选）

```ts
// 任一旧 token 可换一张新 token，旧 token 立即作废
const res = await fetch('/api/v1/auth/refresh', {
  method: 'POST',
  headers: { Authorization: `Bearer ${oldToken}` },
});
```

## 4. 路由级权限矩阵（对照 SRS）

| 路由 | 最低角色 | 依赖 |
| --- | --- | --- |
| `/api/v1/auth/*` | 匿名（login）/ 登录 | `require_auth`（me/logout/refresh） |
| `/api/v1/alerts*`、`/api/v1/incidents*` | analyst | `require_analyst` |
| `/api/v1/approvals/approve` | admin | `require_admin` |
| `/api/v1/rules*`、`/api/v1/config*`、`/api/v1/users*` | admin | `require_admin` |
| `/api/v1/audit*` | analyst（只读） | `require_analyst` |
| `/api/v1/debug/*` | admin | `require_admin` |
| `/health`、`/metrics` | 匿名 | 无 |

## 5. 前端路由守卫建议

```ts
// Vue 伪代码
router.beforeEach(async (to) => {
  if (to.meta.public) return;
  const token = localStorage.getItem('soar_token');
  if (!token) return { name: 'Login' };
  const user = await fetchMe();            // GET /api/v1/auth/me
  if (to.meta.role === 'admin' && user.role !== 'admin') {
    return { name: 'Forbidden' };
  }
});
```

## 6. 常见坑

1. **Bearer 前缀大小写**：必须 `Authorization: Bearer <token>`（首字母大写）。
2. **X-Trace-Id**：若前端传入，后端原样返回；未传则后端生成，便于问题定位。
3. **Token 过期**：后端返回 401 + `code=110001`，前端应跳登录页而非静默刷新（刷新 token 需另一张有效 token 作为凭证）。
4. **登录锁定**：同 IP 连续 5 次失败（可配置）后 5 分钟内拒绝；UI 应提示"账户已临时锁定"，禁用登录按钮。

---
如有疑问请回复本消息，安全 Agent 随时待命配合调整。

# Web UI 技术设计文档

> 【UI Agent·Web UI与看板】
> 版本：v1.0  · 日期：2026-04-24
> 对应 SRS §3.4.1/§3.4.2/§3.4.3 + 团队共享上下文 §4

## 1. 目标与边界

本模块负责轻量化 SOAR 的**前端控制台**及其配套的**看板/调试/配置聚合 API**。边界：

- 负责：UI 静态资源、看板聚合查询、配置向导、调试工具、UI 侧审批/审计入口
- 不负责：真实的告警归一化、降噪决策、动作执行、用户管理后端（由对应 Agent 实现）
- UI 只做**数据读取与聚合**，所有业务写入走**业务 service**（`app/response/approval_service.py` 等）

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 前端框架 | Vue 3 + Element Plus | CDN 引入，单 HTML 静态托管 |
| 图表 | ECharts 5 | 看板折线/饼图 |
| 静态服务 | FastAPI `StaticFiles` | `/static/*` 挂载 `web/` |
| API 协议 | REST + JSON | 统一 `{code, msg, data, trace_id}` |
| 鉴权 | JWT Bearer | 由 `core.auth` 提供 |
| 持久化 | SQLAlchemy 2.0 async + asyncpg | 通过 `core.db.get_session` 依赖 |

## 3. 代码结构

```
app/api/                   # UI 聚合后端（本 Agent 负责）
├── _common.py             # 统一响应 + 鉴权再导出
├── _dao.py                # UI 专用 DAO（纯读 + wizard 配置写）
├── router.py              # /api/v1 路由汇总
├── alerts.py              # GET /alerts | /alerts/{id}
├── incidents.py           # GET /incidents | /incidents/{id}
├── approvals.py           # GET /approvals + POST /approvals/decide（委托 ApprovalService）
├── audit.py               # GET /audit + /audit/export?format=csv|json
├── connectors.py          # GET /connectors
├── dashboard.py           # GET /dashboard/summary|top-categories|trend
├── config_wizard.py       # 首次部署向导（持久化到 SystemConfigORM）
├── debug_tools.py         # 规则调试（admin only）
└── auth.py                # 由安全 Agent 重写，UI 仅挂载

web/                       # 静态前端
├── index.html             # 入口：首次部署跳 setup-wizard，否则跳 dashboard
├── login.html             # 登录页
├── dashboard.html         # 概览看板
├── alerts.html / alert-detail.html
├── incidents.html
├── approvals.html
├── audit.html
├── connectors.html
├── setup-wizard.html      # 4 步配置向导
├── debug-tools.html       # 3 子页签（仅 admin）
├── js/
│   ├── api.js             # 统一请求封装（trace_id 提示、401/403/500 分流）
│   ├── auth.js            # JWT 存取 + RBAC 辅助
│   └── shell.js           # <soar-layout> 侧边栏 + 主题 + 登出
├── css/style.css
└── src/types/_tmp/*.ts    # 临时 TS 类型（OpenAPI 就绪后替换）
```

## 4. 统一契约

### 4.1 响应体

所有非流式端点（导出除外）返回：

```json
{"code": 0, "msg": "ok", "data": {...}, "trace_id": "hex"}
```

- `code=0` 成功；`!=0` 业务错误
- HTTP 401 / 403 / 500 由 `core.middleware.ExceptionHandlingMiddleware` 统一渲染
- `trace_id` 取自响应体或 `X-Trace-Id` header，错误提示强制附加

### 4.2 分页

```json
{"items": [...], "total": 123, "page": 1, "page_size": 50, "pages": 3}
```

### 4.3 鉴权

- 登录：`POST /api/v1/auth/login` → `{access_token, token_type, expires_in}`
- 其后请求 `Authorization: Bearer <token>`
- 依赖：`require_auth`（任意角色）/ `require_admin` / `require_analyst`（均再导出自 `core.auth`）

## 5. RBAC 矩阵

| 功能 | admin | analyst |
|---|---|---|
| 看板 / 告警 / 事件 / 连接器 / 审计查询 | ✓ | ✓ |
| 审批列表 | ✓ | ✓（可读） |
| 审批决策 `POST /approvals/decide` | ✓ | ✗ 403 |
| 规则调试 `/debug/*` | ✓ | ✗ 403 |
| 配置向导 `/config-wizard/*` | ✓ | ✗ 403 |
| 用户管理 `/users` | ✓ | ✗ 403 |

前端 `auth.can(feature)` 过滤导航项；后端 `require_admin` 做权威校验。

## 6. 核心数据流

### 6.1 看板（`/dashboard/summary`）

```
UI → GET /api/v1/dashboard/summary
  → dao.dashboard_summary(session)
    - count NormalizedAlertORM where timestamp >= now-24h
    - count SecurityIncidentORM where status != 'closed'
    - count ApprovalTaskORM where status == 'pending'
    - severity in (info,low) 占比 → noise_reduction / false_positive_rate
  → {total_alerts_24h, retained_after_denoise, pending_approvals, ...}
```

> 真实的降噪率/自动化处置率应由降噪/处置 Agent 通过独立指标服务暴露；UI 层当前基于告警 severity 分布做近似估算，降噪 Agent 完成后切换。

### 6.2 告警详情（`/alerts/{id}`）

```
UI → GET /api/v1/alerts/{UUID}
  → dao.get_alert_detail(session, id)
    - SELECT NormalizedAlertORM WHERE id = :uuid
    - 组装 raw_payload + rule_hits + history + recommendation
  → 前端 JSON 格式化展示 raw、时间线展示 history
```

### 6.3 审批决策（`POST /approvals/decide`）

```
UI (admin) → POST /api/v1/approvals/decide {ids, decision}
  → require_admin 校验
  → get_approval_service() —— 处置 Agent 的 ApprovalService 单例
  → svc.decide(id, status, approver, comment)
    - 状态机：pending → approved/rejected
    - 超时 24h 自动 EXPIRED
    - 连续 3 次同类 low-risk 人工 approve 触发自动审批规则
    - 写入审计日志（AuditActionType.APPROVAL_DECISION）
  → {updated: N, items: [...]}
```

### 6.4 审计导出

```
UI → GET /api/v1/audit/export?format=csv|json&...
  → dao.query_audit(session, ...)  # 读 AuditLogORM
  → StreamingResponse 直接返回附件
```

## 7. 首次部署向导

- 流程：登录 → `index.html` 读 `dao.get_wizard_state(session)`
  - 若 `finished=False && completed_steps=[]` 且当前 user 是 admin → 跳 `setup-wizard.html`
  - 否则跳 `dashboard.html`
- 持久化：`SystemConfigORM` 单行，`config_key="ui.setup_wizard"`，`config_value` 为 JSON
- 4 步：数据源 → 降噪规则 → 通知通道 → 审批阈值 → `POST /finish`

## 8. 规则调试工具

仅 admin 可见，三个子页签：

1. **字段映射可视化**：输入 `source + raw`，返回每个标准字段对应的源路径与解析值
2. **降噪流程重放**：输入 alert，返回流水线各阶段（ingest / normalize / enrich / rule_eval / correlate / disposition）时序
3. **规则测试**：在 sandbox 中对样本集求值规则表达式（`__builtins__={}` 隔离）

后续由降噪 Agent 接入真实引擎时，将 `debug_tools.py::replay` 内的阶段桩替换为 `DenoiseEngine.replay()` 调用。

## 9. 前端要点

### 9.1 统一错误处理（`web/js/api.js`）

- `res.status === 401` → 清 token + 跳 `/login.html?back=...`
- `res.status === 403` → `ElMessage.error('无权限执行该操作 · trace=<id>')`
- 响应体 `code !== 0` → 抛出带 `trace_id` 的错误，`ElMessage` 附加 trace
- 非 JSON 且非 2xx → HTTP 错误 + trace

### 9.2 响应式

- 断点 ≤ 640px：侧边栏折叠为 64px 图标列
- 所有 `el-table` 横向滚动，`el-pagination` 切页大小
- 暗色模式 class 挂在 `html` 节点

### 9.3 自动刷新

- 看板：30s
- 连接器：15s
- 其它页：手动刷新

## 10. 性能目标

| 指标 | 预算 |
|---|---|
| 首屏 TTFB | <500ms（静态托管） |
| 看板聚合查询 | <1s（含 5 条 SQL） |
| 告警列表查询 | <1s（含分页 count） |
| 列表操作响应 | <2s |

## 11. 遗留与后续

- `_dao.dashboard_summary` 的 `noise_reduction / auto_disposition_rate` 当前为 severity 近似；降噪/处置 Agent 输出真实指标后切换
- `_dao.get_incident_detail` 的 `alerts` 目前为空列表；事件 Agent 实现 `IncidentService.list_alerts_of(incident_id)` 后接入
- 所有调试工具端点当前为桩数据，规则引擎就绪后替换
- 临时 TS 类型 `web/src/types/_tmp/` 将在架构 Agent 发布 OpenAPI schema 后由工具自动生成替换

## 12. 验证

TestClient + 真实 JWT（`core.security.create_access_token`）：

- 无 token → 401 `code=110001`
- analyst 访问只读 → 200
- analyst 访问 admin-only（`/debug/*`, `/config-wizard/*`, `POST /approvals/decide`）→ 403
- admin 全部 → 200

【文档Agent·文档】

# API 参考手册

- 版本：v1.0
- 基础路径：`http://localhost:8000`
- 认证：Bearer JWT（除健康检查和登录接口）
- 格式：JSON

---

## 通用说明

### 统一响应格式

```json
{
  "code": 200,
  "msg": "success",
  "data": { ... },
  "trace_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

### 分页参数

列表接口统一支持：

| 参数 | 类型 | 默认 | 说明 |
|------|------|------|------|
| page | int | 1 | 页码 |
| page_size | int | 50 | 每页条数（最大 200） |
| sort_by | string | created_at | 排序字段 |
| sort_order | string | desc | asc / desc |

分页响应：

```json
{
  "code": 200,
  "data": {
    "items": [...],
    "total": 1234,
    "page": 1,
    "page_size": 50,
    "pages": 25
  }
}
```

### 认证 Header

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

---

## 1. 健康检查（无需认证）

### GET /health

存活检查（liveness probe）。

```bash
curl http://localhost:8000/health
```

响应 `200 OK`：

```json
{
  "status": "ok",
  "timestamp": "2026-04-24T10:00:00Z",
  "version": "1.0.0"
}
```

### GET /ready

就绪检查（readiness probe）。验证数据库连接、规则引擎、磁盘空间。

```bash
curl http://localhost:8000/ready
```

响应 `200 OK`：

```json
{
  "status": "ready",
  "checks": {
    "database": {"status": "ok", "latency_ms": 5},
    "rule_engine": {"status": "ok", "rules_loaded": 20},
    "disk_space": {"status": "ok", "free_percent": 45}
  }
}
```

异常时返回 `503 Service Unavailable`：

```json
{
  "status": "not_ready",
  "checks": {
    "database": {"status": "error", "message": "connection refused"},
    "rule_engine": {"status": "ok"},
    "disk_space": {"status": "ok", "free_percent": 45}
  }
}
```

### GET /metrics

Prometheus 格式指标。

```bash
curl http://localhost:8000/metrics
```

响应 `200 OK`（text/plain）：

```
# HELP alert_ingestion_latency_seconds Alert ingestion latency
# TYPE alert_ingestion_latency_seconds histogram
alert_ingestion_latency_seconds_bucket{source="mde",le="0.1"} 450
...
# HELP alerts_processed_total Total alerts processed
# TYPE alerts_processed_total counter
alerts_processed_total{status="success"} 12345
```

---

## 2. 认证接口

### POST /api/v1/auth/login

用户登录，获取 JWT Token。无需认证。

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "your_password"}'
```

请求体：

```json
{
  "username": "admin",
  "password": "your_password"
}
```

响应 `200 OK`：

```json
{
  "code": 200,
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer",
    "expires_in": 86400,
    "refresh_token": "eyJhbGciOiJIUzI1NiIs..."
  }
}
```

错误响应 `401`：

```json
{
  "code": 110001,
  "msg": "用户名或密码错误",
  "data": null
}
```

### POST /api/v1/auth/logout

注销当前 Token。

```bash
curl -X POST http://localhost:8000/api/v1/auth/logout \
  -H "Authorization: Bearer <token>"
```

响应 `200 OK`：

```json
{
  "code": 200,
  "msg": "已注销"
}
```

### POST /api/v1/auth/refresh

刷新 Token。

```bash
curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token": "eyJhbGciOiJIUzI1NiIs..."}'
```

响应 `200 OK`：

```json
{
  "code": 200,
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer",
    "expires_in": 86400
  }
}
```

### GET /api/v1/auth/me

获取当前登录用户信息。

```bash
curl http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer <token>"
```

响应 `200 OK`：

```json
{
  "code": 200,
  "data": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "username": "admin",
    "email": "admin@example.com",
    "role": "admin",
    "last_login_at": "2026-04-24T09:30:00Z"
  }
}
```

---

## 3. 采集接口

### POST /api/v1/ingest/webhook/{source}

接收第三方设备推送的原始告警。

路径参数：
- `source`（string，必填）：数据源标识，如 `mde`、`fortigate`、`winlog`。

```bash
curl -X POST http://localhost:8000/api/v1/ingest/webhook/mde \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "alertId": "da637370718981685665_2007986469",
    "machineId": "machine-001",
    "severity": "High",
    "category": "Malware",
    "title": "Suspicious process detected",
    "description": "A suspicious process was detected on the endpoint",
    "timestamp": "2026-04-24T08:15:00Z"
  }'
```

响应 `202 Accepted`：

```json
{
  "code": 200,
  "data": {
    "status": "accepted",
    "alert_id": "7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45",
    "received_at": "2026-04-24T10:00:00Z"
  }
}
```

异常：
- `400` 负载解析失败（`code=200001`）：

```json
{
  "code": 200001,
  "msg": "原始告警解析失败: invalid JSON",
  "data": null
}
```

- `413` 负载超过 1MB。
- `429` 超过限流（100 req/s/source 默认）。

约束：
- Body 最大 1MB。
- Content-Type 必须为 `application/json`。
- 响应时间 P95 < 100ms，异步处理后续流程。

---

## 4. 告警接口

### GET /api/v1/alerts

查询归一化告警列表。

查询参数：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| page | int | 否 | 页码（默认 1） |
| page_size | int | 否 | 每页（默认 50） |
| severity | string | 否 | Low / Medium / High / Critical |
| device_type | string | 否 | EDR / Firewall / IDS / Endpoint |
| source | string | 否 | 数据源标识 |
| disposition | string | 否 | suppressed / queued / escalated / auto_remediated |
| src_ip | string | 否 | 源 IP 过滤 |
| dst_ip | string | 否 | 目的 IP 过滤 |
| start_time | string | 否 | ISO8601 时间下限 |
| end_time | string | 否 | ISO8601 时间上限 |
| keyword | string | 否 | 全文模糊匹配（hostname / threat_category / rule_name） |

```bash
curl -G "http://localhost:8000/api/v1/alerts" \
  -H "Authorization: Bearer <token>" \
  --data-urlencode "severity=High" \
  --data-urlencode "start_time=2026-04-24T00:00:00Z" \
  --data-urlencode "page=1" \
  --data-urlencode "page_size=50"
```

响应：

```json
{
  "code": 200,
  "data": {
    "items": [
      {
        "id": "7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45",
        "source": "mde",
        "device_type": "EDR",
        "vendor": "Microsoft",
        "timestamp": "2026-04-24T08:15:00Z",
        "hostname": "host-001",
        "username": "alice",
        "src_ip": "10.1.2.3",
        "dst_ip": null,
        "threat_category": "Malware",
        "severity": "High",
        "rule_name": "Suspicious PowerShell Execution",
        "confidence": 0.85,
        "disposition": "queued",
        "matched_rules": ["R010"]
      }
    ],
    "total": 234,
    "page": 1,
    "page_size": 50,
    "pages": 5
  }
}
```

### GET /api/v1/alerts/{id}

获取告警详情，包含原始负载与降噪判定依据。

```bash
curl http://localhost:8000/api/v1/alerts/7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45 \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "id": "7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45",
    "source": "mde",
    "device_type": "EDR",
    "vendor": "Microsoft",
    "original_alert_id": "da637370718981685665_2007986469",
    "timestamp": "2026-04-24T08:15:00Z",
    "hostname": "host-001",
    "username": "alice",
    "src_ip": "10.1.2.3",
    "threat_category": "Malware",
    "severity": "High",
    "rule_name": "Suspicious PowerShell Execution",
    "attack_stage": "exploit",
    "confidence": 0.85,
    "dedupe_key": "a1b2c3d4e5f6",
    "correlation_key": "host-001-exploit-20260424-08",
    "disposition": "queued",
    "matched_rules": [
      {"rule_id": "R010", "rule_name": "核心资产升级", "confidence": 0.9}
    ],
    "unmapped_fields": ["additionalData"],
    "raw_payload": { "alertId": "...", "...": "..." },
    "related_incident_id": "ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e",
    "suggested_actions": [
      {"action_type": "block_ip", "target": "10.1.2.3", "risk_level": "Medium"}
    ],
    "execution_history": []
  }
}
```

`404`（`code=100002`）：告警不存在。

---

## 5. 事件接口

### GET /api/v1/incidents

查询安全事件列表。

查询参数：

| 参数 | 类型 | 说明 |
|------|------|------|
| page / page_size |  | 分页 |
| severity | string | 过滤严重级 |
| status | string | open / investigating / resolved / closed |
| start_time / end_time | string | 时间范围 |
| assignee | string | 指派人用户名 |

```bash
curl -G "http://localhost:8000/api/v1/incidents" \
  -H "Authorization: Bearer <token>" \
  --data-urlencode "status=open"
```

响应：

```json
{
  "code": 200,
  "data": {
    "items": [
      {
        "id": "ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e",
        "severity": "High",
        "status": "open",
        "alert_count": 12,
        "attack_chain": ["recon", "exploit", "privesc"],
        "first_seen": "2026-04-24T07:50:00Z",
        "last_seen": "2026-04-24T08:20:00Z",
        "confidence_score": 0.82,
        "assignee": null
      }
    ],
    "total": 8,
    "page": 1,
    "page_size": 50
  }
}
```

### GET /api/v1/incidents/{id}

查看事件详情。

```bash
curl http://localhost:8000/api/v1/incidents/ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "id": "ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e",
    "correlation_key": "host-001-20260424-08",
    "severity": "High",
    "status": "open",
    "attack_chain": [
      {"stage": "recon", "alerts": ["a1"], "first_seen": "2026-04-24T07:50:00Z"},
      {"stage": "exploit", "alerts": ["a2","a3"], "first_seen": "2026-04-24T08:05:00Z"},
      {"stage": "privesc", "alerts": ["a4"], "first_seen": "2026-04-24T08:18:00Z"}
    ],
    "related_alert_ids": ["a1","a2","a3","a4"],
    "alert_count": 4,
    "confidence_score": 0.82,
    "first_seen": "2026-04-24T07:50:00Z",
    "last_seen": "2026-04-24T08:20:00Z",
    "assignee": null,
    "suggested_actions": [
      {"action_type": "block_ip", "target": "10.1.2.3", "risk_level": "Medium"},
      {"action_type": "disable_account", "target": "alice", "risk_level": "High"}
    ],
    "pending_approvals": [
      {"id": "apt-1", "action_type": "block_ip", "status": "pending"}
    ],
    "execution_history": []
  }
}
```

### POST /api/v1/incidents/{id}/approve

审批通过处置动作（需 admin 角色）。

```bash
curl -X POST http://localhost:8000/api/v1/incidents/ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e/approve \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "approval_id": "apt-1",
    "reason": "确认为真实攻击，同意封禁",
    "template_id": "tpl-approve-malware"
  }'
```

请求参数：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| approval_id | string | 是 | 审批任务 ID |
| reason | string | 否 | 审批理由 |
| template_id | string | 否 | 使用模板 ID |

响应：

```json
{
  "code": 200,
  "data": {
    "approval_id": "apt-1",
    "status": "approved",
    "approved_at": "2026-04-24T10:05:00Z",
    "execution_scheduled": true
  }
}
```

错误：
- `403 FORBIDDEN`（`code=110002`）：非 admin。
- `404 NOT_FOUND`（`code=100002`）：事件或审批任务不存在。
- `400`（`code=100001`）：审批任务状态非 `pending`。

### POST /api/v1/incidents/{id}/reject

拒绝处置动作。

```bash
curl -X POST http://localhost:8000/api/v1/incidents/ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e/reject \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"approval_id": "apt-1", "reason": "误报，忽略"}'
```

### POST /api/v1/approvals/batch

批量审批（最多 50 条）。

```bash
curl -X POST http://localhost:8000/api/v1/approvals/batch \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "approval_ids": ["apt-1", "apt-2", "apt-3"],
    "decision": "approve",
    "reason": "同类误报批量通过"
  }'
```

响应：

```json
{
  "code": 200,
  "data": {
    "total": 3,
    "succeeded": 3,
    "failed": 0,
    "results": [
      {"approval_id": "apt-1", "status": "approved"},
      {"approval_id": "apt-2", "status": "approved"},
      {"approval_id": "apt-3", "status": "approved"}
    ]
  }
}
```

---

## 6. 看板接口

### GET /api/v1/dashboard/summary

获取概览指标。

查询参数：
- `window`（string，可选）：`24h` / `7d` / `30d`，默认 `24h`。

```bash
curl -G "http://localhost:8000/api/v1/dashboard/summary" \
  -H "Authorization: Bearer <token>" \
  --data-urlencode "window=24h"
```

响应：

```json
{
  "code": 200,
  "data": {
    "window": "24h",
    "total_alerts": 8432,
    "retained_alerts": 1250,
    "suppression_rate": 0.852,
    "auto_remediation_rate": 0.62,
    "pending_approvals": 14,
    "open_incidents": 3,
    "critical_incidents": 1,
    "ingestion_latency_p95_ms": 580,
    "denoise_duration_p95_ms": 120,
    "execution_success_rate": 0.97
  }
}
```

### GET /api/v1/dashboard/top-categories

最近热门攻击类别 Top N。

查询参数：
- `window`：`24h` / `7d`。
- `limit`：默认 5，最大 20。

```bash
curl "http://localhost:8000/api/v1/dashboard/top-categories?window=24h&limit=5" \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "window": "24h",
    "items": [
      {"category": "Malware", "count": 420, "severity_mix": {"High": 280, "Medium": 120, "Low": 20}},
      {"category": "Brute Force", "count": 180, "severity_mix": {"Medium": 150, "Low": 30}},
      {"category": "Port Scan", "count": 95, "severity_mix": {"Low": 95}},
      {"category": "Data Exfiltration", "count": 30, "severity_mix": {"Critical": 10, "High": 20}},
      {"category": "Phishing", "count": 20, "severity_mix": {"Medium": 20}}
    ]
  }
}
```

---

## 7. 连接器接口

### GET /api/v1/connectors

列出所有连接器状态。

```bash
curl http://localhost:8000/api/v1/connectors \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "items": [
      {
        "source_name": "mde",
        "source_type": "webhook",
        "status": "online",
        "last_received_at": "2026-04-24T09:59:55Z",
        "alert_count_24h": 3200,
        "error_message": null
      },
      {
        "source_name": "fortigate-hq",
        "source_type": "syslog",
        "status": "offline",
        "last_received_at": "2026-04-24T02:10:00Z",
        "alert_count_24h": 0,
        "error_message": "no packets received in 8h"
      }
    ]
  }
}
```

### GET /api/v1/connectors/{name}

单个连接器详情。

```bash
curl http://localhost:8000/api/v1/connectors/mde \
  -H "Authorization: Bearer <token>"
```

响应同上单条 + `config` 字段。

---

## 8. 配置接口（admin 权限）

### POST /api/v1/config/reload

重新加载配置文件和降噪规则。

```bash
curl -X POST http://localhost:8000/api/v1/config/reload \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "reloaded_at": "2026-04-24T10:10:00Z",
    "rules_loaded": 22,
    "whitelists_loaded": 5
  }
}
```

### GET /api/v1/config/{key}

读取单个配置项。

```bash
curl http://localhost:8000/api/v1/config/dry_run \
  -H "Authorization: Bearer <token>"
```

响应：

```json
{
  "code": 200,
  "data": {
    "config_key": "dry_run",
    "config_value": true,
    "config_type": "boolean",
    "description": "试运行模式开关",
    "updated_by": "admin",
    "updated_at": "2026-04-20T12:00:00Z"
  }
}
```

### PUT /api/v1/config/{key}

更新配置项（admin）。

```bash
curl -X PUT http://localhost:8000/api/v1/config/approval_timeout_hours \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"config_value": 12, "reason": "缩短审批窗口"}'
```

响应：

```json
{
  "code": 200,
  "data": {
    "config_key": "approval_timeout_hours",
    "old_value": 24,
    "new_value": 12,
    "applied": true,
    "requires_restart": false
  }
}
```

支持热更新的配置项见 `docs/dev/开发文档.md` 第 10 节。

### POST /api/v1/config/execution_mode

切换 dry-run / production 模式（admin）。

```bash
curl -X POST http://localhost:8000/api/v1/config/execution_mode \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"mode": "production", "reason": "规则验证完成，切换生产模式"}'
```

请求参数：
- `mode`（string）：`dry_run` / `production`。
- `reason`（string）：变更理由，记录审计。

响应：

```json
{
  "code": 200,
  "data": {
    "previous_mode": "dry_run",
    "current_mode": "production",
    "changed_at": "2026-04-24T10:15:00Z"
  }
}
```

---

## 9. 审计接口

### GET /api/v1/audit/logs

查询审计日志。

查询参数：

| 参数 | 类型 | 说明 |
|------|------|------|
| page / page_size |  | 分页 |
| action_type | string | login / approve / execute / config_update / ... |
| requester | string | 申请人 |
| approver | string | 审批人 |
| start_time / end_time | string | 时间范围 |
| trace_id | string | 按 trace_id 追踪 |

```bash
curl -G "http://localhost:8000/api/v1/audit/logs" \
  -H "Authorization: Bearer <token>" \
  --data-urlencode "action_type=approve" \
  --data-urlencode "start_time=2026-04-24T00:00:00Z"
```

响应：

```json
{
  "code": 200,
  "data": {
    "items": [
      {
        "id": "audit-1",
        "action_type": "approve",
        "target_type": "incident",
        "target_id": "ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e",
        "requester": "system",
        "approver": "admin",
        "execution_result": "success",
        "trace_id": "tr-abc123",
        "ip_address": "192.168.1.10",
        "timestamp": "2026-04-24T10:05:00Z"
      }
    ],
    "total": 420,
    "page": 1,
    "page_size": 50
  }
}
```

### GET /api/v1/audit/export

导出审计日志（CSV / JSON）。

查询参数：
- `format`：`csv` / `json`，默认 `csv`。
- 其他过滤参数同 `/audit/logs`。

```bash
curl -G "http://localhost:8000/api/v1/audit/export" \
  -H "Authorization: Bearer <token>" \
  --data-urlencode "format=csv" \
  --data-urlencode "start_time=2026-04-01T00:00:00Z" \
  --data-urlencode "end_time=2026-04-30T23:59:59Z" \
  -o audit-2026-04.csv
```

响应：文件流，响应头 `Content-Type: text/csv`。

约束：
- 单次导出最多 10 万条；超过需按时间分批。
- 导出操作自身会记录到审计日志。

---

## 10. 错误响应示例

未登录：

```json
{"code": 110001, "msg": "Token 缺失或无效", "data": null}
```

权限不足：

```json
{"code": 110002, "msg": "需要 admin 角色", "data": null}
```

参数校验失败：

```json
{
  "code": 100001,
  "msg": "参数校验失败",
  "data": {
    "errors": [
      {"field": "severity", "message": "must be one of: Low, Medium, High, Critical"}
    ]
  }
}
```

限流：

```json
{"code": 100004, "msg": "请求过于频繁，请稍后再试", "data": {"retry_after": 30}}
```

---

## 11. OpenAPI 文档

服务启动后自动提供：
- Swagger UI：`http://localhost:8000/docs`
- ReDoc：`http://localhost:8000/redoc`
- OpenAPI JSON：`http://localhost:8000/openapi.json`

生产环境建议关闭（通过 `ENABLE_DOCS=false`）或放在内网访问。

---

**文档结束**


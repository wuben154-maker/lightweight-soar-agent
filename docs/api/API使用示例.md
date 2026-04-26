# API 使用示例

> 【文档Agent·文档】
> 版本：v1.1  · 日期：2026-04-26
> 涵盖：curl + Python httpx + JavaScript fetch 三种调用方式

本文档提供轻量化 SOAR API 的完整使用示例，每个核心接口均提供三种调用方式。

---

## 1. 环境准备

### 1.1 获取 API 地址

```bash
# 本地开发环境
export SOAR_API="http://localhost:8000"

# 生产环境（根据实际部署修改）
export SOAR_API="https://soar.example.com"
```

### 1.2 登录获取 Token（三种调用方式）

#### curl

```bash
curl -s -X POST "${SOAR_API}/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin123"}'
```

响应：
```json
{
  "code": 200,
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer",
    "expires_in": 86400,
    "refresh_token": "..."
  }
}
```

#### Python httpx（异步）

```python
import asyncio
import httpx

async def login() -> str:
    async with httpx.AsyncClient(base_url="http://localhost:8000") as client:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "admin123"}
        )
        resp.raise_for_status()
        data = resp.json()
        return data["data"]["access_token"]

# 运行
token = asyncio.run(login())
print(f"Token: {token[:20]}...")
```

#### JavaScript fetch

```javascript
async function login() {
  const response = await fetch('http://localhost:8000/api/v1/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'admin123' })
  });
  if (!response.ok) throw new Error(`Login failed: ${response.status}`);
  const data = await response.json();
  return data.data.access_token;
}

login().then(token => console.log('Token:', token.substring(0, 20) + '...'));
```

---

## 2. 认证流程

### 2.1 完整认证示例

#### curl

```bash
#!/bin/bash
# auth_example.sh - 认证流程完整示例

SOAR_API="http://localhost:8000"

echo "=== 1. 登录获取 Token ==="
LOGIN_RESP=$(curl -s -X POST "${SOAR_API}/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin123"}')

echo "$LOGIN_RESP" | jq .

TOKEN=$(echo "$LOGIN_RESP" | jq -r '.data.access_token')

echo ""
echo "=== 2. 获取当前用户信息 ==="
curl -s "${SOAR_API}/api/v1/auth/me" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 3. 注销 Token ==="
curl -s -X POST "${SOAR_API}/api/v1/auth/logout" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

#### Python httpx（异步）

```python
import asyncio
import httpx

class SOARClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None

    async def login(self, username: str, password: str) -> None:
        async with httpx.AsyncClient(base_url=self.base_url) as client:
            resp = await client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password}
            )
            resp.raise_for_status()
            self.token = resp.json()["data"]["access_token"]

    async def get_me(self) -> dict:
        async with httpx.AsyncClient(base_url=self.base_url) as client:
            resp = await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {self.token}"}
            )
            resp.raise_for_status()
            return resp.json()

    async def logout(self) -> dict:
        async with httpx.AsyncClient(base_url=self.base_url) as client:
            resp = await client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {self.token}"}
            )
            resp.raise_for_status()
            return resp.json()

async def main():
    client = SOARClient("http://localhost:8000")
    await client.login("admin", "admin123")
    me = await client.get_me()
    print(f"Logged in as: {me['data']['username']} ({me['data']['role']})")
    await client.logout()
    print("Logged out")

asyncio.run(main())
```

#### JavaScript fetch

```javascript
class SOARClient {
  constructor(baseUrl) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.token = null;
  }

  async login(username, password) {
    const resp = await fetch(`${this.baseUrl}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    if (!resp.ok) throw new Error(`Login failed: ${resp.status}`);
    const data = await resp.json();
    this.token = data.data.access_token;
  }

  async getMe() {
    const resp = await fetch(`${this.baseUrl}/api/v1/auth/me`, {
      headers: { 'Authorization': `Bearer ${this.token}` }
    });
    if (!resp.ok) throw new Error(`Get me failed: ${resp.status}`);
    return resp.json();
  }

  async logout() {
    const resp = await fetch(`${this.baseUrl}/api/v1/auth/logout`, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${this.token}` }
    });
    if (!resp.ok) throw new Error(`Logout failed: ${resp.status}`);
    return resp.json();
  }
}

const client = new SOARClient('http://localhost:8000');
await client.login('admin', 'admin123');
const me = await client.getMe();
console.log(`Logged in as: ${me.data.username} (${me.data.role})`);
await client.logout();
```

### 2.2 Token 刷新

#### curl

```bash
REFRESH_RESP=$(curl -s -X POST "${SOAR_API}/api/v1/auth/refresh" \
  -H "Content-Type: application/json" \
  -d '{"refresh_token": "your_refresh_token_here"}')

echo "$REFRESH_RESP" | jq .
```

#### Python httpx

```python
async def refresh_token(refresh_token: str) -> str:
    async with httpx.AsyncClient(base_url="http://localhost:8000") as client:
        resp = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token}
        )
        resp.raise_for_status()
        return resp.json()["data"]["access_token"]
```

#### JavaScript fetch

```javascript
async function refreshToken(refreshToken) {
  const resp = await fetch('http://localhost:8000/api/v1/auth/refresh', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken })
  });
  if (!resp.ok) throw new Error(`Refresh failed: ${resp.status}`);
  const data = await resp.json();
  return data.data.access_token;
}
```

---

## 3. 告警管理

### 3.1 查询告警列表

#### curl

```bash
#!/bin/bash
TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 查询所有告警（分页）==="
curl -s "${SOAR_API}/api/v1/alerts?page=1&page_size=10" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按严重级别过滤 ==="
curl -s "${SOAR_API}/api/v1/alerts?severity=High&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按处置状态过滤 ==="
curl -s "${SOAR_API}/api/v1/alerts?disposition=queued&page_size=50" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按源过滤 ==="
curl -s "${SOAR_API}/api/v1/alerts?source=mde&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

#### Python httpx

```python
import asyncio
import httpx

async def get_alerts(
    token: str,
    severity: str | None = None,
    disposition: str | None = None,
    page: int = 1,
    page_size: int = 50
) -> dict:
    async with httpx.AsyncClient(base_url="http://localhost:8000") as client:
        params = {"page": page, "page_size": page_size}
        if severity:
            params["severity"] = severity
        if disposition:
            params["disposition"] = disposition
        resp = await client.get(
            "/api/v1/alerts",
            params=params,
            headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        return resp.json()

async def main():
    # 先登录获取 token
    token = "your_token_here"
    alerts = await get_alerts(token, severity="High", page_size=20)
    print(f"High 告警总数: {alerts['data']['total']}")

asyncio.run(main())
```

#### JavaScript fetch

```javascript
async function getAlerts(token, { severity, disposition, page = 1, pageSize = 50 } = {}) {
  const params = new URLSearchParams({ page, page_size: pageSize });
  if (severity) params.set('severity', severity);
  if (disposition) params.set('disposition', disposition);

  const resp = await fetch(`http://localhost:8000/api/v1/alerts?${params}`, {
    headers: { 'Authorization': `Bearer ${token}` }
  });
  if (!resp.ok) throw new Error(`Get alerts failed: ${resp.status}`);
  return resp.json();
}

const alerts = await getAlerts('your_token_here', { severity: 'High', pageSize: 20 });
console.log(`High alerts: ${alerts.data.total}`);
```

### 3.2 获取告警详情

#### curl

```bash
ALERT_ID="7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45"
curl -s "${SOAR_API}/api/v1/alerts/${ALERT_ID}" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

#### Python httpx

```python
async def get_alert_detail(token: str, alert_id: str) -> dict:
    async with httpx.AsyncClient(base_url="http://localhost:8000") as client:
        resp = await client.get(
            f"/api/v1/alerts/{alert_id}",
            headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        return resp.json()
```

#### JavaScript fetch

```javascript
async function getAlertDetail(token, alertId) {
  const resp = await fetch(
    `http://localhost:8000/api/v1/alerts/${alertId}`,
    { headers: { 'Authorization': `Bearer ${token}` } }
  );
  if (!resp.ok) throw new Error(`Get alert failed: ${resp.status}`);
  return resp.json();
}
```

响应示例：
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
    "disposition": "queued",
    "matched_rules": [
      {"rule_id": "R010", "rule_name": "核心资产升级", "confidence": 0.9}
    ],
    "raw_payload": {
      "alertId": "da637370718981685665_2007986469",
      "severity": "High"
    },
    "related_incident_id": "ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e",
    "suggested_actions": [
      {"action_type": "block_ip", "target": "10.1.2.3", "risk_level": "Medium"}
    ]
  }
}
```

---

## 4. 事件管理

### 4.1 查询事件列表

```bash
#!/bin/bash
# incidents_example.sh - 事件管理示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 查询所有事件 ==="
curl -s "${SOAR_API}/api/v1/incidents?page=1&page_size=10" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按状态过滤：进行中 ==="
curl -s "${SOAR_API}/api/v1/incidents?status=investigating&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按严重级别过滤 ==="
curl -s "${SOAR_API}/api/v1/incidents?severity=High&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

### 4.2 获取事件详情

```bash
INCIDENT_ID="ecf2b1a8-3d4e-4a2b-9d1e-2f3b5c6a7d8e"

curl -s "${SOAR_API}/api/v1/incidents/${INCIDENT_ID}" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

响应示例：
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
    "pending_approvals": [
      {"id": "apt-1", "action_type": "block_ip", "status": "pending"}
    ]
  }
}
```

---

## 5. 审批流程

### 5.1 查询待审批任务

```bash
#!/bin/bash
# approvals_example.sh - 审批流程示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 查询待审批任务 ==="
curl -s "${SOAR_API}/api/v1/approvals?status=pending&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 查询已审批任务 ==="
curl -s "${SOAR_API}/api/v1/approvals?status=approved&page_size=20" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

### 5.2 审批决策

```bash
echo "=== 批准单个任务 ==="
curl -s -X POST "${SOAR_API}/api/v1/approvals/decide" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "ids": ["apt-1"],
    "decision": "approved",
    "comment": "确认为真实攻击，执行封禁"
  }' | jq .

echo ""
echo "=== 批量批准 ==="
curl -s -X POST "${SOAR_API}/api/v1/approvals/decide" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "ids": ["apt-2", "apt-3", "apt-4"],
    "decision": "approved",
    "comment": "同类误报批量通过"
  }' | jq .

echo ""
echo "=== 拒绝任务 ==="
curl -s -X POST "${SOAR_API}/api/v1/approvals/decide" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "ids": ["apt-5"],
    "decision": "rejected",
    "comment": "误报，忽略"
  }' | jq .
```

响应示例：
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

## 6. 看板与统计

### 6.1 获取概览指标

```bash
#!/bin/bash
# dashboard_example.sh - 看板统计示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 获取 24 小时统计 ==="
curl -s "${SOAR_API}/api/v1/dashboard/summary?window=24h" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 获取 7 天统计 ==="
curl -s "${SOAR_API}/api/v1/dashboard/summary?window=7d" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

响应示例：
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

### 6.2 获取热门告警类别

```bash
echo "=== 获取 Top 5 攻击类别 ==="
curl -s "${SOAR_API}/api/v1/dashboard/top-categories?window=24h&limit=5" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

### 6.3 获取告警趋势

```bash
echo "=== 获取最近 24 小时趋势 ==="
curl -s "${SOAR_API}/api/v1/dashboard/trend?hours=24" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 获取最近 7 天趋势 ==="
curl -s "${SOAR_API}/api/v1/dashboard/trend?hours=168" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

---

## 7. 审计日志

### 7.1 查询审计日志

```bash
#!/bin/bash
# audit_example.sh - 审计日志示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 查询最近审计日志 ==="
curl -s "${SOAR_API}/api/v1/audit?page=1&page_size=50" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按操作类型过滤：审批决策 ==="
curl -s "${SOAR_API}/api/v1/audit?action=approve&page_size=50" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 按时间范围过滤 ==="
START_TS=$(date -d "7 days ago" +%s)
END_TS=$(date +%s)
curl -s "${SOAR_API}/api/v1/audit?start_ts=${START_TS}&end_ts=${END_TS}&page_size=100" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 全文搜索 ==="
curl -s "${SOAR_API}/api/v1/audit?q=malware&page_size=50" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

### 7.2 导出审计日志

```bash
echo "=== 导出为 CSV ==="
curl -s "${SOAR_API}/api/v1/audit/export?format=csv&start_ts=${START_TS}" \
  -H "Authorization: Bearer ${TOKEN}" \
  -o audit_export.csv

echo "=== 导出为 JSON ==="
curl -s "${SOAR_API}/api/v1/audit/export?format=json&start_ts=${START_TS}" \
  -H "Authorization: Bearer ${TOKEN}" \
  -o audit_export.json
```

---

## 8. 告警采集

### 8.1 Webhook 推送告警

#### curl

```bash
#!/bin/bash
SOAR_API="http://localhost:8000"

echo "=== 推送 MDE 告警 ==="
curl -s -X POST "${SOAR_API}/api/v1/ingest/webhook/mde" \
  -H "Content-Type: application/json" \
  -d '{
    "alertId": "da637370718981685665_2007986469",
    "machineId": "machine-001",
    "severity": "High",
    "category": "Malware",
    "title": "Suspicious process detected",
    "description": "A suspicious process was detected on the endpoint",
    "timestamp": "2026-04-25T10:30:00Z",
    "src_ip": "192.168.1.100",
    "dst_ip": "10.0.0.1",
    "user": "john.doe",
    "hostname": "WORKSTATION-001"
  }' | jq .

echo ""
echo "=== 推送 FortiGate 告警 ==="
curl -s -X POST "${SOAR_API}/api/v1/ingest/webhook/fortigate" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "utm",
    "subtype": "malware",
    "severity": "high",
    "src_ip": "1.2.3.4",
    "dst_ip": "10.0.1.50",
    "action": "blocked",
    "timestamp": "2026-04-25T11:00:00Z"
  }' | jq .
```

#### Python httpx

```python
import asyncio
import httpx

async def ingest_alert(source: str, payload: dict) -> dict:
    async with httpx.AsyncClient(base_url="http://localhost:8000", timeout=10.0) as client:
        resp = await client.post(
            f"/api/v1/ingest/webhook/{source}",
            json=payload
        )
        resp.raise_for_status()
        return resp.json()

async def main():
    result = await ingest_alert("mde", {
        "alertId": "test-001",
        "machineId": "machine-001",
        "severity": "High",
        "category": "Malware",
        "title": "Suspicious process detected",
        "timestamp": "2026-04-25T10:30:00Z",
        "src_ip": "192.168.1.100",
        "hostname": "WORKSTATION-001"
    })
    print(f"Alert accepted: {result['data']['alert_id']}")

asyncio.run(main())
```

#### JavaScript fetch

```javascript
async function ingestAlert(source, payload) {
  const resp = await fetch(`http://localhost:8000/api/v1/ingest/webhook/${source}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  if (!resp.ok) throw new Error(`Ingest failed: ${resp.status}`);
  const data = await resp.json();
  return data;
}

const result = await ingestAlert('mde', {
  alertId: 'test-001',
  machineId: 'machine-001',
  severity: 'High',
  category: 'Malware',
  title: 'Suspicious process detected',
  timestamp: '2026-04-25T10:30:00Z',
  src_ip: '192.168.1.100',
  hostname: 'WORKSTATION-001'
});
console.log(`Alert accepted: ${result.data.alert_id}`);
```

响应示例：
```json
{
  "code": 200,
  "data": {
    "status": "accepted",
    "alert_id": "7b3f2a14-5c9e-4e3b-8f15-0d1a3e7b2c45",
    "received_at": "2026-04-25T10:30:05Z"
  }
}
```

---

## 9. 连接器管理

### 9.1 查看连接器状态

```bash
#!/bin/bash
# connectors_example.sh - 连接器管理示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 查看所有连接器 ==="
curl -s "${SOAR_API}/api/v1/connectors" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

响应示例：
```json
{
  "code": 200,
  "data": {
    "items": [
      {
        "source_name": "mde",
        "source_type": "webhook",
        "status": "online",
        "last_received_at": "2026-04-25T09:59:55Z",
        "alert_count_24h": 3200,
        "error_message": null
      },
      {
        "source_name": "fortigate-hq",
        "source_type": "syslog",
        "status": "offline",
        "last_received_at": "2026-04-25T02:10:00Z",
        "alert_count_24h": 0,
        "error_message": "no packets received in 8h"
      }
    ]
  }
}
```

---

## 10. 配置向导

### 10.1 首次部署配置流程

```bash
#!/bin/bash
# config_wizard_example.sh - 首次部署配置示例

TOKEN="your_token_here"
SOAR_API="http://localhost:8000"

echo "=== 1. 获取向导状态 ==="
curl -s "${SOAR_API}/api/v1/config-wizard/state" \
  -H "Authorization: Bearer ${TOKEN}" | jq .

echo ""
echo "=== 2. 配置数据源 ==="
curl -s -X POST "${SOAR_API}/api/v1/config-wizard/step/data-sources" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '[
    {
      "name": "mde",
      "type": "webhook",
      "endpoint": "https://soar.example.com/api/v1/ingest/webhook/mde",
      "enabled": true
    },
    {
      "name": "fortigate",
      "type": "syslog",
      "endpoint": "syslog://0.0.0.0:514",
      "enabled": true
    }
  ]' | jq .

echo ""
echo "=== 3. 配置降噪规则 ==="
curl -s -X POST "${SOAR_API}/api/v1/config-wizard/step/denoise-rules" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '[
    {
      "name": "内部扫描器白名单",
      "expression": "src_ip in [\"10.0.1.100\", \"10.0.1.101\"]",
      "action": "suppress",
      "confidence": 1.0,
      "enabled": true
    },
    {
      "name": "高频噪声抑制",
      "expression": "count > 100",
      "action": "suppress",
      "confidence": 0.9,
      "enabled": true
    }
  ]' | jq .

echo ""
echo "=== 4. 配置通知渠道 ==="
curl -s -X POST "${SOAR_API}/api/v1/config-wizard/step/notifications" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '[
    {
      "name": "security-team-email",
      "type": "email",
      "target": "security-team@example.com",
      "severity_min": "medium"
    },
    {
      "name": "wechat-alerts",
      "type": "wechat",
      "target": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxx",
      "severity_min": "high"
    }
  ]' | jq .

echo ""
echo "=== 5. 配置审批阈值 ==="
curl -s -X POST "${SOAR_API}/api/v1/config-wizard/step/thresholds" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "auto_threshold": 0.85,
    "approve_severity": ["High", "Critical"]
  }' | jq .

echo ""
echo "=== 6. 完成配置向导 ==="
curl -s -X POST "${SOAR_API}/api/v1/config-wizard/finish" \
  -H "Authorization: Bearer ${TOKEN}" | jq .
```

---

## 11. 调试工具（Admin only）

### 11.1 测试字段映射

```bash
#!/bin/bash
# debug_example.sh - 调试工具示例

TOKEN="your_admin_token_here"
SOAR_API="http://localhost:8000"

echo "=== 测试 MDE 字段映射 ==="
curl -s -X POST "${SOAR_API}/api/v1/debug/field-mapping" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "source": "mde",
    "raw": {
      "alertId": "test-123",
      "severity": "High",
      "title": "Test Alert",
      "timestamp": "2026-04-25T12:00:00Z",
      "machineDnsName": "test-host",
      "userName": "test-user",
      "remoteIP": "192.168.1.100"
    }
  }' | jq .
```

### 11.2 降噪流程重放

```bash
echo "=== 重放降噪流程 ==="
curl -s -X POST "${SOAR_API}/api/v1/debug/replay" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "alert": {
      "id": "test-alert-1",
      "source": "mde",
      "severity": "High",
      "src_ip": "1.2.3.4",
      "hostname": "test-host",
      "timestamp": "2026-04-25T12:00:00Z"
    }
  }' | jq .
```

### 11.3 规则测试

```bash
echo "=== 测试降噪规则 ==="
curl -s -X POST "${SOAR_API}/api/v1/debug/rule-test" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "rule": {
      "name": "测试规则",
      "expression": "severity == High and src_ip.startswith(\"1.2.\")",
      "action": "suppress"
    },
    "samples": [
      {"severity": "High", "src_ip": "1.2.3.4", "expected": true},
      {"severity": "Medium", "src_ip": "1.2.3.4", "expected": false},
      {"severity": "High", "src_ip": "5.6.7.8", "expected": false}
    ]
  }' | jq .
```

---

## 12. Python SDK 示例

### 12.1 基础使用

```python
#!/usr/bin/env python3
"""soar_client.py - SOAR API Python 客户端示例"""

import requests
import json
from typing import Optional


class SOARClient:
    """轻量化 SOAR API 客户端"""

    def __init__(self, base_url: str, token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.session = requests.Session()
        if token:
            self.session.headers.update({"Authorization": f"Bearer {token}"})

    def login(self, username: str, password: str) -> dict:
        """用户登录"""
        resp = self.session.post(
            f"{self.base_url}/api/v1/auth/login",
            json={"username": username, "password": password}
        )
        resp.raise_for_status()
        data = resp.json()
        self.token = data["data"]["access_token"]
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        return data

    def get_alerts(self, page: int = 1, page_size: int = 50,
                   severity: Optional[str] = None, **kwargs) -> dict:
        """获取告警列表"""
        params = {"page": page, "page_size": page_size}
        if severity:
            params["severity"] = severity
        params.update(kwargs)
        resp = self.session.get(f"{self.base_url}/api/v1/alerts", params=params)
        resp.raise_for_status()
        return resp.json()

    def get_alert(self, alert_id: str) -> dict:
        """获取告警详情"""
        resp = self.session.get(f"{self.base_url}/api/v1/alerts/{alert_id}")
        resp.raise_for_status()
        return resp.json()

    def get_incidents(self, page: int = 1, page_size: int = 50,
                      status: Optional[str] = None) -> dict:
        """获取事件列表"""
        params = {"page": page, "page_size": page_size}
        if status:
            params["status"] = status
        resp = self.session.get(f"{self.base_url}/api/v1/incidents", params=params)
        resp.raise_for_status()
        return resp.json()

    def approve(self, approval_ids: list[str], comment: str = "") -> dict:
        """批准处置任务"""
        resp = self.session.post(
            f"{self.base_url}/api/v1/approvals/decide",
            json={"ids": approval_ids, "decision": "approved", "comment": comment}
        )
        resp.raise_for_status()
        return resp.json()

    def reject(self, approval_ids: list[str], comment: str = "") -> dict:
        """拒绝处置任务"""
        resp = self.session.post(
            f"{self.base_url}/api/v1/approvals/decide",
            json={"ids": approval_ids, "decision": "rejected", "comment": comment}
        )
        resp.raise_for_status()
        return resp.json()

    def get_dashboard_summary(self, window: str = "24h") -> dict:
        """获取看板统计"""
        resp = self.session.get(
            f"{self.base_url}/api/v1/dashboard/summary",
            params={"window": window}
        )
        resp.raise_for_status()
        return resp.json()

    def ingest_alert(self, source: str, payload: dict) -> dict:
        """推送告警"""
        resp = self.session.post(
            f"{self.base_url}/api/v1/ingest/webhook/{source}",
            json=payload
        )
        resp.raise_for_status()
        return resp.json()


# 使用示例
if __name__ == "__main__":
    client = SOARClient("http://localhost:8000")

    # 登录
    client.login("admin", "admin123")

    # 获取告警
    alerts = client.get_alerts(severity="High", page_size=10)
    print(f"High 严重级告警数: {alerts['data']['total']}")

    # 获取看板统计
    summary = client.get_dashboard_summary("24h")
    print(f"24h 总告警数: {summary['data']['total_alerts']}")
    print(f"降噪率: {summary['data']['suppression_rate']:.2%}")

    # 推送测试告警
    result = client.ingest_alert("mde", {
        "alertId": "test-001",
        "severity": "High",
        "title": "Test Alert",
        "timestamp": "2026-04-25T12:00:00Z"
    })
    print(f"告警已接收: {result['data']['alert_id']}")
```

### 12.2 批量审批脚本

```python
#!/usr/bin/env python3
"""batch_approve.py - 批量审批脚本"""

import sys
from soar_client import SOARClient


def main():
    client = SOARClient("http://localhost:8000")
    client.login("admin", "admin123")

    # 获取所有待审批任务
    pending = client.session.get(
        f"{client.base_url}/api/v1/approvals",
        params={"status": "pending", "page_size": 100}
    ).json()

    items = pending.get("data", {}).get("items", [])
    if not items:
        print("没有待审批任务")
        return

    print(f"发现 {len(items)} 个待审批任务:")
    for item in items:
        print(f"  - {item['id']}: {item['action_type']} -> {item['target']}")

    # 确认批量批准
    approval_ids = [item["id"] for item in items]

    print(f"\n批量批准 {len(approval_ids)} 个任务...")
    result = client.approve(approval_ids, comment="批量通过低风险告警")

    print(f"成功: {result['data']['succeeded']}")
    print(f"失败: {result['data']['failed']}")


if __name__ == "__main__":
    main()
```

---

## 14. 完整场景示例：从告警到处置

> 场景：接收一条 MDE 钓鱼邮件告警 → 查询 → 申请审批 → 审批执行 → 审计记录

### 14.1 Python httpx 完整脚本

```python
import asyncio
import httpx

SOAR_BASE = "http://localhost:8000"
USERNAME = "admin"
PASSWORD = "admin123"


async def main():
    async with httpx.AsyncClient(base_url=SOAR_BASE, timeout=30.0) as client:

        # Step 1: 登录
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"username": USERNAME, "password": PASSWORD}
        )
        login_resp.raise_for_status()
        token = login_resp.json()["data"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        print(f"[1] 登录成功: {token[:20]}...")

        # Step 2: 推送测试告警
        ingest_resp = await client.post(
            "/api/v1/ingest/webhook/mde",
            json={
                "alertId": "phish-test-001",
                "machineId": "workstation-042",
                "severity": "High",
                "category": "Phishing",
                "title": "Suspicious phishing email detected",
                "timestamp": "2026-04-26T10:00:00Z",
                "src_ip": "203.0.113.50",
                "hostname": "WORKSTATION-042",
                "username": "bob.chen"
            }
        )
        ingest_resp.raise_for_status()
        alert_id = ingest_resp.json()["data"]["alert_id"]
        print(f"[2] 告警已接收: {alert_id}")

        # Step 3: 查询告警列表，等待归一化（异步，间隔 2s 重试）
        for attempt in range(5):
            await asyncio.sleep(2)
            alerts_resp = await client.get(
                "/api/v1/alerts",
                params={"page": 1, "page_size": 50},
                headers=headers
            )
            alerts_resp.raise_for_status()
            items = alerts_resp.json()["data"]["items"]
            matched = [a for a in items if a["id"] == alert_id]
            if matched:
                alert = matched[0]
                print(f"[3] 告警详情: severity={alert['severity']}, "
                      f"disposition={alert['disposition']}")
                break
        else:
            print("[3] 告警未归一化（2s 内未就绪）")

        # Step 4: 查询关联事件
        if alert.get("related_incident_id"):
            incident_id = alert["related_incident_id"]
            incident_resp = await client.get(
                f"/api/v1/incidents/{incident_id}",
                headers=headers
            )
            incident_resp.raise_for_status()
            incident = incident_resp.json()["data"]
            print(f"[4] 关联事件: severity={incident['severity']}, "
                  f"status={incident['status']}")
            if incident.get("pending_approvals"):
                approval_id = incident["pending_approvals"][0]["id"]
                # Step 5: 审批通过
                approve_resp = await client.post(
                    f"/api/v1/incidents/{incident_id}/approve",
                    headers=headers,
                    json={"approval_id": approval_id, "reason": "确认为钓鱼邮件"}
                )
                approve_resp.raise_for_status()
                print(f"[5] 审批已提交: {approve_resp.json()['data']['status']}")

        # Step 6: 验证执行历史
        detail_resp = await client.get(
            f"/api/v1/alerts/{alert_id}",
            headers=headers
        )
        detail_resp.raise_for_status()
        detail = detail_resp.json()["data"]
        if detail.get("execution_history"):
            exec_entry = detail["execution_history"][-1]
            print(f"[6] 执行结果: status={exec_entry['status']}")

        # Step 7: 查询审计日志
        audit_resp = await client.get(
            "/api/v1/audit/logs",
            params={"page": 1, "page_size": 10},
            headers=headers
        )
        audit_resp.raise_for_status()
        audit_items = audit_resp.json()["data"]["items"]
        soar_audit = [a for a in audit_items
                       if a.get("action_type") in ("approve", "execute")]
        print(f"[7] 审计记录数: {len(soar_audit)}")

asyncio.run(main())
```

### 14.2 JavaScript 完整脚本（Node.js）

```javascript
class SOARClient {
  constructor(baseUrl) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.token = null;
  }

  async login(username, password) {
    const resp = await fetch(`${this.baseUrl}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    if (!resp.ok) throw new Error(`Login failed: ${resp.status}`);
    const data = await resp.json();
    this.token = data.data.access_token;
  }

  async api(method, path, body = null) {
    const opts = {
      method,
      headers: { 'Authorization': `Bearer ${this.token}` }
    };
    if (body) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(`${this.baseUrl}${path}`, opts);
    if (!resp.ok) throw new Error(`${method} ${path} failed: ${resp.status}`);
    return resp.json();
  }

  async ingestAlert(source, payload) {
    return this.api('POST', `/api/v1/ingest/webhook/${source}`, payload);
  }

  async getAlerts(params = {}) {
    const qs = new URLSearchParams(params);
    return this.api('GET', `/api/v1/alerts?${qs}`);
  }

  async getAlert(alertId) {
    return this.api('GET', `/api/v1/alerts/${alertId}`);
  }

  async approve(incidentId, approvalId, reason) {
    return this.api('POST', `/api/v1/incidents/${incidentId}/approve`, {
      approval_id: approvalId, reason
    });
  }

  async getAuditLogs(params = {}) {
    const qs = new URLSearchParams(params);
    return this.api('GET', `/api/v1/audit/logs?${qs}`);
  }
}

async function main() {
  const client = new SOARClient('http://localhost:8000');
  await client.login('admin', 'admin123');
  console.log('[1] Logged in');

  // Step 2: Push alert
  const ingest = await client.ingestAlert('mde', {
    alertId: 'phish-test-001',
    machineId: 'workstation-042',
    severity: 'High',
    category: 'Phishing',
    title: 'Suspicious phishing email detected',
    timestamp: '2026-04-26T10:00:00Z',
    src_ip: '203.0.113.50',
    hostname: 'WORKSTATION-042',
    username: 'bob.chen'
  });
  console.log(`[2] Alert accepted: ${ingest.data.alert_id}`);

  // Step 3: Wait for normalization, then get detail
  await new Promise(r => setTimeout(r, 2000));
  const alerts = await client.getAlerts({ page: 1, page_size: 50 });
  const alert = alerts.data.items.find(a => a.id === ingest.data.alert_id);
  if (alert) {
    console.log(`[3] Alert: severity=${alert.severity}, disposition=${alert.disposition}`);
  }

  // Step 4: Approve if pending
  if (alert?.related_incident_id) {
    const detail = await client.getAlert(alert.id);
    if (detail.data.pending_approvals?.length > 0) {
      const approvalId = detail.data.pending_approvals[0].id;
      const result = await client.approve(
        alert.related_incident_id,
        approvalId,
        'Confirmed phishing, approve block'
      );
      console.log(`[4] Approved: ${result.data.status}`);
    }
  }

  // Step 5: Check audit
  const audit = await client.getAuditLogs({ page: 1, page_size: 10 });
  console.log(`[5] Audit entries: ${audit.data.total}`);
}

main().catch(err => console.error('Error:', err.message));
```

---

## 13. 错误处理

### 13.1 错误码说明

| HTTP 状态码 | code | 说明 | 处理建议 |
|-------------|------|------|----------|
| 401 | 110001 | Token 缺失或无效 | 重新登录获取 Token |
| 403 | 110002 | 权限不足 | 检查用户角色 |
| 404 | 100002 | 资源不存在 | 检查 ID 是否正确 |
| 422 | 100001 | 参数校验失败 | 检查请求参数格式 |
| 429 | 100004 | 请求过于频繁 | 等待后重试 |
| 500 | - | 服务器内部错误 | 查看服务端日志 |

### 13.2 错误处理示例

```python
import requests
from requests.exceptions import HTTPError


def safe_api_call(func):
    """API 调用错误处理装饰器"""
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except HTTPError as e:
            if e.response.status_code == 401:
                print("认证失败，请重新登录")
                raise
            elif e.response.status_code == 403:
                print("权限不足")
                raise
            elif e.response.status_code == 429:
                print("请求过于频繁，等待重试...")
                import time
                time.sleep(int(e.response.headers.get("Retry-After", 60)))
                return func(*args, **kwargs)
            else:
                print(f"API 错误: {e}")
                raise
        except Exception as e:
            print(f"未知错误: {e}")
            raise
    return wrapper


@safe_api_call
def get_alerts_safe(client, **kwargs):
    return client.get_alerts(**kwargs)
```

---

**【文档Agent】创建 2026-04-25**

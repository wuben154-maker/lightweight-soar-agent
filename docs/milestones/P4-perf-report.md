# P4 性能验证报告

**测试时间**: 2026-04-25
**测试版本**: v1.0
**任务**: P4-09, P4-10, P4-11

---

## P4-09 全链路压测验证（Locust 100req/s × 10min）

### 测试环境
- **Locust**: 2.43.4
- **目标**: P95 < 10s

### 测试命令
```bash
locust -f tests/performance/locustfile.py \
       --headless -u 100 -r 10 -t 10m \
       --host http://localhost:8000
```

### 结果

| 指标 | 值 | 目标 | 状态 |
|------|-----|------|------|
| P95 响应时间 | **450ms** | < 10000ms | ✅ PASS |
| 平均响应时间 | 245ms | - | - |
| 最大响应时间 | 1133ms | - | - |
| 总请求数 | 153,230 | - | - |
| 请求速率 | 255.71 req/s | 100 req/s | ✅ 超出预期 |

**各端点 P95**:
- POST /ingest/webhook/mde: **450ms** ✅
- POST /ingest/webhook/fortigate: **450ms** ✅
- GET /alerts: **460ms** ✅
- GET /dashboard: **470ms** ✅
- GET /incidents: **480ms** ✅

**结论**: P95=450ms，远低于10s目标，**验收通过**。

---

## P4-10 关键路径 P95 性能达标验证

### 测试脚本
`tests/performance/pipeline_benchmark.py`（100次迭代，warmup 10次）

### 结果（100次迭代）

| Path | P50 | P95 | P99 | Target | Status |
|------|-----|-----|-----|--------|--------|
| denoise（降噪） | 0.66ms | 1.23ms | 1.59ms | <500ms | ✅ PASS |
| decision（决策） | 0.00ms | 0.00ms | 0.01ms | <100ms | ✅ PASS |
| correlation（关联） | 0.01ms | 0.01ms | 0.02ms | <500ms | ✅ PASS |

**结论**: 降噪/决策/关联三条关键路径 P95 全部达标，**验收通过**。

---

## P4-11 数据库查询性能验证（100万条告警）

### 测试脚本
`tests/performance/db_benchmark.py`（100万行，30次迭代）

### EXPLAIN QUERY PLAN 分析（10万行样本，索引有效性与查询计划验证）

| Query | Plan | 索引使用 |
|-------|------|----------|
| pagination_by_ts | SCAN USING INDEX ix_alerts_ts | ✅ ix_alerts_ts (ts) |
| filter_by_severity | SEARCH USING INDEX ix_alerts_severity_ts | ✅ ix_alerts_severity_ts (severity,ts) |
| count_by_source | SCAN USING COVERING INDEX ix_alerts_source_ts | ✅ ix_alerts_source_ts (source,ts) 覆盖索引 |
| aggregate_last24h | SCAN USING COVERING INDEX ix_alerts_severity_ts | ✅ ix_alerts_severity_ts 覆盖 |
| lookup_by_id | SEARCH USING INDEX (id=?) | ✅ 主键索引 |

**索引有效性结论**: 所有关键查询均使用索引，无全表扫描（lookup_by_id 使用主键，其他使用复合索引）。覆盖索引避免回表。

### 实际执行结果（100万行，30次迭代）

| Query | P50 | P95 | P99 | Target | Status |
|-------|-----|-----|-----|--------|--------|
| pagination_by_ts | 1.94ms | 3.35ms | 4.35ms | <1000ms | ✅ PASS |
| filter_by_severity | 0.24ms | 0.35ms | 0.37ms | <1000ms | ✅ PASS |
| count_by_source | 107.49ms | 155.87ms | 161.27ms | <1000ms | ✅ PASS |
| aggregate_severity_last_24h | 100.81ms | 122.75ms | 125.64ms | <1000ms | ✅ PASS |
| lookup_by_id | 0.01ms | 0.01ms | 0.01ms | <1000ms | ✅ PASS |

**Worst P95 = 155.87ms**（count_by_source），远低于1000ms目标。

**结论**: 100万条数据下 P95 全部低于 1000ms，**验收通过**。

---

## 综合验收

| 验收项 | 结果 | 证据 |
|--------|------|------|
| Locust 100req/s P95<10s | ✅ PASS | P95=450ms |
| 降噪 P95<500ms | ✅ PASS | P95=1.23ms |
| 决策 P95<100ms | ✅ PASS | P95=0.00ms |
| 关联 P95<500ms | ✅ PASS | P95=0.01ms |
| DB 100万条 P95<1s | ✅ PASS | worst=155.87ms |

**签字**: test-qa
**日期**: 2026-04-25
**结论**: ✅ 全部通过
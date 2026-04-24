# SOAR V1 测试报告

【测试Agent·测试与质量】

**报告版本**: v{VERSION}  |  **生成时间**: {GEN_DATE}  |  **测试环境**: {ENV}
**代码版本**: {GIT_SHA}  |  **Python**: {PY_VER}  |  **OS**: {OS}

---

## 1. 用例总览

| 层级 | 模块 | 用例数 | 通过 | 失败 | 跳过(待实现) | 覆盖率 |
|------|------|------:|----:|----:|-----------:|------:|
| 单元 | 采集 ingest       |       |     |     |           |       |
| 单元 | 归一 normalize    |       |     |     |           |       |
| 单元 | 降噪 denoise      |       |     |     |           |       |
| 单元 | 事件 incident     |       |     |     |           |       |
| 单元 | 处置 response     |       |     |     |           |       |
| 单元 | 审计 audit        |       |     |     |           |       |
| 单元 | 安全 security     |       |     |     |           |       |
| 单元 | API               |       |     |     |           |       |
| 单元 | core 基础         |       |     |     |           |       |
| 集成 | e2e_flow          |       |     |     |           |       |
| 集成 | database          |       |     |     |           |       |
| 集成 | approval_flow     |       |     |     |           |       |
| 性能 | locust ingest     |       |     |     |           |       |
| 性能 | db_benchmark      |       |     |     |           |       |
| **合计** |              |       |     |     |           |       |

SRS 用例最低配额执行校验:
- 采集 ≥ 50: [ ]
- 降噪 ≥ 30: [ ]
- 处置 ≥ 20: [ ]
- 安全 ≥ 15: [ ]
- Web UI/API ≥ 20: [ ]

---

## 2. 覆盖率报告 (pytest-cov)

```
命令: pytest --cov=app --cov=core --cov=connectors --cov=executors --cov-report=term-missing
```

| 包 / 模块 | 语句 | 覆盖 | 遗漏 | 覆盖率 |
|----------|----:|----:|----:|------:|
| app.ingest        |  |  |  |  % |
| app.normalize     |  |  |  |  % |
| app.denoise       |  |  |  |  % |
| app.incident      |  |  |  |  % |
| app.response      |  |  |  |  % |
| app.audit         |  |  |  |  % |
| app.api           |  |  |  |  % |
| core              |  |  |  |  % |
| connectors        |  |  |  |  % |
| executors         |  |  |  |  % |
| **TOTAL**         |  |  |  |  % |

**质量门禁**: 总覆盖率 ≥ 80% — {PASS/FAIL}

---

## 3. 功能验收追溯矩阵

| SRS 验收项 | 测试用例 | 结果 |
|-----------|---------|:----:|
| Webhook 202 + <100ms | `test_api.py::TestWebhookEndpoint::test_webhook_returns_202`, `test_webhook_response_under_100ms` |  |
| Syslog RFC3164/5424/CEF 解析 | `test_ingest.py::TestSyslogParser::*`, `test_syslog_parse_rfc5424`, `..rfc3164`, `..cef` |  |
| MDE/FortiGate 字段映射 (≥50 样本) | `test_ingest.py::TestAdapterFieldMapping::*`, `test_normalize.py::*` |  |
| 畸形 JSON/缺失字段不崩溃 | `test_ingest.py::test_webhook_tolerates_malformed_json`, `test_syslog_parse_unknown_line_does_not_crash` |  |
| 原始告警完整存储 | `test_ingest.py::test_webhook_accepts_json_payload` (assert raw_payload) |  |
| 5-min 去重窗口 | `test_denoise.py::test_dedup_within_window` |  |
| 白名单 -> suppressed | `test_denoise.py::test_whitelist_scanner_ip_suppresses` |  |
| 5 种攻击链识别 | `test_incident.py::test_full_kill_chain_detected`, `test_attack_pattern_library_has_five` |  |
| 严重级重算 (critical<5%) | `test_denoise.py::test_severity_recalc_*` |  |
| 处置决策 4 类全覆盖 | `test_denoise.py` + `noise_samples.json` 预期决策映射 |  |
| 4 类执行器调用 | `test_response.py::test_firewall_*`, `test_edr_*`, `test_webhook_*`, `test_notification_*` |  |
| 内部 IP 封禁 100% 阻止 | `test_response.py::test_firewall_block_internal_ip_needs_approval` |  |
| 服务账号禁用 100% 阻止 | `test_response.py::test_edr_service_account_blocked`, `..admin_account_blocked` |  |
| 系统进程结束 100% 阻止 | `test_response.py::test_edr_kill_critical_process_blocked` |  |
| 自动回滚 (30 min) | `test_response.py::test_auto_rollback_triggers_after_window` |  |
| 试运行模式 | `test_response.py::test_dry_run_mode_does_not_execute` |  |
| 审批流 (创建/批/拒/超时) | `test_response.py::test_approval_*`, `integration/test_approval_flow.py` |  |
| 401 未授权 | `test_security.py::TestJWT::*`, `TestHttpAuth::test_missing_token_returns_401` |  |
| 403 权限不足 | `test_security.py::test_require_admin_denied_for_analyst` |  |
| 429 速率限制 | `test_security.py::TestRateLimit::test_exceeds_limit` |  |
| 审计日志不可篡改 | `test_audit.py::test_audit_write_failure_raises_to_block_action`, `integration/test_database.py` |  |
| 统一响应 {code/msg/data/trace_id} | `test_api.py::TestEnvelopeContract::*` |  |
| 分页查询 | `test_api.py::TestPagination::*` |  |
| 看板指标准确 | `test_api.py::TestDashboardMetrics::*` |  |

---

## 4. 性能测试结果

### 4.1 告警接收吞吐 (Locust)

**目标**: 100 req/s, 持续 10 分钟, P95 < 10 s

| 场景 | 并发用户 | RPS | 平均 (ms) | P50 (ms) | P95 (ms) | P99 (ms) | 失败率 |
|------|--------:|----:|--------:|--------:|--------:|--------:|------:|
| POST /ingest/webhook/mde        |  |  |  |  |  |  |  % |
| POST /ingest/webhook/fortigate  |  |  |  |  |  |  |  % |
| GET  /dashboard                 |  |  |  |  |  |  |  % |
| GET  /alerts                    |  |  |  |  |  |  |  % |

**SLA 门禁**: P95 < 10 000 ms — {PASS/FAIL}

### 4.2 数据库查询 benchmark

**目标**: 100 万条数据下 P95 < 1 s

| 查询 | P50 (ms) | P95 (ms) | P99 (ms) |
|------|--------:|--------:|--------:|
| pagination_by_ts        |  |  |  |
| filter_by_severity      |  |  |  |
| count_by_source         |  |  |  |
| aggregate_severity_24h  |  |  |  |
| lookup_by_id            |  |  |  |

**SLA 门禁**: 最坏 P95 < 1000 ms — {PASS/FAIL}

### 4.3 降噪处理延迟

**目标**: P50 < 100 ms, P95 < 500 ms, P99 < 1 s

| 指标 | 实测 | SLA | 结果 |
|------|----:|----:|:---:|
| P50 (ms) |  | 100 |   |
| P95 (ms) |  | 500 |   |
| P99 (ms) |  | 1000 |  |

来源: `test_denoise.py::test_engine_pipeline_p95_under_200ms` 等.

### 4.4 Web UI 首屏

**目标**: < 2 s

| 页面 | 首屏 (ms) | 结果 |
|------|--------:|:---:|
| /dashboard |  |  |
| /alerts    |  |  |
| /incidents |  |  |

---

## 5. BUG 跟踪表

| 编号 | 严重度 | 模块 | 标题 | 复现步骤 | 期望 | 实际 | 状态 | 指派 |
|-----|:----:|------|------|---------|------|------|:----:|------|
| BUG-001 |  |  |  |  |  |  |  |  |
| BUG-002 |  |  |  |  |  |  |  |  |

严重度定义: Blocker / Critical / Major / Minor / Trivial.

---

## 6. 结论与放行建议

- **质量门禁 总判定**: {PASS/FAIL}
- **未覆盖 SRS 点**:
- **阻塞 bug 数量**:
- **放行建议**: {放行 / 有条件放行 / 打回}
- **遗留风险**:

签名: 【测试Agent·测试与质量】  日期: {GEN_DATE}

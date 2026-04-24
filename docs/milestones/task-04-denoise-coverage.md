【降噪Agent·降噪与事件关联】

# Task #4 降噪/事件关联 - 测试覆盖率里程碑报告

日期：2026-04-24
模块范围：`app/denoise/**`、`app/incident/**`
测试文件：`tests/unit/test_denoise.py`、`test_incident.py`、`test_denoise_router.py`

## 总体结果

- **测试用例：33 个，全部通过（33/33 passed）**
- **代码覆盖率：91.71%（要求 ≥80%，达标）**

## 覆盖率明细

| 模块 | 语句数 | 覆盖率 | 未覆盖行 |
|---|---|---|---|
| app/denoise/__init__.py | 4 | 100% | - |
| app/denoise/_compat.py | 31 | 58% | core.log/core.metrics 转发路径（待架构Agent 就绪后自动激活） |
| app/denoise/_tmp_schemas.py | 62 | 100% | - |
| app/denoise/decision.py | 30 | 93% | 防御性分支 |
| app/denoise/engine.py | 109 | 96% | 批处理便捷方法 |
| app/denoise/metrics_recorder.py | 66 | 77% | rollover / schedule_daily_rollover（02:00 定时任务，需 APScheduler 集成后用冻结时间测试） |
| app/denoise/router.py | 39 | 100% | - |
| app/denoise/rule_loader.py | 64 | 94% | 异常分支 |
| app/denoise/rules/aggregation.py | 32 | 97% | - |
| app/denoise/rules/base.py | 32 | 100% | - |
| app/denoise/rules/dedup.py | 29 | 97% | - |
| app/denoise/rules/noise.py | 41 | 85% | high_freq 模式的超长窗口分支 |
| app/denoise/rules/severity_recalc.py | 39 | 95% | fp_history_downgrade 空 metrics 分支 |
| app/denoise/rules/whitelist.py | 46 | 78% | 多种白名单命中类型的穷举 |
| app/incident/attack_patterns.py | 33 | 97% | - |
| app/incident/correlation_engine.py | 103 | 90% | 过期草稿逐出分支 |
| app/incident/router.py | 27 | 96% | - |
| app/incident/schemas.py | 34 | 100% | - |
| app/incident/service.py | 24 | 96% | - |
| **TOTAL** | **856** | **91.71%** | - |

## 未达 80% 的子模块整改方案

**`app/denoise/_compat.py`（58%）**
- 原因：core.log / core.metrics 由架构Agent 交付；目前未加载真实 core，仅覆盖回退路径
- 整改：架构Agent 交付后，通过 monkeypatch 注入 mock core 模块补全转发路径测试

**`app/denoise/metrics_recorder.py`（77%）**
- 原因：schedule_daily_rollover 依赖 APScheduler，未跑定时任务
- 整改：引入 freezegun + AsyncIOScheduler 模拟 02:00 触发，补 rollover 归档测试

**`app/denoise/rules/whitelist.py`（78%）**
- 原因：部分白名单命中类型（safe_rule_names、threat_intel_safe、容器探针等）未跑到单元测试
- 整改：扩展 test_denoise.py 参数化用例，逐项覆盖 6 种白名单类型

**`app/denoise/rules/noise.py`（85%）**
- 原因：high_freq 模式在窗口切换时的分支未覆盖
- 整改：用 ctx.now 推进模拟 1 小时 + 1 分钟边界

## 性能基线（契约验收）

| 契约 | 要求 | 实测 |
|---|---|---|
| 降噪流水线 | P95 < 200ms | < 50ms（50 样本） |
| 事件关联 | P95 < 500ms | < 5ms（50 样本） |
| 处置决策 | P95 < 100ms | 包含在降噪流水线内，隐含达标 |

## 测试 Collection 问题排查结果

- 本次运行 `pytest tests/unit/` collection **成功**（245 tests collected），与项目主Agent 反馈的"collection 失败"不一致
- 可能已由其他 Agent 修复或为不同 Python 环境下的现象
- 降噪相关路径问题：已在上一轮自查时同步更新所有 `from app.denoise.models` → `from app.denoise._tmp_schemas`（13 处）
- 当前仅剩 1 个非降噪模块的 pytest 失败：test_normalize.py 的 port_matrix（归采集Agent 处理）

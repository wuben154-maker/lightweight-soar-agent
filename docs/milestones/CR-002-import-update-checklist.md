# CR-002 Import更新清单

**任务**: 降噪_tmp_schemas.py迁移  
**方案**: 方案A（最小化迁移）- 重命名去掉_tmp前缀  
**责任**: 降噪Agent  
**时间**: 2026-04-25 ~ 2026-04-26  

---

## 一、需要更新的文件清单（14处）

### 1.1 降噪模块内部（9处）

| # | 文件路径 | 当前导入 | 更新后导入 |
|---|---|---|---|
| 1 | `app/denoise/decision.py` | `from app.denoise._tmp_schemas import ActionType, AssetImportance, NormalizedAlert, Severity` | `from app.denoise.schemas import ActionType, AssetImportance, NormalizedAlert, Severity` |
| 2 | `app/denoise/engine.py` | `from app.denoise._tmp_schemas import ActionType, DenoiseResult, NormalizedAlert, RuleHit, Severity` | `from app.denoise.schemas import ActionType, DenoiseResult, NormalizedAlert, RuleHit, Severity` |
| 3 | `app/denoise/router.py` | `from app.denoise._tmp_schemas import DenoiseResult, NormalizedAlert` | `from app.denoise.schemas import DenoiseResult, NormalizedAlert` |
| 4 | `app/denoise/rules/aggregation.py` | `from app.denoise._tmp_schemas import NormalizedAlert` | `from app.denoise.schemas import NormalizedAlert` |
| 5 | `app/denoise/rules/base.py` | `from app.denoise._tmp_schemas import NormalizedAlert, RuleHit, Severity` | `from app.denoise.schemas import NormalizedAlert, RuleHit, Severity` |
| 6 | `app/denoise/rules/dedup.py` | `from app.denoise._tmp_schemas import NormalizedAlert` | `from app.denoise.schemas import NormalizedAlert` |
| 7 | `app/denoise/rules/noise.py` | `from app.denoise._tmp_schemas import NormalizedAlert` | `from app.denoise.schemas import NormalizedAlert` |
| 8 | `app/denoise/rules/severity_recalc.py` | `from app.denoise._tmp_schemas import AssetImportance, NormalizedAlert, Severity` | `from app.denoise.schemas import AssetImportance, NormalizedAlert, Severity` |
| 9 | `app/denoise/rules/whitelist.py` | `from app.denoise._tmp_schemas import NormalizedAlert` | `from app.denoise.schemas import NormalizedAlert` |

### 1.2 跨模块引用（5处）

| # | 文件路径 | 当前导入 | 更新后导入 |
|---|---|---|---|
| 10 | `app/incident/correlation_engine.py` | `from app.denoise._tmp_schemas import NormalizedAlert, Severity` | `from app.denoise.schemas import NormalizedAlert, Severity` |
| 11 | `app/incident/service.py` | `from app.denoise._tmp_schemas import NormalizedAlert` | `from app.denoise.schemas import NormalizedAlert` |
| 12 | `tests/unit/test_denoise.py` | `from app.denoise._tmp_schemas import ActionType, AssetImportance, DenoiseResult, NormalizedAlert, RuleHit, Severity` | `from app.denoise.schemas import ActionType, AssetImportance, DenoiseResult, NormalizedAlert, RuleHit, Severity` |
| 13 | `tests/unit/test_denoise_router.py` | `from app.denoise._tmp_schemas import DenoiseResult, NormalizedAlert` | `from app.denoise.schemas import DenoiseResult, NormalizedAlert` |
| 14 | `tests/unit/test_incident.py` | `from app.denoise._tmp_schemas import AssetImportance, NormalizedAlert, Severity` | `from app.denoise.schemas import AssetImportance, NormalizedAlert, Severity` |

---

## 二、执行步骤

### 步骤1: 重命名文件（架构Agent确认后）
```bash
# 等待架构Agent确认无重复枚举冲突
mv app/denoise/_tmp_schemas.py app/denoise/schemas.py
```

### 步骤2: 更新schemas.py文件头注释
移除"临时文件说明"，更新为正式模块说明：
```python
"""降噪流水线领域模型。

【降噪Agent·降噪与事件关联】

定义降噪引擎专用的数据结构，包括：
- 告警模型（NormalizedAlert）
- 规则命中记录（RuleHit）
- 降噪结果（DenoiseResult）
- 领域枚举（Severity/AssetImportance/ActionType）
"""
```

### 步骤3: 批量更新import语句（14处）
使用sed批量替换：
```bash
# 降噪模块内部（9处）
find app/denoise -name "*.py" -type f -exec sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' {} \;

# 跨模块引用（5处）
sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' app/incident/correlation_engine.py
sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' app/incident/service.py
sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' tests/unit/test_denoise.py
sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' tests/unit/test_denoise_router.py
sed -i 's/from app\.denoise\._tmp_schemas import/from app.denoise.schemas import/g' tests/unit/test_incident.py
```

### 步骤4: 验证单测全绿
```bash
# 运行降噪相关单测
pytest tests/unit/test_denoise.py -v
pytest tests/unit/test_denoise_router.py -v
pytest tests/unit/test_incident.py -v

# 运行全量单测
pytest tests/unit/ -v
```

### 步骤5: 类型检查
```bash
mypy app/denoise/ --strict
mypy app/incident/ --strict
```

---

## 三、验收标准

- [ ] app/denoise/_tmp_schemas.py已重命名为app/denoise/schemas.py
- [ ] schemas.py文件头注释已更新（移除"临时文件"说明）
- [ ] 14处import语句全部更新为`from app.denoise.schemas import`
- [ ] 降噪单测全绿（test_denoise.py/test_denoise_router.py）
- [ ] 事件关联单测全绿（test_incident.py）
- [ ] 全量单测通过（254+21条）
- [ ] mypy类型检查通过
- [ ] 无遗留_tmp_schemas引用（grep验证）

---

## 四、风险与依赖

### 4.1 依赖项
- **架构Agent确认**：core.models中无重复枚举冲突（Severity/ActionType等）
- **架构Agent确认**：方案A执行细节（是否需要清理core.models重复枚举）

### 4.2 风险
- **低风险**：纯import路径变更，不涉及逻辑修改
- **缓解**：单测全覆盖，类型检查保障

---

## 五、时间表

| 时间 | 里程碑 | 责任人 |
|---|---|---|
| 2026-04-24 | 清单完成 | 降噪Agent ✅ |
| 2026-04-25 上午 | 架构Agent确认 | 架构Agent |
| 2026-04-25 下午 | 执行步骤1~3 | 降噪Agent |
| 2026-04-26 上午 | 执行步骤4~5 | 降噪Agent |
| 2026-04-26 下午 | 验收完成 | 降噪Agent + 测试Agent |

---

**编制**: 降噪Agent  
**日期**: 2026-04-24  
**状态**: ✅ 清单完成，等待架构Agent确认

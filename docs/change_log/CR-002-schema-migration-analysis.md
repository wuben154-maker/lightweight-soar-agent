# CR-002: _tmp_schemas.py 迁移分析

**创建时间**：2026-04-24  
**负责人**：架构Agent  
**硬截止**：2026-05-08（M2-S1）

## 一、迁移范围

### 1.1 临时文件清单

| 文件 | 类数量 | 引用文件数 | 状态 |
|---|---|---|---|
| app/denoise/_tmp_schemas.py | 6个类 | 11个文件 | 待迁移 |
| app/response/_tmp_schemas.py | 13个类 | 12个文件 | 待迁移 |

### 1.2 类型清单

**降噪模块（app/denoise/_tmp_schemas.py）**：
1. Severity (Enum) - 与core.models.SeverityEnum冲突
2. AssetImportance (Enum) - 新类型
3. ActionType (Enum) - 与core.models.DenoiseDecisionEnum语义冲突
4. NormalizedAlert (Model) - 与core.models.NormalizedAlert字段差异大
5. RuleHit (Model) - 新类型
6. DenoiseResult (Model) - 与core.models.DenoiseDecision语义重叠

**处置模块（app/response/_tmp_schemas.py）**：
1. SeverityLevel (Enum) - 与core.models.SeverityEnum重复
2. ApprovalStatus (Enum) - 与core.models.ApprovalStatusEnum重复
3. ExecutionMode (Enum) - 新类型
4. ApproveRequest (Model) - API请求模型
5. BatchApproveRequest (Model) - API请求模型
6. ExecutionModeRequest (Model) - API请求模型
7. ApprovalTaskOut (Model) - API响应模型
8. BatchApproveResult (Model) - API响应模型
9. SuggestedActionOut (Model) - API响应模型
10. ExecutionResultOut (Model) - 与core.models.ExecutionResult重叠
11. RollbackRecordOut (Model) - 新类型
12. ImpactCheckResult (Model) - 与core.models.ImpactAssessment重叠
13. ApprovalTemplateOut (Model) - 新类型

## 二、字段差异分析

### 2.1 降噪模块NormalizedAlert差异

| 字段 | _tmp_schemas | core.models | 兼容性 |
|---|---|---|---|
| 主键 | alert_id: str | alert_id: UUID | ❌ 类型不兼容 |
| 追踪 | trace_id: str | - | ❌ 缺失 |
| 设备类型 | source_type: str | device_type: DeviceTypeEnum | ❌ 字段名+类型不同 |
| 时间戳 | occurred_at: datetime | timestamp: datetime | ❌ 字段名不同 |
| 域名 | dst_domain: str | - | ❌ 缺失 |
| 进程 | process_name: str | - | ❌ 缺失 |
| 置信度 | confidence: float | - | ❌ 缺失 |
| 资产重要性 | asset_importance: AssetImportance | - | ❌ 缺失 |
| 攻击阶段 | attack_stage: str | - | ❌ 缺失 |

**结论**：降噪模块的NormalizedAlert与core.models完全不兼容，必须保留临时版本。

### 2.2 DenoiseResult vs DenoiseDecision差异

| 字段 | DenoiseResult (_tmp) | DenoiseDecision (core) | 兼容性 |
|---|---|---|---|
| alert_id | str | UUID | ❌ 类型不同 |
| action | ActionType (suppressed/queued/escalated) | decision: DenoiseDecisionEnum (keep/suppress/aggregate) | ❌ 枚举值不同 |
| matched_rules | list[RuleHit] | matched_rule_id: str | ❌ 结构不同 |
| dedupe_key | str | - | ❌ 缺失 |
| correlation_key | str | - | ❌ 缺失 |
| aggregated_into | str | aggregated_count: int | ❌ 语义不同 |

**结论**：两者语义重叠但字段不兼容，需要重构或保留两个版本。

### 2.3 处置模块API模型差异

**ApprovalTaskOut vs ApprovalTask (core.models)**：

| 字段 | ApprovalTaskOut (_tmp) | ApprovalTask (core) | 兼容性 |
|---|---|---|---|
| approval_id | str (hex) | id: UUID | ❌ 类型+字段名不同 |
| action_type | str | - | ❌ 缺失 |
| target | str | - | ❌ 缺失 |
| risk_level | str | - | ❌ 缺失 |
| template_id | str | - | ❌ 缺失 |
| timeout_at | datetime | - | ❌ 缺失 |

**结论**：处置模块的Out模型是API门面，字段更丰富，不应强制对齐core.models。

## 三、迁移策略

### 3.1 保留策略（推荐）

**原则**：临时schema是领域专用模型，不强制统一到core.models。

**保留项**：
1. app/denoise/_tmp_schemas.py 完整保留
   - NormalizedAlert：降噪引擎专用，字段与core不兼容
   - DenoiseResult：降噪流水线输出，与core.DenoiseDecision语义不同
   - RuleHit：降噪规则命中记录，core无对应类型
   - AssetImportance：降噪专用枚举

2. app/response/_tmp_schemas.py 完整保留
   - 所有*Out/*Request模型：API层门面，不应暴露ORM细节
   - ExecutionMode：处置专用枚举

**清理项**：
1. 删除重复枚举，统一引用core.models：
   - Severity → SeverityEnum
   - ApprovalStatus → ApprovalStatusEnum
   - ActionType → 保留（语义与DenoiseDecisionEnum不同）

### 3.2 激进策略（不推荐）

**风险**：
1. 需要重构降噪引擎适配core.models.NormalizedAlert（工作量≥16小时）
2. 需要重构处置API适配core.models（破坏API契约）
3. M2-S1时间不足（硬截止2026-05-08）

## 四、最终方案

### 方案A：最小化迁移（推荐）

**操作**：
1. 重命名临时文件（去掉_tmp前缀）：
   - app/denoise/_tmp_schemas.py → app/denoise/schemas.py
   - app/response/_tmp_schemas.py → app/response/schemas.py

2. 清理重复枚举：
   ```python
   # app/denoise/schemas.py
   from core.models import SeverityEnum as Severity
   
   # app/response/schemas.py
   from core.models import SeverityEnum as SeverityLevel
   from core.models import ApprovalStatusEnum as ApprovalStatus
   ```

3. 更新23个文件的import语句：
   ```python
   # 旧
   from app.denoise._tmp_schemas import NormalizedAlert
   # 新
   from app.denoise.schemas import NormalizedAlert
   ```

4. 更新core/models.py文档字符串，明确领域边界：
   ```python
   """Pydantic v2 业务/传输模型。
   
   定义跨模块共享的标准数据结构。
   
   注意：各业务模块可定义领域专用模型（如 app/denoise/schemas.py），
   不强制统一到本文件。本文件仅包含跨模块共享的核心类型。
   """
   ```

**工作量**：2小时  
**风险**：低  
**验收**：254+21条单测全绿

### 方案B：完全统一（不推荐）

**工作量**：16+小时  
**风险**：高（破坏降噪/处置模块契约）  
**时间**：超出M2-S1硬截止

## 五、决策请求

**问题**：CR-002的"迁移到core.models"是否指：
- A. 物理迁移（将所有类型移动到core/models.py）
- B. 规范化（去掉_tmp前缀，明确领域边界）

**推荐**：选择方案A（最小化迁移），理由：
1. 降噪/处置模块的领域模型与core.models语义不同
2. API门面模型不应暴露ORM细节
3. M2-S1时间紧迫，方案B风险过高

**请team-lead确认迁移方向。**

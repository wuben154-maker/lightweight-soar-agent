# CR-002 降噪_tmp_schemas.py迁移计划

**责任Agent**: 降噪Agent + 架构Agent  
**硬截止**: 2026-05-08  
**当前日期**: 2026-04-24  
**剩余时间**: 14天

---

## 一、现状分析

### 1.1 临时模型文件清单

**文件**: `app/denoise/_tmp_schemas.py` (108行)

**包含模型**:
1. `Severity` (Enum) - 告警严重级（5级：CRITICAL/HIGH/MEDIUM/LOW/INFO）
2. `AssetImportance` (Enum) - 资产重要性（4级：CRITICAL/HIGH/MEDIUM/LOW）
3. `ActionType` (Enum) - 处置决策动作类型（4种：SUPPRESSED/QUEUED/ESCALATED/AUTO_REMEDIATED）
4. `NormalizedAlert` (BaseModel) - 归一化告警（16字段，含trace_id/source_type/occurred_at/hostname/username/src_ip/dst_ip/dst_domain/process_name/threat_category/rule_name/severity/confidence/asset_importance/attack_stage/raw_payload）
5. `RuleHit` (BaseModel) - 规则命中记录（6字段：rule_id/rule_name/rule_type/reason/confidence/metadata）
6. `DenoiseResult` (BaseModel) - 降噪流水线结果（13字段：alert_id/trace_id/action/reason/matched_rules/confidence_score/suggested_actions/dedupe_key/correlation_key/aggregated_into/severity_before/severity_after/processing_ms/is_suppressed）

### 1.2 引用范围统计

**总引用数**: 14处

**降噪模块内部** (9处):
- `app/denoise/decision.py` - ActionType, AssetImportance, NormalizedAlert, Severity
- `app/denoise/engine.py` - ActionType, DenoiseResult, NormalizedAlert, RuleHit, Severity
- `app/denoise/router.py` - DenoiseResult, NormalizedAlert
- `app/denoise/rules/aggregation.py` - NormalizedAlert
- `app/denoise/rules/base.py` - NormalizedAlert, RuleHit, Severity
- `app/denoise/rules/dedup.py` - NormalizedAlert
- `app/denoise/rules/noise.py` - NormalizedAlert
- `app/denoise/rules/severity_recalc.py` - AssetImportance, NormalizedAlert, Severity
- `app/denoise/rules/whitelist.py` - NormalizedAlert

**跨模块引用** (3处):
- `app/incident/correlation_engine.py` - NormalizedAlert, Severity
- `app/incident/service.py` - NormalizedAlert
- `tests/unit/test_denoise.py` - ActionType, AssetImportance, DenoiseResult, NormalizedAlert, RuleHit, Severity
- `tests/unit/test_denoise_router.py` - DenoiseResult, NormalizedAlert
- `tests/unit/test_incident.py` - AssetImportance, NormalizedAlert, Severity

### 1.3 core.models.py现有模型对比

**已存在**:
- `SeverityEnum` (4级：LOW/MEDIUM/HIGH/CRITICAL) ⚠️ 与_tmp的Severity不完全一致（缺INFO）
- `NormalizedAlert` (BaseModel) ⚠️ 字段结构与_tmp版本差异大
- `DenoiseDecision` (BaseModel) ⚠️ 与_tmp的DenoiseResult字段不同
- `DenoiseDecisionEnum` (Enum) - KEEP/SUPPRESS/AGGREGATE/ESCALATE

**缺失**:
- `AssetImportance` (Enum)
- `ActionType` (Enum)
- `RuleHit` (BaseModel)
- `DenoiseResult` (BaseModel)

---

## 二、差异分析与冲突识别

### 2.1 关键冲突

#### 冲突1: NormalizedAlert字段结构不一致

**core.models.py版本** (UUID主键，IPvAnyAddress类型):
```python
alert_id: UUID
raw_alert_id: UUID | None
source: str
device_type: DeviceTypeEnum
vendor: str | None
original_alert_id: str | None
timestamp: datetime
hostname: str | None
username: str | None
src_ip: IPvAnyAddress | None
dst_ip: IPvAnyAddress | None
src_port: int | None
dst_port: int | None
threat_category: str | None
severity: SeverityEnum
rule_name: str | None
raw_payload: dict[str, Any]
```

**_tmp_schemas.py版本** (str主键，str类型IP，额外字段):
```python
alert_id: str  # ⚠️ 类型冲突
trace_id: str  # ⚠️ 额外字段
source_type: str  # ⚠️ 字段名差异（vs device_type）
vendor: str
occurred_at: datetime  # ⚠️ 字段名差异（vs timestamp）
hostname: str
username: str
src_ip: str  # ⚠️ 类型冲突（vs IPvAnyAddress）
dst_ip: str  # ⚠️ 类型冲突
dst_domain: str  # ⚠️ 额外字段
process_name: str  # ⚠️ 额外字段
threat_category: str
rule_name: str
severity: Severity  # ⚠️ 枚举类型差异
confidence: float  # ⚠️ 额外字段
asset_importance: AssetImportance  # ⚠️ 额外字段
attack_stage: str  # ⚠️ 额外字段
raw_payload: dict[str, Any]
```

**影响**: 降噪模块大量依赖_tmp版本的字段（trace_id/confidence/asset_importance/attack_stage），直接替换会导致逻辑错误。

#### 冲突2: Severity枚举值不一致

- **core.models.SeverityEnum**: LOW/MEDIUM/HIGH/CRITICAL (4级)
- **_tmp_schemas.Severity**: CRITICAL/HIGH/MEDIUM/LOW/INFO (5级，含INFO)

**影响**: 降噪规则引擎依赖5级分类，直接替换会丢失INFO级别。

#### 冲突3: DenoiseDecision vs DenoiseResult

- **core.models.DenoiseDecision**: 简化版（alert_id/decision/matched_rule_id/confidence/reason/aggregated_count/decided_at）
- **_tmp_schemas.DenoiseResult**: 完整版（13字段，含matched_rules列表/dedupe_key/correlation_key/severity_before/severity_after/processing_ms/is_suppressed）

**影响**: 降噪引擎返回DenoiseResult，包含完整流水线状态，core.models的DenoiseDecision无法替代。

---

## 三、迁移方案

### 3.1 方案选择

**方案A（推荐）**: 扩展core.models，保留架构Agent设计的核心模型，新增降噪专用模型

**优势**:
- 符合架构分层原则（core.models = 跨模块共享DTO）
- 避免破坏已有代码（采集/处置模块可能已使用core.models.NormalizedAlert）
- 降噪模块可使用扩展字段，不影响其他模块

**劣势**:
- 需要架构Agent评审扩展方案
- 可能存在两个NormalizedAlert版本（需命名区分）

**方案B（不推荐）**: 直接覆盖core.models，统一为_tmp版本

**优势**:
- 简单粗暴，一次性统一

**劣势**:
- 破坏架构Agent已设计的模型契约
- 可能影响采集/处置模块已有代码
- 违反架构分层原则

### 3.2 推荐方案详细设计

#### 步骤1: 扩展core.models（架构Agent主导）

**新增枚举**:
```python
class AssetImportanceEnum(str, Enum):
    """资产重要性等级（降噪专用）。"""
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"

class DenoiseActionEnum(str, Enum):
    """降噪处置动作类型（降噪专用）。"""
    SUPPRESSED = "suppressed"
    QUEUED = "queued"
    ESCALATED = "escalated"
    AUTO_REMEDIATED = "auto_remediated"
```

**扩展SeverityEnum**:
```python
class SeverityEnum(str, Enum):
    """告警/事件严重级别。"""
    INFO = "Info"  # 新增
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"
```

**新增降噪专用模型**:
```python
class RuleHit(_BaseModel):
    """降噪规则命中记录。"""
    rule_id: str
    rule_name: str
    rule_type: str
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

class DenoiseResult(_BaseModel):
    """降噪流水线完整结果（降噪引擎专用）。"""
    alert_id: str
    trace_id: str = ""
    action: DenoiseActionEnum
    reason: str
    matched_rules: list[RuleHit] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    suggested_actions: list[str] = Field(default_factory=list)
    dedupe_key: str = ""
    correlation_key: str = ""
    aggregated_into: str | None = Field(default=None)
    severity_before: SeverityEnum = SeverityEnum.MEDIUM
    severity_after: SeverityEnum = SeverityEnum.MEDIUM
    processing_ms: float = 0.0
    is_suppressed: bool = False
```

**扩展NormalizedAlert（方案A1 - 推荐）**:
在现有NormalizedAlert基础上新增可选字段：
```python
class NormalizedAlert(_BaseModel):
    # ... 现有字段保持不变 ...
    
    # 降噪专用扩展字段
    trace_id: str = Field(default="", description="链路追踪ID")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="置信度")
    asset_importance: AssetImportanceEnum = Field(
        default=AssetImportanceEnum.MEDIUM, description="资产重要性"
    )
    attack_stage: str = Field(default="", max_length=128, description="攻击阶段")
    dst_domain: str | None = Field(default=None, max_length=255, description="目的域名")
    process_name: str | None = Field(default=None, max_length=255, description="进程名")
```

**字段映射兼容**:
- `source_type` → 使用 `device_type`（降噪代码适配）
- `occurred_at` → 使用 `timestamp`（降噪代码适配）
- `src_ip/dst_ip` → 保持 `IPvAnyAddress`（降噪代码适配，转str使用）

#### 步骤2: 更新降噪模块导入（降噪Agent主导）

**批量替换导入语句** (14处):
```python
# 旧导入
from app.denoise._tmp_schemas import (
    ActionType,
    AssetImportance,
    DenoiseResult,
    NormalizedAlert,
    RuleHit,
    Severity,
)

# 新导入
from core.models import (
    DenoiseActionEnum,
    AssetImportanceEnum,
    DenoiseResult,
    NormalizedAlert,
    RuleHit,
    SeverityEnum,
)
```

**代码适配点**:
1. `Severity` → `SeverityEnum`（枚举名变更）
2. `ActionType` → `DenoiseActionEnum`（枚举名变更）
3. `AssetImportance` → `AssetImportanceEnum`（枚举名变更）
4. `alert.source_type` → `alert.device_type`（字段名适配）
5. `alert.occurred_at` → `alert.timestamp`（字段名适配）
6. `alert.src_ip` (str) → `str(alert.src_ip)`（类型适配）

#### 步骤3: 单测适配与验证

**受影响单测**:
- `tests/unit/test_denoise.py`
- `tests/unit/test_denoise_router.py`
- `tests/unit/test_incident.py`

**验证目标**:
- 所有降噪单测全绿
- 覆盖率不下降
- 无类型检查错误（mypy）

#### 步骤4: 删除临时文件

```bash
rm app/denoise/_tmp_schemas.py
```

---

## 四、协作分工

### 4.1 架构Agent职责

1. **评审扩展方案**（1天）
   - 确认core.models扩展字段合理性
   - 确认命名规范（AssetImportanceEnum vs AssetImportance）
   - 确认是否影响其他模块（采集/处置）

2. **实施core.models扩展**（1天）
   - 新增AssetImportanceEnum/DenoiseActionEnum
   - 扩展SeverityEnum（新增INFO）
   - 新增RuleHit/DenoiseResult
   - 扩展NormalizedAlert（新增6个可选字段）
   - 更新__all__导出列表

3. **类型检查验证**（0.5天）
   - 运行mypy确保无类型错误
   - 确认Pydantic v2兼容性

### 4.2 降噪Agent职责

1. **代码适配**（2天）
   - 更新14处导入语句
   - 适配字段名差异（source_type→device_type, occurred_at→timestamp）
   - 适配类型差异（str(src_ip)）
   - 适配枚举名变更（Severity→SeverityEnum）

2. **单测修复**（1天）
   - 修复test_denoise.py
   - 修复test_denoise_router.py
   - 修复test_incident.py
   - 确保覆盖率≥80%

3. **集成验证**（0.5天）
   - 端到端测试：Webhook → 归一化 → 降噪 → 处置
   - 确认降噪引擎正常工作
   - 确认事件关联引擎正常工作

4. **清理临时文件**（0.5天）
   - 删除app/denoise/_tmp_schemas.py
   - 更新app/schemas/denoise.py（如需要）
   - 提交差异对照表

---

## 五、风险与缓解

### 5.1 风险识别

| 风险 | 概率 | 影响 | 缓解措施 |
|---|---|---|---|
| NormalizedAlert字段冲突导致其他模块报错 | 中 | 高 | 架构Agent先评审，确认扩展字段为可选，不影响现有代码 |
| 降噪逻辑依赖_tmp特有字段，迁移后功能异常 | 中 | 高 | 完整单测覆盖，端到端验证 |
| 类型适配遗漏（str vs IPvAnyAddress） | 低 | 中 | mypy类型检查 + 单测覆盖 |
| 时间不足（硬截止14天） | 低 | 高 | 优先级最高，每日进度汇报 |

### 5.2 回滚方案

如迁移失败，保留_tmp_schemas.py，标记为"待M3迁移"，不影响M2-S1其他任务。

---

## 六、时间表

| 日期 | 里程碑 | 责任人 | 交付物 |
|---|---|---|---|
| 2026-04-24 | 计划评审 | 降噪Agent | 本文档 |
| 2026-04-25 | 方案确认 | team-lead + 架构Agent | 评审意见 |
| 2026-04-26~27 | core.models扩展 | 架构Agent | core/models.py更新 + mypy通过 |
| 2026-04-28~29 | 降噪代码适配 | 降噪Agent | 14处导入更新 + 字段适配 |
| 2026-04-30 | 单测修复 | 降噪Agent | 3个单测文件全绿 |
| 2026-05-01 | 集成验证 | 降噪Agent + 测试Agent | 端到端测试通过 |
| 2026-05-02 | 清理与归档 | 降噪Agent | 删除_tmp文件 + 差异对照表 |
| 2026-05-03~07 | 缓冲期 | - | 处理意外问题 |
| **2026-05-08** | **硬截止** | - | **CR-002闭环** |

---

## 七、验收标准

1. ✅ app/denoise/_tmp_schemas.py已删除
2. ✅ core/models.py包含所有降噪所需模型（AssetImportanceEnum/DenoiseActionEnum/RuleHit/DenoiseResult）
3. ✅ 14处引用全部更新为core.models导入
4. ✅ 所有降噪单测全绿（test_denoise.py/test_denoise_router.py/test_incident.py）
5. ✅ mypy类型检查通过
6. ✅ 端到端测试通过（Webhook → 降噪 → 处置）
7. ✅ 差异对照表归档（docs/milestones/CR-002-diff-table.md）

---

## 八、后续任务

CR-002完成后，降噪Agent继续推进M2-S3任务：
- R7: 降噪4项数字指标自测
- R8: 事件关联准确率验证
- P2-C5: 降噪设计文档

---

**编制**: 降噪Agent  
**日期**: 2026-04-24  
**状态**: 待team-lead与架构Agent评审

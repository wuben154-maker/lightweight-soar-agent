# 架构整改计划 - M2-S1硬截止（2026-05-08）

**制定时间**：2026-04-24  
**负责人**：架构Agent  
**协作**：降噪Agent、采集Agent、测试Agent

---

## 一、任务清单与优先级

| 任务 | 优先级 | 工作量 | 风险 | 状态 |
|---|---|---|---|---|
| R5: Alembic补audit_logs_no_truncate触发器 | P0 | 已完成 | 低 | ✅ 完成 |
| CR-002: 降噪_tmp_schemas.py迁移到core.models | P0 | 12h | 高 | 🔄 规划中 |
| P2-C1: IngestService对接RawAlertORM | P1 | 4h | 中 | 📋 方案完成 |

---

## 二、R5任务验收（已完成）

### 交付物
1. ✅ migrations/versions/20260508_0002_audit_logs_append_only.py
   - 完整实现UPDATE/DELETE/TRUNCATE三重防护
   - 使用soar_audit_logs_block_mutation函数
   - 触发器命名与security.sql完全一致

2. ✅ tests/integration/test_audit_append_only.py
   - 6个测试用例覆盖所有append-only场景
   - 验证触发器函数存在性
   - 验证三个触发器全部安装

### 后续依赖
- 等待部署Agent执行R2（真实PG14环境正反向迁移实测）

---

## 三、CR-002迁移方案（完全迁移到core.models）

### 3.1 现状分析

**临时文件**：
- app/denoise/_tmp_schemas.py（6个类）
- app/response/_tmp_schemas.py（13个类）

**引用文件**：25个文件依赖临时schema

**核心问题**：
1. **降噪模块NormalizedAlert与core.models字段不兼容**
   - 临时版：alert_id(str), source_type(str), occurred_at, trace_id, dst_domain, process_name, confidence, asset_importance, attack_stage
   - core版：alert_id(UUID), device_type(Enum), timestamp, 缺失9个字段
   
2. **降噪模块DenoiseResult与core.models.DenoiseDecision语义不同**
   - 临时版：action(ActionType), matched_rules(list[RuleHit]), dedupe_key, correlation_key, aggregated_into(str)
   - core版：decision(DenoiseDecisionEnum), matched_rule_id(str), aggregated_count(int)

3. **处置模块API模型是门面层**
   - 13个*Out/*Request类是API响应模型，字段比core.models丰富

### 3.2 迁移策略（分三阶段）

#### 阶段1：扩展core.models（架构Agent负责）

**新增到core/models.py**：

```python
# 降噪专用枚举
class AssetImportanceEnum(str, Enum):
    """资产重要性等级（降噪模块专用）。"""
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"

class DenoiseActionEnum(str, Enum):
    """降噪处置动作类型（与DenoiseDecisionEnum不同）。"""
    SUPPRESSED = "suppressed"
    QUEUED = "queued"
    ESCALATED = "escalated"
    AUTO_REMEDIATED = "auto_remediated"

# 降噪专用模型
class DenoiseNormalizedAlert(_BaseModel):
    """降噪引擎专用的归一化告警（字段比标准NormalizedAlert更丰富）。"""
    alert_id: str = Field(..., description="告警唯一ID（降噪引擎使用字符串）")
    trace_id: str = Field(default="", description="链路追踪ID")
    source_type: str = Field(..., description="设备/日志源类型")
    vendor: str = Field(default="", description="厂商")
    occurred_at: datetime = Field(..., description="告警发生时间")
    hostname: str = Field(default="", description="主机名")
    username: str = Field(default="", description="用户名")
    src_ip: str = Field(default="", description="源IP")
    dst_ip: str = Field(default="", description="目的IP")
    dst_domain: str = Field(default="", description="目的域名")
    process_name: str = Field(default="", description="关联进程名")
    threat_category: str = Field(default="", description="攻击类别")
    rule_name: str = Field(default="", description="命中规则名")
    severity: SeverityEnum = Field(default=SeverityEnum.MEDIUM)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    asset_importance: AssetImportanceEnum = Field(default=AssetImportanceEnum.MEDIUM)
    attack_stage: str = Field(default="", description="攻击阶段")
    raw_payload: dict[str, Any] = Field(default_factory=dict)

class RuleHit(_BaseModel):
    """降噪规则命中记录。"""
    rule_id: str
    rule_name: str
    rule_type: str
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

class DenoiseResult(_BaseModel):
    """降噪流水线结果（完整版）。"""
    alert_id: str
    trace_id: str = ""
    action: DenoiseActionEnum
    reason: str
    matched_rules: list[RuleHit] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    suggested_actions: list[str] = Field(default_factory=list)
    dedupe_key: str = ""
    correlation_key: str = ""
    aggregated_into: str | None = None
    severity_before: SeverityEnum = SeverityEnum.MEDIUM
    severity_after: SeverityEnum = SeverityEnum.MEDIUM
    processing_ms: float = 0.0
    is_suppressed: bool = False

# 处置模块API模型
class ExecutionModeEnum(str, Enum):
    """处置执行模式。"""
    DRY_RUN = "dry_run"
    PRODUCTION = "production"

class ApprovalRequest(_BaseModel):
    """审批请求。"""
    decision: ApprovalStatusEnum
    approver: str
    comment: str | None = None

class BatchApprovalRequest(_BaseModel):
    """批量审批请求。"""
    approval_ids: list[str] = Field(..., max_length=50)
    decision: ApprovalStatusEnum
    approver: str
    comment: str | None = None

class ExecutionModeRequest(_BaseModel):
    """执行模式切换请求。"""
    mode: ExecutionModeEnum
    operator: str

class ApprovalTaskResponse(_BaseModel):
    """审批任务响应（API门面）。"""
    approval_id: str
    incident_id: str
    action_type: str
    target: str
    severity: SeverityEnum
    risk_level: str
    status: ApprovalStatusEnum
    requester: str
    approver: str | None = None
    template_id: str | None = None
    created_at: datetime
    timeout_at: datetime | None = None
    decided_at: datetime | None = None
    comment: str | None = None

class BatchApprovalResult(_BaseModel):
    """批量审批结果。"""
    succeeded: list[str] = Field(default_factory=list)
    failed: list[dict[str, str]] = Field(default_factory=list)

class SuggestedActionResponse(_BaseModel):
    """处置建议响应。"""
    suggestion_id: str
    incident_id: str
    action_type: str
    target: str
    severity: str
    risk_level: str
    reason: str = ""
    created_at: datetime

class ExecutionResultResponse(_BaseModel):
    """执行结果响应。"""
    execution_id: str
    action_id: str
    action_type: str
    status: str
    message: str = ""
    rollback_available: bool = False
    attempts: int = 1

class RollbackRecordResponse(_BaseModel):
    """回滚记录响应。"""
    rollback_id: str
    execution_id: str
    action_type: str
    target: str
    status: str
    triggered_at: datetime
    completed_at: datetime | None = None
    reason: str = ""

class ImpactCheckResponse(_BaseModel):
    """影响检查结果响应。"""
    risk_level: str
    affected_resources: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    recommendation: str = "proceed"

class ApprovalTemplateResponse(_BaseModel):
    """审批模板响应。"""
    template_id: str
    name: str
    description: str = ""
    action_types: list[str] = Field(default_factory=list)
    auto_approve: bool = False
    conditions: dict[str, Any] = Field(default_factory=dict)
```

**工作量**：2小时

#### 阶段2：批量替换import（架构Agent + 降噪Agent协作）

**操作**：
1. 全局替换import语句（25个文件）：
   ```python
   # 旧
   from app.denoise._tmp_schemas import NormalizedAlert, DenoiseResult, Severity, ActionType
   from app.response._tmp_schemas import ApprovalTaskOut, ExecutionResultOut
   
   # 新
   from core.models import DenoiseNormalizedAlert, DenoiseResult, SeverityEnum, DenoiseActionEnum
   from core.models import ApprovalTaskResponse, ExecutionResultResponse
   ```

2. 更新类型引用：
   - NormalizedAlert → DenoiseNormalizedAlert
   - Severity → SeverityEnum
   - ActionType → DenoiseActionEnum
   - ApprovalTaskOut → ApprovalTaskResponse
   - 等等（13个处置模型）

**工作量**：4小时（需逐文件验证）

#### 阶段3：删除临时文件并验证（测试Agent协作）

**操作**：
1. 删除app/denoise/_tmp_schemas.py
2. 删除app/response/_tmp_schemas.py
3. 运行254+21条单测，确保全绿
4. 特别关注降噪模块和处置模块的单测

**工作量**：2小时

### 3.3 风险评估与缓解

| 风险 | 概率 | 影响 | 缓解措施 |
|---|---|---|---|
| 字段映射错误导致降噪引擎失效 | 中 | 高 | 逐文件验证，补充单测覆盖 |
| API响应格式变化破坏前端契约 | 低 | 高 | 保持*Response类字段不变 |
| 枚举值不匹配导致运行时错误 | 中 | 中 | 单测覆盖所有枚举分支 |
| 时间不足无法完成迁移 | 中 | 高 | 分阶段交付，优先核心路径 |

### 3.4 差异对照表

| 临时schema | core.models | 映射关系 |
|---|---|---|
| NormalizedAlert | DenoiseNormalizedAlert | 新增类（保留所有字段） |
| DenoiseResult | DenoiseResult | 新增类（保留所有字段） |
| Severity | SeverityEnum | 已存在，直接替换 |
| ActionType | DenoiseActionEnum | 新增枚举（语义不同于DenoiseDecisionEnum） |
| AssetImportance | AssetImportanceEnum | 新增枚举 |
| RuleHit | RuleHit | 新增类 |
| ApprovalTaskOut | ApprovalTaskResponse | 新增类（API门面） |
| ExecutionResultOut | ExecutionResultResponse | 新增类（API门面） |
| ImpactCheckResult | ImpactCheckResponse | 新增类（API门面） |
| ... | ... | 其余10个处置模型同理 |

---

## 四、P2-C1实施方案

### 4.1 技术方案（已完成）

**文档**：docs/design/P2-C1-ingest-orm-integration.md

**核心组件**：
1. app/ingest/dao.py（采集Agent负责）
2. app/main.py集成（架构Agent负责）
3. 单元测试（测试Agent负责）
4. 集成测试（测试Agent负责）

### 4.2 协作分工

| 步骤 | 负责人 | 依赖 | 工作量 |
|---|---|---|---|
| 1. 创建dao.py | 采集Agent | 无 | 1h |
| 2. 集成到main.py | 架构Agent | 步骤1 | 0.5h |
| 3. 单元测试 | 测试Agent | 步骤1 | 1h |
| 4. 集成测试 | 测试Agent | 步骤2 | 1h |
| 5. 回归测试 | 测试Agent | 步骤4 | 0.5h |

**总工作量**：4小时  
**并行机会**：步骤1和步骤2可并行

---

## 五、协作点与依赖

### 5.1 与降噪Agent协作（CR-002）

**架构Agent提供**：
- core/models.py扩展（DenoiseNormalizedAlert等新类型）
- 差异对照表
- import替换清单

**降噪Agent负责**：
- 验证新类型满足降噪引擎需求
- 协助批量替换import（降噪模块11个文件）
- 补充降噪模块单测

**协作方式**：
1. 架构Agent先完成core/models.py扩展
2. 降噪Agent验证新类型可用性
3. 并行替换import（架构Agent负责处置模块，降噪Agent负责降噪模块）
4. 联合验证单测全绿

### 5.2 与采集Agent协作（P2-C1）

**架构Agent提供**：
- 技术方案文档
- RawAlertORM字段映射规范
- app/main.py集成代码

**采集Agent负责**：
- 实现app/ingest/dao.py
- 确认字段映射策略
- 配合测试Agent补充单测

### 5.3 与测试Agent协作

**测试Agent负责**：
- CR-002：验证254+21条单测全绿
- P2-C1：补充dao单测和集成测试
- 回归测试：确保无破坏性变更

---

## 六、时间规划

### 6.1 总工作量

| 任务 | 工作量 | 状态 |
|---|---|---|
| R5触发器 | 2h | ✅ 已完成 |
| CR-002阶段1（扩展core.models） | 2h | 待执行 |
| CR-002阶段2（批量替换import） | 4h | 待执行 |
| CR-002阶段3（删除临时文件+验证） | 2h | 待执行 |
| P2-C1集成 | 0.5h | 待执行 |
| P2-C1测试协调 | 0.5h | 待执行 |

**架构Agent总工作量**：11小时（已完成2小时，剩余9小时）

### 6.2 执行顺序

```
Day 1-2: CR-002阶段1（扩展core.models）
         ↓
Day 2-3: CR-002阶段2（批量替换import，与降噪Agent并行）
         ↓
Day 3-4: CR-002阶段3（删除临时文件+验证）
         ↓
Day 4:   P2-C1集成（与采集Agent并行）
         ↓
Day 5:   联合测试+验收
```

**硬截止**：2026-05-08（距今14天）  
**缓冲时间**：9天（应对风险）

---

## 七、验收标准

### 7.1 CR-002验收

- [ ] core/models.py新增DenoiseNormalizedAlert等15个类型
- [ ] 删除app/denoise/_tmp_schemas.py
- [ ] 删除app/response/_tmp_schemas.py
- [ ] 25个文件import全部替换
- [ ] 254+21条单测全绿
- [ ] 差异对照表归档到docs/change_log/

### 7.2 P2-C1验收

- [ ] app/ingest/dao.py实现完整
- [ ] app/main.py集成DAO
- [ ] Webhook请求成功写入raw_alerts表
- [ ] 单元测试≥3个
- [ ] 集成测试端到端通过
- [ ] 254+21条单测全绿（无回归）

---

## 八、风险应对

### 8.1 时间风险

**风险**：CR-002工作量可能超出8小时估算  
**应对**：
- 优先核心路径（降噪引擎+处置API）
- 非关键文件可延后到M2-S2
- 每日向team-lead汇报进度

### 8.2 技术风险

**风险**：字段映射错误导致降噪引擎失效  
**应对**：
- 阶段1完成后立即与降噪Agent联合验证
- 补充单测覆盖所有字段映射
- 保留临时文件备份（git stash）

### 8.3 协作风险

**风险**：降噪Agent/采集Agent响应延迟  
**应对**：
- 提前发送协作请求，明确接口契约
- 架构Agent可先完成自己职责部分
- 预留2天缓冲时间应对协作延迟

---

## 九、下一步行动

1. **立即执行**：CR-002阶段1（扩展core/models.py）
2. **发送协作请求**：
   - 降噪Agent：验证新类型可用性
   - 采集Agent：实现app/ingest/dao.py
   - 测试Agent：准备测试用例
3. **每日汇报**：向team-lead汇报进度和阻塞点

---

**计划确认请求**：请team-lead确认本计划，我将立即开始CR-002阶段1实施。

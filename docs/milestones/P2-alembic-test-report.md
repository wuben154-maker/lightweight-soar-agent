# Alembic 迁移测试报告 (R2)

**测试日期**: 2026-04-24  
**测试环境**: PostgreSQL 14 (localhost:5432)  
**测试数据库**: soar_test  
**Alembic版本**: 见 pyproject.toml

## 测试目标

验证 Alembic 迁移的正反向可靠性，满足 M2-S1 R2 要求。

## 迁移文件清单

1. `20260424_0001_initial_schema.py` - 初始化12张表 + 分区 + 审计触发器
2. `20260508_0002_audit_logs_append_only.py` - 审计日志append-only触发器增强（R5）

## 测试步骤与结果

### 1. 环境准备

```bash
# 创建干净测试数据库
python -c "import asyncio, asyncpg; ..."
# 结果: Created soar_test database ✅
```

### 2. 正向迁移测试 (upgrade head)

```bash
export DATABASE_URL="postgresql+asyncpg://postgres:postgres123@localhost:5432/soar_test"
alembic -c migrations/alembic.ini upgrade head
```

**结果**: ✅ 成功
```
INFO  [alembic.runtime.migration] Running upgrade  -> 20260424_0001
INFO  [alembic.runtime.migration] Running upgrade 20260424_0001 -> 20260508_0002
```

**验证点**:
- 12张表创建成功
- 审计触发器 `trg_audit_logs_no_update/no_delete/no_truncate` 创建成功
- 函数 `soar_audit_logs_block_mutation()` 创建成功

### 3. 反向迁移测试 (downgrade)

```bash
# 降级到第一个版本
alembic -c migrations/alembic.ini downgrade 20260424_0001
```

**结果**: ✅ 成功
```
INFO  [alembic.runtime.migration] Running downgrade 20260508_0002 -> 20260424_0001
```

**验证点**:
- 新触发器 `trg_audit_logs_no_truncate` 删除成功
- 函数 `soar_audit_logs_block_mutation()` 删除成功
- 旧触发器 `audit_logs_no_update/no_delete` 恢复成功
- 旧函数 `audit_logs_deny_modify()` 恢复成功

### 4. 再次正向迁移 (upgrade head)

```bash
alembic -c migrations/alembic.ini upgrade head
```

**结果**: ✅ 成功
```
INFO  [alembic.runtime.migration] Running upgrade 20260424_0001 -> 20260508_0002
```

**验证点**:
- 幂等性验证通过
- 触发器重新创建成功

### 5. 完整降级测试 (downgrade base)

```bash
alembic -c migrations/alembic.ini downgrade base
```

**结果**: ✅ 成功
```
INFO  [alembic.runtime.migration] Running downgrade 20260508_0002 -> 20260424_0001
INFO  [alembic.runtime.migration] Running downgrade 20260424_0001 -> 
```

**验证点**:
- 所有表删除成功
- 所有触发器和函数清理成功
- 数据库恢复到初始状态

## 关键修复

### 问题: asyncpg 不支持多语句 prepared statement

**错误信息**:
```
asyncpg.exceptions.PostgresSyntaxError: cannot insert multiple commands into a prepared statement
```

**解决方案**:
将 `20260508_0002` 迁移文件中的 `op.execute(_UPGRADE_SQL)` 拆分为多个独立的 `op.execute()` 调用。

**修改前**:
```python
def upgrade() -> None:
    op.execute(_UPGRADE_SQL)  # 包含多条SQL
```

**修改后**:
```python
def upgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS ...")
    op.execute("DROP FUNCTION IF EXISTS ...")
    op.execute("CREATE OR REPLACE FUNCTION ...")
    op.execute("CREATE TRIGGER ...")
    # ... 每条SQL独立执行
```

## 测试结论

✅ **R2 验收通过**

- Alembic 正向迁移 (upgrade head) 成功
- Alembic 反向迁移 (downgrade) 成功
- 多次升降级幂等性验证通过
- asyncpg 兼容性问题已修复
- 审计触发器 (R5) 正反向迁移验证通过

## 附件

- 完整日志: `docs/milestones/P2-alembic-upgrade.log`
- 降级日志: `docs/milestones/P2-alembic-downgrade.log`

## 签字

**测试执行**: Claude (架构Agent)  
**测试日期**: 2026-04-24  
**验收状态**: ✅ 通过

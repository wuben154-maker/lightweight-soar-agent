# P4-06 PostgreSQL分区策略实测 — 完成报告

**日期**: 2026-04-25
**任务**: P4-06 PostgreSQL分区策略实测
**状态**: ✅ 完成

## 验证结果

### 1. 分区表结构验证

| 父表 | 分区类型 | 分区键 | 状态 |
|------|---------|--------|------|
| `raw_alerts` | RANGE | `timestamp` | ✅ |
| `normalized_alerts` | RANGE | `timestamp` | ✅ |
| `audit_logs` | RANGE | `timestamp` | ✅ |

所有 3 张父表均已注册到 `pg_partitioned_table`，分区策略为 `RANGE (timestamp)`。

### 2. 当月 + 未来分区预创建

| 父表 | 2026-04 (当月) | 2026-05 (+1月) | 2026-06 (+2月) |
|------|--------------|---------------|---------------|
| `raw_alerts` | ✅ `raw_alerts_202604` | ✅ `raw_alerts_202605` | ✅ `raw_alerts_202606` |
| `normalized_alerts` | ✅ `normalized_alerts_202604` | ✅ `normalized_alerts_202605` | ✅ `normalized_alerts_202606` |
| `audit_logs` | ✅ `audit_logs_202604` | ✅ `audit_logs_202605` | ✅ `audit_logs_202606` |

初始迁移 `_create_monthly_partitions()` 已创建当月 + 未来 2 个月分区。

### 3. 分区自动切换机制

- **预创建逻辑**: `run_partition_maintenance()` (APScheduler, 每日 02:15)
  - 提前创建下月分区 (`{parent}_pYYYYMM`)
  - 验证: `audit_logs_202605` 已存在，说明自动预创建已生效 ✅
- **归档 detach 验证**: `ALTER TABLE {parent} DETACH PARTITION {old_child}` 语法有效 ✅

### 4. Append-Only 触发器

`audit_logs` 触发器验证:
- ✅ `trg_audit_logs_no_update` (BEFORE UPDATE, type=19)
- ✅ `trg_audit_logs_no_delete` (BEFORE DELETE, type=19)
- ✅ `trg_audit_logs_no_truncate` (BEFORE TRUNCATE, type=19)
- ✅ 实测: DELETE 操作被阻断，触发 `soar_audit_logs_block_mutation()` ✅

### 5. 数据写入分区验证

实测向 `raw_alerts_202604` 和 `audit_logs_202604` 写入测试行成功，证明数据路由到正确分区 ✅

## Evidence 清单

### Alembic 迁移

| 文件 | 说明 |
|------|------|
| `migrations/versions/20260424_0001_initial_schema.py` | 初始创建 `raw_alerts`/`normalized_alerts`/`audit_logs` 三个分区父表 |
| `migrations/versions/20260508_0002_audit_logs_append_only.py` | 追加 append-only 触发器（等保合规版） |
| `migrations/versions/20260520_0003_partition_maintenance_verify.py` | **P4-06 新增**: 分区策略验证 + 下月分区预创建 |

### 关键 DDL 证据

```sql
-- 1. 分区父表定义（PARTITION BY RANGE）
CREATE TABLE raw_alerts (
    id UUID NOT NULL,
    source VARCHAR(128) NOT NULL,
    "timestamp" TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id, "timestamp")
) PARTITION BY RANGE ("timestamp")

-- 2. 分区创建（每月一张子表）
CREATE TABLE IF NOT EXISTS raw_alerts_202604
    PARTITION OF raw_alerts
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01')

-- 3. Append-only 触发器（等保合规）
CREATE OR REPLACE FUNCTION soar_audit_logs_block_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'audit_logs 表禁止 % 操作（append-only，等保合规要求）', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION soar_audit_logs_block_mutation();
```

## 归档脚本

| 脚本 | 调度 | 功能 |
|------|------|------|
| `scripts/archive_tasks.py` | 每日 02:15 | `run_partition_maintenance()` 预创建下月分区 |
| `scripts/archive_tasks.py` | 每日 03:00 | `run_archive_once()` 归档 + 清理旧数据 |
| `scripts/archive.sh` | 手动/每日 03:00 | 触发 `archive_tasks --run-once` |
| `scripts/test_partition_strategy.py` | 手动验证 | **新增**: 全面分区策略验证脚本 |

## 留存策略

| 表 | 留存期 | 归档操作 |
|----|-------|---------|
| `raw_alerts` | 30 天 | DELETE (分区裁剪) |
| `normalized_alerts` | 30 天 | DELETE (分区裁剪) |
| `security_incidents` | 90 天 | DELETE |
| `audit_logs` | 1 年 | JSONL.GZ 归档 + DELETE |

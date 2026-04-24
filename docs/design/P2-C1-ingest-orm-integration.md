# P2-C1: IngestService对接RawAlertORM技术方案

**创建时间**：2026-04-24  
**负责人**：架构Agent + 采集Agent  
**时限**：M2-S1（2026-05-08）

## 一、现状分析

### 1.1 当前实现

**IngestService（app/ingest/service.py）**：
- 使用内存存储：`self.records: list[dict[str, Any]] = []`
- 可选注入store函数：`store: Optional[Callable[[dict], Awaitable[None]]]`
- 数据格式：
  ```python
  {
      "alert_id": UUID,
      "source": str,
      "received_at": datetime,
      "raw_payload": Any,
      "meta": dict,
      "status": "received",
      "trace_id": str
  }
  ```

**RawAlertORM（core/schemas.py）**：
```python
class RawAlertORM(Base):
    __tablename__ = "raw_alerts"
    id: Mapped[UUID]
    source: Mapped[str]
    timestamp: Mapped[datetime]  # 分区键
    payload: Mapped[dict[str, Any]]
    created_at: Mapped[datetime]
```

### 1.2 字段映射

| IngestService字段 | RawAlertORM字段 | 映射规则 |
|---|---|---|
| alert_id | id | 直接映射 |
| source | source | 直接映射 |
| received_at | timestamp | 直接映射（分区键） |
| raw_payload | payload | 直接映射 |
| - | created_at | 自动生成（default=_utcnow） |
| meta | - | 合并到payload["_meta"] |
| status | - | 合并到payload["_status"] |
| trace_id | - | 合并到payload["_trace_id"] |

## 二、技术方案

### 2.1 架构设计

```
Webhook请求
    ↓
IngestService.accept()
    ↓
store_raw_alert_dao()  ← 新增DAO层
    ↓
RawAlertORM → PostgreSQL
    ↓
返回record → 触发normalize
```

### 2.2 DAO层接口

**文件**：app/ingest/dao.py

```python
"""Raw alert persistence layer.

【采集Agent·采集与归一化】+ 【架构Agent·架构与核心组件】
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_sessionmaker
from core.log import get_logger
from core.schemas import RawAlertORM

logger = get_logger(__name__)


async def store_raw_alert(
    session: AsyncSession,
    alert_id: UUID,
    source: str,
    timestamp: datetime,
    payload: dict[str, Any],
) -> RawAlertORM:
    """Persist a raw alert to the database.
    
    Args:
        session: Active database session
        alert_id: Unique alert identifier
        source: Alert source name (e.g., "mde", "fortigate")
        timestamp: Alert occurrence time (used for partitioning)
        payload: Raw alert payload (JSON)
    
    Returns:
        Persisted RawAlertORM instance
    
    Raises:
        DatabaseError: If persistence fails
    """
    record = RawAlertORM(
        id=alert_id,
        source=source,
        timestamp=timestamp,
        payload=payload,
        created_at=datetime.now(timezone.utc),
    )
    session.add(record)
    await session.flush()
    logger.debug(
        "raw_alert persisted",
        extra={"alert_id": str(alert_id), "source": source},
    )
    return record


def create_store_func():
    """Factory: creates a store function for IngestService injection.
    
    Returns a closure that wraps store_raw_alert with session management.
    This allows IngestService to remain database-agnostic.
    """
    async def _store(record: dict[str, Any]) -> None:
        """Store function compatible with IngestService signature."""
        from core.db import session_scope
        
        # Merge meta/status/trace_id into payload
        payload = dict(record.get("raw_payload", {}))
        if record.get("meta"):
            payload["_meta"] = record["meta"]
        if record.get("status"):
            payload["_status"] = record["status"]
        if record.get("trace_id"):
            payload["_trace_id"] = record["trace_id"]
        
        async with session_scope() as session:
            await store_raw_alert(
                session=session,
                alert_id=record["alert_id"],
                source=record["source"],
                timestamp=record["received_at"],
                payload=payload,
            )
    
    return _store
```

### 2.3 应用启动集成

**文件**：app/main.py（修改）

```python
from app.ingest.dao import create_store_func
from app.ingest.service import IngestService, set_ingest_service

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 初始化数据库
    from core.db import get_engine
    get_engine()
    
    # 注入DAO到IngestService
    store_func = create_store_func()
    ingest_service = IngestService(store=store_func)
    set_ingest_service(ingest_service)
    
    yield
    
    # 清理
    from core.db import dispose_engine
    await dispose_engine()
```

### 2.4 向后兼容

**保留内存存储模式**（用于测试）：
- 如果未注入store函数，IngestService继续使用self.records
- 单元测试无需修改，继续使用内存模式
- 集成测试使用真实DAO

## 三、测试策略

### 3.1 单元测试

**文件**：tests/unit/test_ingest_dao.py

```python
"""Unit tests for raw alert DAO.

【测试Agent·测试与质量】
"""
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingest.dao import store_raw_alert
from core.schemas import RawAlertORM


@pytest.mark.asyncio
async def test_store_raw_alert_success(db_session: AsyncSession):
    """Test successful raw alert persistence."""
    alert_id = uuid.uuid4()
    result = await store_raw_alert(
        session=db_session,
        alert_id=alert_id,
        source="test_source",
        timestamp=datetime.now(timezone.utc),
        payload={"test": "data"},
    )
    
    assert isinstance(result, RawAlertORM)
    assert result.id == alert_id
    assert result.source == "test_source"
    assert result.payload == {"test": "data"}


@pytest.mark.asyncio
async def test_store_raw_alert_large_payload(db_session: AsyncSession):
    """Test handling of large payloads."""
    large_payload = {"data": "x" * 100000}  # 100KB
    result = await store_raw_alert(
        session=db_session,
        alert_id=uuid.uuid4(),
        source="test",
        timestamp=datetime.now(timezone.utc),
        payload=large_payload,
    )
    
    assert result.payload == large_payload
```

### 3.2 集成测试

**文件**：tests/integration/test_ingest_persistence.py

```python
"""Integration test: webhook → DAO → PostgreSQL.

【测试Agent·测试与质量】
"""
import pytest
from httpx import AsyncClient

from app.main import app


@pytest.mark.integration
@pytest.mark.asyncio
async def test_webhook_persists_to_database(async_client: AsyncClient, db_session):
    """Test end-to-end: webhook POST → RawAlertORM in database."""
    response = await async_client.post(
        "/api/v1/ingest/webhook/test_source",
        json={"alert": "test_data"},
    )
    
    assert response.status_code == 200
    data = response.json()
    alert_id = data["data"]["alert_id"]
    
    # Verify persistence
    from sqlalchemy import select
    from core.schemas import RawAlertORM
    
    result = await db_session.execute(
        select(RawAlertORM).where(RawAlertORM.id == alert_id)
    )
    record = result.scalar_one()
    
    assert record.source == "test_source"
    assert record.payload["alert"] == "test_data"
```

## 四、验收标准

### 4.1 功能验收

- [ ] app/ingest/dao.py实现完整
- [ ] app/main.py集成DAO到IngestService
- [ ] Webhook请求成功写入raw_alerts表
- [ ] 分区表正确路由（按timestamp月份）
- [ ] 内存模式向后兼容（测试无需修改）

### 4.2 测试验收

- [ ] tests/unit/test_ingest_dao.py：≥3个单元测试
- [ ] tests/integration/test_ingest_persistence.py：端到端测试
- [ ] 现有254+21条单测全绿（无回归）

### 4.3 性能验收

- [ ] Webhook P95延迟 < 100ms（含数据库写入）
- [ ] 连接池无泄漏（运行1000次请求后检查）

## 五、风险与依赖

### 5.1 风险

1. **分区表写入失败**：如果timestamp超出已创建分区范围
   - 缓解：Alembic迁移已创建未来2个月分区
   - 监控：定期检查分区覆盖范围

2. **连接池耗尽**：高并发下session未正确释放
   - 缓解：使用session_scope上下文管理器
   - 监控：Prometheus指标db_pool_checked_out

### 5.2 依赖

- **前置**：Alembic迁移20260424_0001已执行（raw_alerts表已创建）
- **协作**：采集Agent负责dao.py实现，架构Agent负责集成到main.py
- **后续**：归一化模块需适配从RawAlertORM读取数据

## 六、实施计划

| 步骤 | 负责人 | 工作量 | 产物 |
|---|---|---|---|
| 1. 创建dao.py | 采集Agent | 1h | app/ingest/dao.py |
| 2. 集成到main.py | 架构Agent | 0.5h | app/main.py修改 |
| 3. 单元测试 | 测试Agent | 1h | test_ingest_dao.py |
| 4. 集成测试 | 测试Agent | 1h | test_ingest_persistence.py |
| 5. 回归测试 | 测试Agent | 0.5h | 254+21条全绿 |

**总工作量**：4小时  
**并行机会**：步骤1和步骤2可并行

## 七、后续优化（M2-S2+）

1. **批量写入**：高并发场景下使用bulk_insert_mappings
2. **异步队列**：将数据库写入移到后台任务（当前fire-and-forget已足够）
3. **分区管理**：自动创建未来分区的定时任务

"""【安全Agent·安全深化】审计写入器。

职责边界：
- 底层写入接口（供 AuditService 调用）
- 写失败抛出 AuditWriteError，必须阻止动作执行
- append-only 语义：仅 INSERT，数据库层通过触发器拒绝 UPDATE/DELETE/TRUNCATE

实现策略：
- 优先使用 async SQLAlchemy 写入 PostgreSQL（audit_logs 分区表）
- 回退至内存实现（开发/测试环境）
- DB 连接失败 → AuditWriteError
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

from .schemas import AuditActionType, AuditLogOut

__all__ = ["AuditWriter", "AuditWriteError"]


class AuditWriteError(Exception):
    """审计写入失败。处置服务必须捕获并阻止动作执行。"""


class AuditWriter:
    """审计写入器。

    支持两种模式（通过构造注入）：
    - DB 模式（生产）：async SQLAlchemy session → audit_logs 表
    - 内存模式（开发/测试）：self._memory_store

    append-only 约束由 DB 层触发器强制：
    deploy/postgres/security.sql 中定义。
    """

    def __init__(
        self,
        db_session: AsyncSession | None = None,
        memory_store: list[AuditLogOut] | None = None,
    ) -> None:
        self._db = db_session
        self._memory = memory_store or []

    # ---------- 公共接口 ----------

    async def write(
        self,
        *,
        action_type: AuditActionType,
        incident_id: str | None = None,
        requester: str | None = None,
        approver: str | None = None,
        execution_result: str | None = None,
        failure_reason: str | None = None,
        rollback_suggestion: str | None = None,
        trace_id: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> AuditLogOut:
        """写入一条审计日志。失败时抛出 AuditWriteError。"""
        record = AuditLogOut(
            audit_id=uuid.uuid4().hex,
            action_type=action_type,
            incident_id=incident_id,
            requester=requester,
            approver=approver,
            execution_result=execution_result,
            failure_reason=failure_reason,
            rollback_suggestion=rollback_suggestion,
            timestamp=datetime.utcnow(),
            trace_id=trace_id,
            extra=extra or {},
        )
        if self._db is not None:
            return await self._write_db(record)
        return self._write_memory(record)

    async def _write_db(self, record: AuditLogOut) -> AuditLogOut:
        """写入 PostgreSQL audit_logs 表。失败时 AuditWriteError。"""
        try:
            from core.schemas import AuditLogORM

            orm = AuditLogORM(
                audit_id=record.audit_id,
                action_type=record.action_type.value,
                incident_id=record.incident_id,
                requester=record.requester,
                approver=record.approver,
                execution_result=record.execution_result,
                failure_reason=record.failure_reason,
                rollback_suggestion=record.rollback_suggestion,
                timestamp=record.timestamp,
                trace_id=record.trace_id,
                extra=record.extra,
            )
            self._db.add(orm)
            await self._db.commit()
            return record
        except Exception as exc:
            await self._db.rollback()
            raise AuditWriteError(f"audit db write failed: {exc}") from exc

    def _write_memory(self, record: AuditLogOut) -> AuditLogOut:
        """写入内存存储。失败时 AuditWriteError（仅开发/测试用）。"""
        try:
            self._memory.append(record)
            return record
        except Exception as exc:
            raise AuditWriteError(f"audit memory write failed: {exc}") from exc

    def __len__(self) -> int:
        return len(self._memory)

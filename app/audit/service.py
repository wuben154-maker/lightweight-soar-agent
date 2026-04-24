"""【处置Agent·自动化处置】审计日志服务。

- append-only：只新增、不修改、不删除（删除在数据库层通过 trigger/revoke 保障）
- 写入失败必须阻止动作执行（AuditWriteError）
- 支持查询、CSV / JSON 导出
- 保留 1 年，过期归档至 .jsonl.gz（归档由运维脚本完成，此处仅提供 purge 接口）
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta
from typing import Any

from .schemas import AuditActionType, AuditExportFormat, AuditLogOut, AuditQuery


class AuditWriteError(Exception):
    """审计写入失败。处置服务必须捕获并阻止动作执行。"""


class AuditService:
    """内存实现。生产环境由架构Agent落到 audit_logs 分区表。"""

    RETENTION_DAYS = 365

    def __init__(self) -> None:
        self._records: list[AuditLogOut] = []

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
        try:
            rec = AuditLogOut(
                action_type=action_type,
                incident_id=incident_id,
                requester=requester,
                approver=approver,
                execution_result=execution_result,
                failure_reason=failure_reason,
                rollback_suggestion=rollback_suggestion,
                trace_id=trace_id,
                extra=extra or {},
            )
            self._records.append(rec)
            return rec
        except Exception as e:  # noqa: BLE001
            raise AuditWriteError(f"audit write failed: {e}") from e

    async def query(self, q: AuditQuery) -> list[AuditLogOut]:
        results = self._records
        if q.start_time:
            results = [r for r in results if r.timestamp >= q.start_time]
        if q.end_time:
            results = [r for r in results if r.timestamp <= q.end_time]
        if q.action_type:
            results = [r for r in results if r.action_type == q.action_type]
        if q.incident_id:
            results = [r for r in results if r.incident_id == q.incident_id]
        if q.requester:
            results = [r for r in results if r.requester == q.requester]
        # 默认按时间倒序
        results = sorted(results, key=lambda r: r.timestamp, reverse=True)
        return results[q.offset : q.offset + q.limit]

    async def export(self, q: AuditQuery, fmt: AuditExportFormat) -> str:
        records = await self.query(q)
        if fmt == AuditExportFormat.JSON:
            return json.dumps(
                [r.model_dump(mode="json") for r in records],
                ensure_ascii=False,
                default=str,
            )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "audit_id",
                "action_type",
                "incident_id",
                "requester",
                "approver",
                "execution_result",
                "failure_reason",
                "rollback_suggestion",
                "timestamp",
                "trace_id",
            ]
        )
        for r in records:
            writer.writerow(
                [
                    r.audit_id,
                    r.action_type.value,
                    r.incident_id or "",
                    r.requester or "",
                    r.approver or "",
                    r.execution_result or "",
                    r.failure_reason or "",
                    r.rollback_suggestion or "",
                    r.timestamp.isoformat(),
                    r.trace_id or "",
                ]
            )
        return buf.getvalue()

    async def purge_expired(self) -> int:
        cutoff = datetime.utcnow() - timedelta(days=self.RETENTION_DAYS)
        before = len(self._records)
        self._records = [r for r in self._records if r.timestamp >= cutoff]
        return before - len(self._records)

    def __len__(self) -> int:
        return len(self._records)


_DEFAULT_SERVICE: AuditService | None = None


def get_audit_service() -> AuditService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = AuditService()
    return _DEFAULT_SERVICE

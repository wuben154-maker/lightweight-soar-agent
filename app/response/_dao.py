"""【处置Agent·自动化处置】审批与回滚候选项 DAO。

封装 approval_tasks / rollback_candidates 表的异步读写操作。
所有操作严格通过 ORM 完成，不使用原始 SQL。

P0-4 持久化：ApprovalService 和 RollbackManager 的内存状态 → 数据库。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.schemas import ApprovalTaskORM, RollbackCandidateORM

if TYPE_CHECKING:
    from uuid import UUID


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


# ========================================================================
# Approval Task DAO
# ========================================================================

async def create_approval_task(
    session: AsyncSession,
    *,
    approval_id: str,
    incident_id: "UUID",
    action_id: "UUID",
    action_type: str,
    target: str,
    severity: str,
    risk_level: str,
    requester: str,
    status: str = "pending",
    template_id: str | None = None,
    timeout_at: datetime | None = None,
) -> ApprovalTaskORM:
    """在数据库中创建一条审批任务记录。"""
    task = ApprovalTaskORM(
        id=uuid.uuid4(),
        approval_id=approval_id,
        incident_id=incident_id,
        action_id=action_id,
        action_type=action_type,
        target=target,
        severity=severity,
        risk_level=risk_level,
        requester=requester,
        status=status,
        template_id=template_id,
        timeout_at=timeout_at,
    )
    session.add(task)
    await session.flush()
    return task


async def get_approval_task(
    session: AsyncSession, approval_id: str
) -> ApprovalTaskORM | None:
    """按 approval_id（字符串）查询审批任务。"""
    stmt = select(ApprovalTaskORM).where(ApprovalTaskORM.approval_id == approval_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def update_approval_task(
    session: AsyncSession,
    approval_id: str,
    *,
    status: str | None = None,
    approver: str | None = None,
    comment: str | None = None,
    resolved_at: datetime | None = None,
) -> bool:
    """更新审批任务状态和决策信息。返回是否影响行。"""
    values: dict[str, object] = {}
    if status is not None:
        values["status"] = status
    if approver is not None:
        values["approver"] = approver
    if comment is not None:
        values["comment"] = comment
    if resolved_at is not None:
        values["resolved_at"] = resolved_at
    if not values:
        return False
    stmt = (
        update(ApprovalTaskORM)
        .where(ApprovalTaskORM.approval_id == approval_id)
        .values(**values)
    )
    result = await session.execute(stmt)
    await session.flush()
    return result.rowcount > 0


async def list_approval_tasks(
    session: AsyncSession,
    *,
    status: str | None = None,
    incident_id: "UUID | None" = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ApprovalTaskORM]:
    """查询审批任务列表，支持按 status / incident_id 过滤。"""
    stmt = select(ApprovalTaskORM)
    if status is not None:
        stmt = stmt.where(ApprovalTaskORM.status == status)
    if incident_id is not None:
        stmt = stmt.where(ApprovalTaskORM.incident_id == incident_id)
    stmt = (
        stmt.order_by(ApprovalTaskORM.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


# ========================================================================
# Rollback Candidate DAO
# ========================================================================

async def create_rollback_candidate(
    session: AsyncSession,
    *,
    execution_id: str,
    action_type: str,
    target: str,
    incident_id: "UUID",
    requester: str | None = None,
) -> RollbackCandidateORM:
    """在数据库中创建一条回滚候选项记录。"""
    candidate = RollbackCandidateORM(
        id=uuid.uuid4(),
        execution_id=execution_id,
        action_type=action_type,
        target=target,
        incident_id=incident_id,
        requester=requester,
        status="pending",
        human_confirmed=False,
        last_alert_at=_utcnow(),
        correlated_incident=False,
        rolled_back=False,
    )
    session.add(candidate)
    await session.flush()
    return candidate


async def get_rollback_candidate(
    session: AsyncSession, execution_id: str
) -> RollbackCandidateORM | None:
    """按 execution_id 查询回滚候选项。"""
    stmt = select(RollbackCandidateORM).where(
        RollbackCandidateORM.execution_id == execution_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def update_rollback_candidate(
    session: AsyncSession,
    execution_id: str,
    *,
    human_confirmed: bool | None = None,
    last_alert_at: datetime | None = None,
    correlated_incident: bool | None = None,
    rolled_back: bool | None = None,
    status: str | None = None,
    triggered_at: datetime | None = None,
    completed_at: datetime | None = None,
) -> bool:
    """更新回滚候选项状态。返回是否影响行。"""
    values: dict[str, object] = {}
    if human_confirmed is not None:
        values["human_confirmed"] = human_confirmed
    if last_alert_at is not None:
        values["last_alert_at"] = last_alert_at
    if correlated_incident is not None:
        values["correlated_incident"] = correlated_incident
    if rolled_back is not None:
        values["rolled_back"] = rolled_back
    if status is not None:
        values["status"] = status
    if triggered_at is not None:
        values["triggered_at"] = triggered_at
    if completed_at is not None:
        values["completed_at"] = completed_at
    if not values:
        return False
    stmt = (
        update(RollbackCandidateORM)
        .where(RollbackCandidateORM.execution_id == execution_id)
        .values(**values)
    )
    result = await session.execute(stmt)
    await session.flush()
    return result.rowcount > 0


async def list_pending_rollback_candidates(
    session: AsyncSession,
    *,
    window_minutes: int = 30,
) -> list[RollbackCandidateORM]:
    """查询满足自动回滚条件（超时 + 无人工确认 + 无关联事件）的候选项。

    条件：rolled_back=False, human_confirmed=False, correlated_incident=False,
          last_alert_at < now - window_minutes
    """
    from datetime import timedelta

    cutoff = _utcnow() - timedelta(minutes=window_minutes)
    stmt = (
        select(RollbackCandidateORM)
        .where(
            RollbackCandidateORM.rolled_back == False,  # noqa: E712
            RollbackCandidateORM.human_confirmed == False,  # noqa: E712
            RollbackCandidateORM.correlated_incident == False,  # noqa: E712
            RollbackCandidateORM.last_alert_at < cutoff,
        )
        .order_by(RollbackCandidateORM.created_at.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


__all__ = [
    "create_approval_task",
    "get_approval_task",
    "update_approval_task",
    "list_approval_tasks",
    "create_rollback_candidate",
    "get_rollback_candidate",
    "update_rollback_candidate",
    "list_pending_rollback_candidates",
]

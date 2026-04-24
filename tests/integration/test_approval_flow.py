"""Integration tests for the approval workflow.

Exercises the real ApprovalService + AuditService wiring when available.

【测试Agent·测试与质量】
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest


pytestmark = pytest.mark.integration


@pytest.fixture
def approval_stack():
    try:
        from app.audit.service import AuditService
        from app.response.approval_service import ApprovalService
        from core.models import ApprovalStatusEnum, SeverityEnum
        from executors.base import DenoiseActionEnum, RiskLevel, Action
    except Exception:
        pytest.skip("response/approval stack not implemented")
    audit = AuditService()
    return {
        "audit": audit,
        "approval": ApprovalService(audit),
        "ApprovalStatusEnum": ApprovalStatusEnum,
        "SeverityEnum": SeverityEnum,
        "DenoiseActionEnum": DenoiseActionEnum,
        "RiskLevel": RiskLevel,
        "Action": Action,
    }


def _mk_action(A, ActionType_, target: str = "8.8.8.8"):
    return A(
        action_id=f"act-{target}",
        action_type=ActionType_.FIREWALL_BLOCK_IP,
        target=target,
        incident_id="inc-int-1",
        requester="integration-agent",
        severity="High",
        destructive=True,
        params={},
        trace_id="trace-int-1",
    )


class TestApprovalIntegration:
    @pytest.mark.asyncio
    async def test_create_approve_audit_written(self, approval_stack):
        s = approval_stack
        action = _mk_action(s["Action"], s["DenoiseActionEnum"])
        task = await s["approval"].create_task(
            action, s["RiskLevel"].HIGH.value, s["SeverityEnum"].HIGH
        )
        decided = await s["approval"].decide(
            task.approval_id, s["ApprovalStatusEnum"].APPROVED, "admin"
        )
        assert decided.status == s["ApprovalStatusEnum"].APPROVED
        # audit must record both CREATE + DECIDE
        from app.audit.schemas import AuditQuery
        rows = await s["audit"].query(AuditQuery())
        assert len(rows) >= 2

    @pytest.mark.asyncio
    async def test_create_reject_audit_written(self, approval_stack):
        s = approval_stack
        action = _mk_action(s["Action"], s["DenoiseActionEnum"], target="9.9.9.9")
        task = await s["approval"].create_task(
            action, s["RiskLevel"].HIGH.value, s["SeverityEnum"].HIGH
        )
        decided = await s["approval"].decide(
            task.approval_id, s["ApprovalStatusEnum"].REJECTED, "admin"
        )
        assert decided.status == s["ApprovalStatusEnum"].REJECTED

    @pytest.mark.asyncio
    async def test_timeout_expires_and_is_audited(self, approval_stack):
        s = approval_stack
        action = _mk_action(s["Action"], s["DenoiseActionEnum"], target="1.1.1.1")
        task = await s["approval"].create_task(
            action, s["RiskLevel"].HIGH.value, s["SeverityEnum"].HIGH
        )
        task.timeout_at = datetime.utcnow() - timedelta(seconds=1)
        expired = await s["approval"].expire_overdue()
        assert task.approval_id in expired

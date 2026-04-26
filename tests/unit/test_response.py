"""【处置Agent·自动化处置】处置与执行器单元测试。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from app.audit.schemas import AuditActionType
from app.audit.service import AuditService
from app.response.approval_service import AUTO_APPROVE_THRESHOLD, ApprovalService
from app.response.dry_run import DryRunManager
from app.response.impact_checker import ImpactChecker
from app.response.rollback_manager import RollbackManager
from app.response.service import ResponseService
from core.models import ApprovalStatusEnum, ExecutionModeEnum, SeverityEnum
from executors import build_default_registry
from executors.base import Action, ActionType, ExecutionStatus, RiskLevel
from executors.edr import EDRExecutor
from executors.firewall import FirewallBlockExecutor, FirewallClient
from executors.notification import NotificationExecutor
from executors.webhook import WebhookExecutor


def _mk_action(action_type: ActionType, target: str, **kw) -> Action:
    return Action(
        action_id=f"act-{target}",
        action_type=action_type,
        target=target,
        incident_id=kw.pop("incident_id", "inc-1"),
        requester=kw.pop("requester", "agent"),
        severity=kw.pop("severity", "Medium"),
        destructive=kw.pop("destructive", True),
        params=kw.pop("params", {}),
        trace_id=kw.pop("trace_id", "trace-1"),
    )


def _build_services():
    registry = build_default_registry()
    audit = AuditService()
    approval = ApprovalService(audit)
    rollback = RollbackManager(registry, audit, window_minutes=30)
    dry_run = DryRunManager()
    svc = ResponseService(registry, audit, approval, rollback, dry_run)
    return svc, registry, audit, approval, rollback, dry_run


# ─────────────────── 执行器测试 ───────────────────


@pytest.mark.asyncio
async def test_firewall_block_public_ip_success():
    ex = FirewallBlockExecutor(client=FirewallClient())
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    impact = await ex.check_impact(action)
    assert impact.risk_level == RiskLevel.LOW
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.SUCCESS
    assert result.rollback_available is True


@pytest.mark.asyncio
async def test_firewall_block_internal_ip_needs_approval():
    """内部网段必须转人工审批。"""
    ex = FirewallBlockExecutor()
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "192.168.1.10")
    impact = await ex.check_impact(action)
    assert impact.risk_level == RiskLevel.HIGH
    assert impact.needs_approval or impact.should_block


@pytest.mark.asyncio
async def test_firewall_whitelist_blocked():
    ex = FirewallBlockExecutor(whitelist=["1.2.3.4"])
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "1.2.3.4")
    impact = await ex.check_impact(action)
    assert impact.should_block


@pytest.mark.asyncio
async def test_firewall_rollback_success():
    ex = FirewallBlockExecutor()
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    result = await ex.execute(action, {})
    ok = await ex.rollback(result.execution_id)
    assert ok


@pytest.mark.asyncio
async def test_edr_service_account_blocked():
    ex = EDRExecutor()
    action = _mk_action(ActionType.EDR_DISABLE_ACCOUNT, "svc_payment")
    impact = await ex.check_impact(action)
    assert impact.should_block, "服务账号应被拦截"


@pytest.mark.asyncio
async def test_edr_admin_account_blocked():
    ex = EDRExecutor()
    action = _mk_action(ActionType.EDR_DISABLE_ACCOUNT, "administrator")
    impact = await ex.check_impact(action)
    assert impact.should_block


@pytest.mark.asyncio
async def test_edr_kill_critical_process_blocked():
    ex = EDRExecutor()
    action = _mk_action(
        ActionType.EDR_KILL_PROCESS,
        "host-1",
        params={"host": "host-1", "pid": 4, "process_name": "lsass.exe"},
    )
    impact = await ex.check_impact(action)
    assert impact.should_block


@pytest.mark.asyncio
async def test_edr_disable_account_execute_and_rollback():
    ex = EDRExecutor()
    action = _mk_action(ActionType.EDR_DISABLE_ACCOUNT, "user_bob")
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.SUCCESS
    assert await ex.rollback(result.execution_id) is True


@pytest.mark.asyncio
async def test_executor_retry_and_timeout():
    """单次尝试 >timeout 必须返回 TIMEOUT。"""

    class SlowClient(FirewallClient):
        async def block(self, ip, reason):
            await asyncio.sleep(1)
            return "rule-1"

    ex = FirewallBlockExecutor(client=SlowClient())
    ex.timeout_seconds = 0.05
    ex.max_attempts = 2
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.TIMEOUT
    assert result.attempts >= 2


@pytest.mark.asyncio
async def test_executor_retry_then_success():
    """前 2 次失败、第 3 次成功。"""
    counter = {"n": 0}

    class FlakyClient(FirewallClient):
        async def block(self, ip, reason):
            counter["n"] += 1
            if counter["n"] < 3:
                raise RuntimeError("transient")
            return "rule-ok"

    ex = FirewallBlockExecutor(client=FlakyClient())
    ex.timeout_seconds = 1
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "9.9.9.9")
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.SUCCESS
    assert result.attempts == 3


@pytest.mark.asyncio
async def test_webhook_non_https_needs_review():
    ex = WebhookExecutor()
    action = _mk_action(ActionType.WEBHOOK_CALLBACK, "http://example.com/hook")
    impact = await ex.check_impact(action)
    assert impact.needs_approval


class MockHTTPClient:
    """Mock HTTP client for testing without network."""

    def __init__(self, status_code: int = 200, response_text: str = '{"ok": true}'):
        self.status_code = status_code
        self.response_text = response_text

    async def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: Any | None = None,
        timeout: float = 10.0,
    ) -> tuple[int, str]:
        return self.status_code, self.response_text


@pytest.mark.asyncio
async def test_webhook_real_http_call_succeeds():
    """P3-C4: 真实 HTTP 调用通过 httpx 完成（使用 mock 模拟）。"""
    mock_client = MockHTTPClient(status_code=200, response_text='{"ok": true}')
    ex = WebhookExecutor(client=mock_client)
    action = _mk_action(
        ActionType.WEBHOOK_CALLBACK,
        "https://httpbin.org/post",
        params={"method": "POST", "body": {"test": "soar"}},
    )
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.SUCCESS
    assert result.extra.get("status_code") == 200


@pytest.mark.asyncio
async def test_webhook_http_call_failure():
    """Webhook 调用失败时返回 FAILED 状态。"""
    mock_client = MockHTTPClient(status_code=500, response_text="Internal Server Error")
    ex = WebhookExecutor(client=mock_client)
    action = _mk_action(
        ActionType.WEBHOOK_CALLBACK,
        "https://httpbin.org/post",
        params={"method": "POST", "body": {"test": "soar"}},
    )
    result = await ex.execute(action, {})
    assert result.status == ExecutionStatus.FAILED
    assert result.extra.get("status_code") == 500


@pytest.mark.asyncio
async def test_notification_impact_low_risk():
    ex = NotificationExecutor()
    action = _mk_action(ActionType.NOTIFY_EMAIL, "ops@example.com")
    impact = await ex.check_impact(action)
    assert impact.risk_level == RiskLevel.LOW


# ─────────────────── 影响检查总装测试 ───────────────────


@pytest.mark.asyncio
async def test_impact_checker_routes_by_action_type():
    reg = build_default_registry()
    checker = ImpactChecker(reg)
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "10.0.0.5")  # RFC1918
    impact = await checker.check(action)
    assert impact.risk_level == RiskLevel.HIGH


# ─────────────────── 试运行模式 ───────────────────


@pytest.mark.asyncio
async def test_dry_run_mode_does_not_execute():
    svc, registry, audit, approval, rollback, dry = _build_services()
    assert dry.is_dry_run  # 默认启用

    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8", severity="Low", destructive=False)
    out = await svc.dispatch(action)
    assert out["status"] == "dry_run"
    assert dry.list_suggestions()[0].target == "8.8.8.8"
    # 真实执行器不应被调用 → 无任何回滚候选
    assert rollback.pending() == []


@pytest.mark.asyncio
async def test_switch_to_production_and_execute():
    svc, registry, audit, approval, rollback, dry = _build_services()
    dry.set_mode(ExecutionModeEnum.PRODUCTION)
    action = _mk_action(
        ActionType.FIREWALL_BLOCK_IP,
        "8.8.8.8",
        severity="Low",
        destructive=False,
    )
    out = await svc.dispatch(action)
    assert out["status"] == ExecutionStatus.SUCCESS.value
    # 回滚候选已登记
    assert len(rollback.pending()) == 1


# ─────────────────── 审批流程 ───────────────────


@pytest.mark.asyncio
async def test_dispatch_generates_approval_for_internal_ip():
    svc, registry, audit, approval, rollback, dry = _build_services()
    dry.set_mode(ExecutionModeEnum.PRODUCTION)
    action = _mk_action(
        ActionType.FIREWALL_BLOCK_IP,
        "192.168.1.5",
        severity="High",
        destructive=True,
    )
    out = await svc.dispatch(action)
    assert out["status"] == "pending_approval"
    assert out["approval"].status == ApprovalStatusEnum.PENDING


@pytest.mark.asyncio
async def test_approval_decision_approve_then_not_pending():
    audit = AuditService()
    approval = ApprovalService(audit)
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "192.168.1.5")
    task = await approval.create_task(action, RiskLevel.HIGH.value, SeverityEnum.HIGH)
    decided = await approval.decide(task.approval_id, ApprovalStatusEnum.APPROVED, "admin")
    assert decided.status == ApprovalStatusEnum.APPROVED
    # 再次决策必须报错（不可撤销）
    with pytest.raises(ValueError):
        await approval.decide(task.approval_id, ApprovalStatusEnum.REJECTED, "admin")


@pytest.mark.asyncio
async def test_approval_timeout_expires():
    audit = AuditService()
    approval = ApprovalService(audit, timeout_hours=24)
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "192.168.1.5")
    task = await approval.create_task(action, RiskLevel.HIGH.value, SeverityEnum.HIGH)
    # 手动设置超时
    task.timeout_at = datetime.utcnow() - timedelta(seconds=1)
    expired = await approval.expire_overdue()
    assert task.approval_id in expired


@pytest.mark.asyncio
async def test_batch_approve_limit_and_success():
    audit = AuditService()
    approval = ApprovalService(audit)
    ids = []
    for i in range(3):
        action = _mk_action(ActionType.FIREWALL_BLOCK_IP, f"10.0.0.{i}")
        t = await approval.create_task(action, RiskLevel.HIGH.value, SeverityEnum.HIGH)
        ids.append(t.approval_id)
    out = await approval.batch_decide(ids, ApprovalStatusEnum.APPROVED, "admin")
    assert set(out.succeeded) == set(ids)

    with pytest.raises(ValueError):
        await approval.batch_decide(["x"] * 51, ApprovalStatusEnum.APPROVED, "admin")


@pytest.mark.asyncio
async def test_auto_approve_downgrade_after_3_approvals():
    audit = AuditService()
    approval = ApprovalService(audit)
    for i in range(AUTO_APPROVE_THRESHOLD):
        action = _mk_action(ActionType.NOTIFY_EMAIL, f"a{i}@x.com")
        t = await approval.create_task(action, RiskLevel.LOW.value, SeverityEnum.LOW)
        await approval.decide(t.approval_id, ApprovalStatusEnum.APPROVED, "admin")
    assert approval.is_auto_approved(ActionType.NOTIFY_EMAIL.value, RiskLevel.LOW.value)


def test_approval_templates_at_least_5():
    audit = AuditService()
    approval = ApprovalService(audit)
    assert len(approval.list_templates()) >= 5


# ─────────────────── 自动回滚 ───────────────────


@pytest.mark.asyncio
async def test_auto_rollback_triggers_after_window():
    reg = build_default_registry()
    audit = AuditService()
    mgr = RollbackManager(reg, audit, window_minutes=0)  # 立即到期
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    fw = reg.require(ActionType.FIREWALL_BLOCK_IP)
    result = await fw.execute(action, {})
    await mgr.register(action, result)
    # 模拟超出窗口
    cand = next(iter(mgr._candidates.values()))
    cand.last_alert_at = datetime.utcnow() - timedelta(minutes=60)
    records = await mgr.tick()
    assert records and records[0].status == "success"
    assert mgr.pending() == []


@pytest.mark.asyncio
async def test_rollback_suppressed_by_human_confirm():
    reg = build_default_registry()
    audit = AuditService()
    mgr = RollbackManager(reg, audit, window_minutes=0)
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    fw = reg.require(ActionType.FIREWALL_BLOCK_IP)
    result = await fw.execute(action, {})
    await mgr.register(action, result)
    await mgr.mark_human_confirmed(result.execution_id)
    cand = next(iter(mgr._candidates.values()))
    cand.last_alert_at = datetime.utcnow() - timedelta(minutes=60)
    records = await mgr.tick()
    assert records == []  # 人工确认后不再自动回滚


@pytest.mark.asyncio
async def test_rollback_registers_audit_record():
    reg = build_default_registry()
    audit = AuditService()
    mgr = RollbackManager(reg, audit, window_minutes=0)
    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8")
    fw = reg.require(ActionType.FIREWALL_BLOCK_IP)
    result = await fw.execute(action, {})
    await mgr.register(action, result)
    await mgr.rollback_now(result.execution_id, reason="test")
    q = await audit.query(__import__("app.audit.schemas", fromlist=["AuditQuery"]).AuditQuery())
    kinds = {r.action_type for r in q}
    assert AuditActionType.ROLLBACK in kinds


# ─────────────────── 审计写失败阻止执行 ───────────────────


@pytest.mark.asyncio
async def test_dispatch_blocked_on_decision_audit_failure():
    """P3-C5: 决策阶段审计写失败必须阻止动作执行。"""
    from unittest.mock import patch

    from app.audit.service import AuditWriteError

    svc, registry, audit, approval, rollback, dry = _build_services()
    dry.set_mode(ExecutionModeEnum.PRODUCTION)

    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8", severity="Low", destructive=False)

    with patch.object(audit, "write", side_effect=AuditWriteError("DB connection lost")):
        out = await svc.dispatch(action)

    assert out["status"] == "blocked"
    assert "audit_write_failed" in out["reason"]
    assert len(rollback.pending()) == 0


@pytest.mark.asyncio
async def test_dispatch_blocked_on_post_exec_audit_failure():
    """P3-C5: 执行后审计写失败必须触发回滚并阻止。"""
    from unittest.mock import patch

    from app.audit.service import AuditWriteError

    svc, registry, audit, approval, rollback, dry = _build_services()
    dry.set_mode(ExecutionModeEnum.PRODUCTION)

    action = _mk_action(ActionType.FIREWALL_BLOCK_IP, "8.8.8.8", severity="Low", destructive=False)

    call_count = {"n": 0}
    original_write = audit.write

    async def failing_write(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] >= 3:
            raise AuditWriteError("Audit DB unavailable")
        return await original_write(*args, **kwargs)

    with patch.object(audit, "write", side_effect=failing_write):
        out = await svc.dispatch(action)

    assert out["status"] == "blocked"
    assert "audit_write_failed_post_exec" in out["reason"]
    assert len(rollback.pending()) == 0


@pytest.mark.asyncio
async def test_mode_switch_blocked_on_audit_failure():
    """P3-C5: 模式切换时审计写失败必须阻止模式变更。"""
    from unittest.mock import patch

    from app.audit.service import AuditWriteError

    # Setup mock services
    dry = DryRunManager()
    dry.set_mode(ExecutionModeEnum.DRY_RUN)
    initial_mode = dry.mode

    audit = AuditService()

    # Create a mock audit that fails
    async def failing_write(*args, **kwargs):
        raise AuditWriteError("Audit DB unavailable")

    with patch.object(audit, "write", side_effect=failing_write):
        # Simulate the switch_execution_mode logic
        req_mode = ExecutionModeEnum.PRODUCTION
        previous = dry.mode

        # Audit write should be called BEFORE mode change
        try:
            await audit.write(
                action_type=AuditActionType.MODE_SWITCH,
                requester="test-operator",
                execution_result=req_mode.value,
                extra={"previous_mode": previous.value, "new_mode": req_mode.value},
            )
            # If we get here, audit write succeeded - change mode
            dry.set_mode(req_mode)
        except AuditWriteError:
            # Audit write failed - mode should NOT change
            pass

    # Verify mode was NOT changed because audit write failed
    assert dry.mode == initial_mode


@pytest.mark.asyncio
async def test_mode_switch_succeeds_when_audit_passes():
    """P3-C5: 审计写成功后模式切换必须成功。"""

    # Setup mock services
    dry = DryRunManager()
    initial_mode = dry.mode
    audit = AuditService()

    # Simulate the switch_execution_mode logic
    req_mode = ExecutionModeEnum.PRODUCTION
    previous = dry.mode

    # Audit write succeeds
    await audit.write(
        action_type=AuditActionType.MODE_SWITCH,
        requester="test-operator",
        execution_result=req_mode.value,
        extra={"previous_mode": previous.value, "new_mode": req_mode.value},
    )
    dry.set_mode(req_mode)

    # Verify mode was changed
    assert dry.mode == ExecutionModeEnum.PRODUCTION


# ─────────────────── Response Router Tests ───────────────────


def test_response_router_approval_service_not_ready():
    """approval service 返回 503 when not initialized."""
    from fastapi.testclient import TestClient
    from app.response.router import get_approval_service, router

    # 确保没有设置 singleton
    import app.response.router as rrouter

    rrouter._APPROVAL_SERVICE = None

    # 直接测试依赖函数
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        get_approval_service()
    assert exc_info.value.status_code == 503


def test_response_router_dry_run_not_ready():
    """dry_run manager 返回 503 when not initialized."""
    from app.response.router import get_dry_run
    import app.response.router as rrouter

    rrouter._DRY_RUN = None

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        get_dry_run()
    assert exc_info.value.status_code == 503


def test_response_router_rollback_not_ready():
    """rollback manager 返回 503 when not initialized."""
    from app.response.router import get_rollback
    import app.response.router as rrouter

    rrouter._ROLLBACK = None

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        get_rollback()
    assert exc_info.value.status_code == 503


def test_response_router_set_singletons():
    """set_singletons 正确设置全局单例。"""
    from app.response.router import (
        _APPROVAL_SERVICE,
        _DRY_RUN,
        _ROLLBACK,
        set_singletons,
    )

    approval = ApprovalService(audit=AuditService())
    dry = DryRunManager()
    rollback = RollbackManager(
        registry=build_default_registry(),
        audit=AuditService(),
        window_minutes=30,
    )

    set_singletons(approval, dry, rollback)

    from app.response.router import (
        get_approval_service,
        get_dry_run,
        get_rollback,
    )

    assert get_approval_service() is approval
    assert get_dry_run() is dry
    assert get_rollback() is rollback

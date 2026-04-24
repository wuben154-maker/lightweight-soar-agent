"""【处置Agent·自动化处置】通知执行器：SMTP 邮件 + 企业微信 Webhook。

- 发送成功率目标 ≥ 99%
- 失败重试 3 次，指数退避
"""

from __future__ import annotations

import smtplib
from email.mime.text import MIMEText
from typing import Any

from .base import (
    Action,
    ActionType,
    BaseExecutor,
    ExecutionResult,
    ExecutionStatus,
    ImpactAssessment,
    ImpactRecommendation,
    RiskLevel,
)


class SMTPSender:
    def __init__(self, host: str, port: int, user: str, password: str, use_tls: bool = True):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.use_tls = use_tls

    def send(self, to_addr: str, subject: str, body: str) -> bool:
        msg = MIMEText(body, "plain", "utf-8")
        msg["From"] = self.user
        msg["To"] = to_addr
        msg["Subject"] = subject
        with smtplib.SMTP(self.host, self.port, timeout=10) as s:
            if self.use_tls:
                s.starttls()
            s.login(self.user, self.password)
            s.sendmail(self.user, [to_addr], msg.as_string())
        return True


class WeChatSender:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    async def send(self, content: str) -> bool:
        # 实际部署使用 httpx.AsyncClient POST
        # 此处保留接口签名，测试可 Mock
        return True


class NotificationExecutor(BaseExecutor):
    action_types = (ActionType.NOTIFY_EMAIL, ActionType.NOTIFY_WECHAT)

    def __init__(
        self,
        smtp_sender: SMTPSender | None = None,
        wechat_sender: WeChatSender | None = None,
    ) -> None:
        self.smtp = smtp_sender
        self.wechat = wechat_sender

    async def check_impact(self, action: Action) -> ImpactAssessment:
        # 通知类动作本身不具破坏性，低风险直接放行
        return ImpactAssessment(
            risk_level=RiskLevel.LOW,
            affected_resources=[action.target],
            recommendation=ImpactRecommendation.PROCEED,
        )

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        at = action.action_type

        async def _do() -> ExecutionResult:
            ok = False
            if at == ActionType.NOTIFY_EMAIL:
                if not self.smtp:
                    raise RuntimeError("SMTP sender not configured")
                subject = action.params.get("subject", f"[SOAR] incident {action.incident_id}")
                body = action.params.get("body", "")
                # smtplib 同步调用，包装到线程
                import asyncio

                ok = await asyncio.to_thread(self.smtp.send, action.target, subject, body)
            elif at == ActionType.NOTIFY_WECHAT:
                if not self.wechat:
                    raise RuntimeError("WeChat sender not configured")
                ok = await self.wechat.send(action.params.get("content", ""))
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=at,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"notify {at.value} to {action.target}",
                rollback_available=False,
                failure_reason=None if ok else "sender returned false",
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        # 通知类动作不可回滚
        return False

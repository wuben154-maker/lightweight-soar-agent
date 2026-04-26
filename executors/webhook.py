"""【处置Agent·自动化处置】Webhook 回调执行器。支持自定义 HTTP 方法 / Header / Body。"""

from __future__ import annotations

import json
from typing import Any

import httpx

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


class HTTPClient:
    """HTTP 调用抽象。生产使用 httpx.AsyncClient，测试可 Mock。"""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: Any | None = None,
        timeout: float = 10.0,
    ) -> tuple[int, str]:
        client = await self._get_client()
        try:
            response = await client.request(
                method=method,
                url=url,
                headers=headers,
                content=body.encode("utf-8") if isinstance(body, str) else body,
            )
            return response.status_code, response.text
        except httpx.TimeoutException:
            return 408, "Request timeout"
        except httpx.RequestError as e:
            return 0, str(e)


class WebhookExecutor(BaseExecutor):
    action_types = (ActionType.WEBHOOK_CALLBACK,)

    def __init__(self, client: HTTPClient | None = None) -> None:
        self.client = client or HTTPClient()

    async def check_impact(self, action: Action) -> ImpactAssessment:
        risk = RiskLevel.LOW
        rec = ImpactRecommendation.PROCEED
        url = action.target or ""
        if not url.startswith("https://"):
            return ImpactAssessment(
                risk_level=RiskLevel.MEDIUM,
                reasons=["webhook 非 HTTPS，默认转人工审批"],
                recommendation=ImpactRecommendation.REVIEW,
                affected_resources=[url],
            )
        return ImpactAssessment(risk_level=risk, recommendation=rec, affected_resources=[url])

    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        async def _do() -> ExecutionResult:
            method = action.params.get("method", "POST").upper()
            headers = action.params.get("headers", {}) or {}
            body = action.params.get("body")
            if isinstance(body, (dict, list)):
                body = json.dumps(body)
                headers.setdefault("Content-Type", "application/json")
            status_code, text = await self.client.request(
                method=method,
                url=action.target,
                headers=headers,
                body=body,
            )
            ok = 200 <= status_code < 300
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.SUCCESS if ok else ExecutionStatus.FAILED,
                message=f"{method} {action.target} -> {status_code}",
                rollback_available=False,
                failure_reason=None if ok else f"http {status_code}: {text[:200]}",
                extra={"status_code": status_code},
            )

        return await self._run_with_retry(_do, action)

    async def rollback(self, execution_id: str) -> bool:
        return False

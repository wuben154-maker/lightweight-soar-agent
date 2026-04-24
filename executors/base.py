"""【处置Agent·自动化处置】处置执行器抽象基类与公共数据模型。

所有具体执行器必须继承 BaseExecutor 并实现 execute / rollback / check_impact。
执行器遵守统一超时 (默认 30s) 与重试 (指数退避, 最多 3 次)。
"""

from __future__ import annotations

import abc
import asyncio
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ActionType(str, Enum):
    FIREWALL_BLOCK_IP = "firewall_block_ip"
    FIREWALL_UNBLOCK_IP = "firewall_unblock_ip"
    EDR_DISABLE_ACCOUNT = "edr_disable_account"
    EDR_ENABLE_ACCOUNT = "edr_enable_account"
    EDR_KILL_PROCESS = "edr_kill_process"
    EDR_ISOLATE_FILE = "edr_isolate_file"
    NOTIFY_EMAIL = "notify_email"
    NOTIFY_WECHAT = "notify_wechat"
    WEBHOOK_CALLBACK = "webhook_callback"


class RiskLevel(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class ExecutionStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"
    TIMEOUT = "timeout"
    BLOCKED = "blocked"
    DRY_RUN = "dry_run"


class ImpactRecommendation(str, Enum):
    PROCEED = "proceed"
    REVIEW = "review"
    ABORT = "abort"


@dataclass
class Action:
    """处置动作。由处置决策层生成，传给具体执行器。"""

    action_id: str
    action_type: ActionType
    target: str  # IP / user / process_id / url 等
    params: dict[str, Any] = field(default_factory=dict)
    incident_id: str | None = None
    requester: str | None = None
    severity: str = "Medium"
    destructive: bool = True  # 是否破坏性，影响是否需要审批
    trace_id: str | None = None


@dataclass
class ImpactAssessment:
    risk_level: RiskLevel
    affected_resources: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    recommendation: ImpactRecommendation = ImpactRecommendation.PROCEED

    @property
    def should_block(self) -> bool:
        return self.recommendation == ImpactRecommendation.ABORT

    @property
    def needs_approval(self) -> bool:
        return self.recommendation == ImpactRecommendation.REVIEW


@dataclass
class ExecutionResult:
    execution_id: str
    action_id: str
    action_type: ActionType
    status: ExecutionStatus
    message: str = ""
    rollback_available: bool = False
    failure_reason: str | None = None
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    attempts: int = 1
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def new_id(cls) -> str:
        return f"exec-{uuid.uuid4().hex[:16]}"


class ExecutorError(Exception):
    pass


class ExecutorTimeout(ExecutorError):  # noqa: N818
    pass


DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_BASE = 0.5  # 0.5s, 1s, 2s ...


async def _retry(
    coro_factory: Callable[[], Awaitable[Any]],
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    retry_on: tuple = (Exception,),
) -> Any:
    """通用指数退避重试封装，单次 attempt 受 timeout 限制。"""
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await asyncio.wait_for(coro_factory(), timeout=timeout)
        except asyncio.TimeoutError:
            last_exc = ExecutorTimeout(f"attempt {attempt} timed out after {timeout}s")
        except retry_on as e:  # noqa: PERF203
            last_exc = e
        if attempt < max_attempts:
            sleep_s = backoff_base * (2 ** (attempt - 1)) + random.uniform(0, 0.2)  # noqa: S311
            await asyncio.sleep(sleep_s)
    assert last_exc is not None
    raise last_exc


class BaseExecutor(abc.ABC):
    """处置执行器抽象基类。"""

    action_types: tuple[ActionType, ...] = ()
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS

    def supports(self, action_type: ActionType) -> bool:
        return action_type in self.action_types

    @abc.abstractmethod
    async def execute(self, action: Action, context: dict[str, Any]) -> ExecutionResult:
        """实际执行处置动作。必须实现超时与重试。"""

    @abc.abstractmethod
    async def rollback(self, execution_id: str) -> bool:
        """回滚指定执行ID对应的动作。返回 True 代表回滚成功。"""

    @abc.abstractmethod
    async def check_impact(self, action: Action) -> ImpactAssessment:
        """执行前影响范围评估。高风险必须返回 abort / review。"""

    async def _run_with_retry(
        self,
        fn: Callable[[], Awaitable[ExecutionResult]],
        action: Action,
    ) -> ExecutionResult:
        attempt_count = 0

        async def _wrapped() -> ExecutionResult:
            nonlocal attempt_count
            attempt_count += 1
            return await fn()

        started = time.time()
        try:
            result = await _retry(
                _wrapped,
                timeout=self.timeout_seconds,
                max_attempts=self.max_attempts,
            )
            result.attempts = attempt_count
            result.finished_at = time.time()
            return result
        except ExecutorTimeout as e:
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.TIMEOUT,
                message=str(e),
                failure_reason="timeout",
                started_at=started,
                finished_at=time.time(),
                attempts=attempt_count or self.max_attempts,
            )
        except Exception as e:  # noqa: BLE001
            return ExecutionResult(
                execution_id=ExecutionResult.new_id(),
                action_id=action.action_id,
                action_type=action.action_type,
                status=ExecutionStatus.FAILED,
                message=f"executor error: {e}",
                failure_reason=repr(e),
                started_at=started,
                finished_at=time.time(),
                attempts=attempt_count or self.max_attempts,
            )

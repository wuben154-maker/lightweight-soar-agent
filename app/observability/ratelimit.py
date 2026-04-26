"""基于 Redis/内存的简单 IP 限流中间件（滑动窗口·分钟粒度）。

【部署Agent·部署与运维】
默认 RATE_LIMIT_PER_MINUTE=100；超限返回 429 并带 Retry-After。
未配置 Redis 时退回到进程内内存计数（单进程场景可用；多 worker 建议启用 Redis）。

⚠️ 注意：RateLimitMiddleware / SecurityHeadersMiddleware 已迁移至 core/middleware.py
本文件保留 RateLimitMiddleware 的 Redis 扩展点预留，供未来多进程场景使用。
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_EXEMPT_PATHS = {"/health", "/ready", "/metrics", "/healthz"}


class _MemoryBucket:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, now: float, window: float = 60.0) -> tuple[bool, int]:
        q = self._buckets[key]
        threshold = now - window
        while q and q[0] < threshold:
            q.popleft()
        if len(q) >= self.limit:
            retry = int(window - (now - q[0])) + 1 if q else 1
            return False, max(retry, 1)
        q.append(now)
        return True, 0


# ⚠️ 注意：RateLimitMiddleware 已迁移至 core/middleware.py
# 本类作为 Redis 扩展点预留，未来多进程限流时使用


class RateLimitMiddleware(BaseHTTPMiddleware):
    """预留：Redis 支持的限流中间件（当前使用 core.middleware 版本）。

    未来可扩展为：
    - 多 worker 共享 Redis 计数
    - 分布式滑动窗口
    - 更精细的限流策略（per-user / per-api-key）
    """

    def __init__(self, app: Any, limit_per_minute: int | None = None) -> None:
        super().__init__(app)
        self.limit = int(limit_per_minute or os.getenv("RATE_LIMIT_PER_MINUTE", "100"))
        self._memory = _MemoryBucket(self.limit)

    async def dispatch(self, request: Request, call_next):
        if request.url.path in _EXEMPT_PATHS:
            return await call_next(request)
        key = f"rl:{self._client_ip(request)}"
        allowed, retry = self._memory.hit(key, time.monotonic())
        if not allowed:
            return JSONResponse(
                {
                    "code": 429,
                    "msg": "rate_limit_exceeded",
                    "data": {"retry_after": retry, "limit_per_minute": self.limit},
                },
                status_code=429,
                headers={"Retry-After": str(retry)},
            )
        response: Response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(self.limit))
        return response

    @staticmethod
    def _client_ip(request: Request) -> str:
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

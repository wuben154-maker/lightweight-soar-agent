"""
【安全Agent·安全与合规】
全局中间件：
- TraceIdMiddleware：注入 trace_id（X-Trace-ID 响应头 + request.state + log ContextVar）
- SecurityHeadersMiddleware：强制注入 4 个安全响应头
- RateLimitMiddleware：基于 IP 的滑动窗口限流（全局 + 登录接口更严格）
- HTTPSRedirectMiddleware：生产环境非 HTTPS 强制跳转
- ExceptionHandlingMiddleware：统一错误响应 {code,msg,data,trace_id}，不暴露堆栈
"""
from __future__ import annotations

import os
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from core.exceptions import ErrorCode, SOARException, default_message
from core.log import get_logger, set_trace_id
from core.security import SlidingWindowRateLimiter

try:
    from core.metrics import rate_limit_hits_total  # type: ignore[attr-defined]
except ImportError:  # 架构 Agent 指标模块可能尚未包含该计数器
    rate_limit_hits_total = None  # type: ignore[assignment]

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-XSS-Protection": "1; mode=block",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}

PUBLIC_PATHS = {"/health", "/metrics"}

DEFAULT_GLOBAL_RATE = int(os.environ.get("RATE_LIMIT_PER_MIN", "100"))
LOGIN_RATE = int(os.environ.get("LOGIN_RATE_LIMIT_PER_MIN", "10"))

_logger = get_logger(__name__)


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class TraceIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        trace_id = request.headers.get("x-trace-id") or uuid.uuid4().hex
        request.state.trace_id = trace_id
        set_trace_id(trace_id)
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        global_per_min: int = DEFAULT_GLOBAL_RATE,
        login_per_min: int = LOGIN_RATE,
    ) -> None:
        super().__init__(app)
        self._global = SlidingWindowRateLimiter(global_per_min, 60)
        self._login = SlidingWindowRateLimiter(login_per_min, 60)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in PUBLIC_PATHS:
            return await call_next(request)
        ip = _client_ip(request)
        is_login = path.endswith("/auth/login")
        limiter = self._login if is_login else self._global
        try:
            limiter.check(ip)
        except SOARException as exc:
            if rate_limit_hits_total is not None:
                try:
                    rate_limit_hits_total.labels(
                        scope="login" if is_login else "global"
                    ).inc()
                except Exception:  # noqa: BLE001
                    pass
            return _soar_error_response(exc, request)
        return await call_next(request)


class HTTPSRedirectMiddleware(BaseHTTPMiddleware):
    """仅在 APP_ENV=production 且请求非 HTTPS 时 308 重定向。"""

    async def dispatch(self, request: Request, call_next):
        if os.environ.get("APP_ENV") == "production":
            proto = request.headers.get("x-forwarded-proto", request.url.scheme)
            if proto != "https":
                url = request.url.replace(scheme="https")
                return RedirectResponse(url=str(url), status_code=308)
        return await call_next(request)


class ExceptionHandlingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            return await call_next(request)
        except SOARException as exc:
            return _soar_error_response(exc, request)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("unhandled_exception: %s", exc.__class__.__name__)
            return JSONResponse(
                status_code=500,
                content={
                    "code": int(ErrorCode.INTERNAL_ERROR),
                    "msg": default_message(ErrorCode.INTERNAL_ERROR),
                    "data": None,
                    "trace_id": getattr(request.state, "trace_id", None),
                },
            )


def _soar_error_response(exc: SOARException, request: Request) -> JSONResponse:
    body = exc.to_dict()
    body["trace_id"] = getattr(request.state, "trace_id", None)
    return JSONResponse(status_code=exc.http_status, content=body)


def install_middleware(app: FastAPI) -> None:
    """统一安装中间件。注意 Starlette 中后 add 的 middleware 最外层先执行。

    期望外→内执行顺序：
      TraceId → HTTPSRedirect → RateLimit → SecurityHeaders → Exception → route
    因此 add 顺序为反向：先 Exception，最后 TraceId。
    """
    app.add_middleware(ExceptionHandlingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(HTTPSRedirectMiddleware)
    app.add_middleware(TraceIdMiddleware)

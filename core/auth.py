"""
【安全Agent·安全与合规】
FastAPI 认证与授权依赖项：
- get_current_user：解析 Bearer Token → CurrentUser
- require_admin / require_analyst：RBAC 角色控制
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import get_settings
from core.exceptions import ForbiddenError, UnauthorizedError
from core.security import LoginFailureTracker, decode_token

Role = Literal["admin", "analyst"]

_bearer = HTTPBearer(auto_error=False)


def _build_login_tracker() -> LoginFailureTracker:
    s = get_settings()
    return LoginFailureTracker(
        max_failures=s.login_max_failures,
        window_seconds=s.login_failure_window_seconds,
    )


_login_tracker = _build_login_tracker()


def get_login_tracker() -> LoginFailureTracker:
    """FastAPI 依赖项：返回进程单例的登录失败追踪器。

    阈值来自 core.config.Settings（env:
    SOAR_LOGIN_MAX_FAILURES / SOAR_LOGIN_FAILURE_WINDOW_SECONDS）。
    """
    return _login_tracker


@dataclass(frozen=True)
class CurrentUser:
    username: str
    role: Role
    jti: str
    exp: int


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise UnauthorizedError("缺少 Bearer Token")
    payload = decode_token(creds.credentials)
    role = payload.get("role")
    if role not in ("admin", "analyst"):
        raise UnauthorizedError("Token 角色非法")
    user = CurrentUser(
        username=payload["sub"],
        role=role,  # type: ignore[arg-type]
        jti=payload["jti"],
        exp=int(payload["exp"]),
    )
    request.state.current_user = user
    return user


async def require_admin(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if user.role != "admin":
        raise ForbiddenError("需要 admin 权限")
    return user


async def require_analyst(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if user.role not in ("admin", "analyst"):
        raise ForbiddenError("需要 analyst 或 admin 权限")
    return user

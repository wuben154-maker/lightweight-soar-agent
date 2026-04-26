"""
【安全Agent·安全与合规】
认证与用户管理 API 路由（替换此前的占位实现）。

端点（在 app/api/router.py 以 /api/v1 前缀挂载）：
- POST   /api/v1/auth/login        登录（返回 JWT）
- POST   /api/v1/auth/logout       登出（Token 加入黑名单）
- POST   /api/v1/auth/refresh      刷新 Token
- GET    /api/v1/auth/me           获取当前用户
- POST   /api/v1/users             创建用户（admin only）
- GET    /api/v1/users             用户列表（admin only）
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth import (
    CurrentUser,
    get_current_user,
    get_login_tracker,
    require_admin,
)
from core.db import get_session
from core.exceptions import (
    InvalidParamError,
    NotFoundError,
    RateLimitedError,
    UnauthorizedError,
)
from core.log import get_logger, mask_ip, mask_username
from core.schemas import UserORM
from core.security import (
    ACCESS_TOKEN_EXPIRE_SECONDS,
    TokenBlacklist,
    create_access_token,
    hash_password,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

_logger = get_logger(__name__)


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 standard OAuth2 token type
    expires_in: int


class UserOut(BaseModel):
    id: int
    username: str
    email: str | None
    role: str
    enabled: bool

    model_config = {"from_attributes": True}


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=256)
    email: str | None = Field(default=None, max_length=255)
    role: Literal["admin", "analyst"] = "analyst"

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str) -> str:
        validate_password_strength(v)
        return v


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=TokenOut)
async def login(
    body: LoginIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    tracker=Depends(get_login_tracker),
) -> TokenOut:
    ip = _client_ip(request)

    if tracker.is_locked(ip):
        _logger.warning(
            "login_locked",
            extra={"ip": mask_ip(ip), "username": mask_username(body.username)},
        )
        raise RateLimitedError("登录失败次数过多，账户已临时锁定")

    result = await session.execute(select(UserORM).where(UserORM.username == body.username))
    user = result.scalar_one_or_none()

    if user is None or not user.enabled or not verify_password(body.password, user.hashed_password):
        tracker.record_failure(ip)
        _logger.info(
            "login_failed",
            extra={"ip": mask_ip(ip), "username": mask_username(body.username)},
        )
        raise UnauthorizedError("用户名或密码错误")

    tracker.clear(ip)
    user.last_login_at = datetime.now(tz=timezone.utc)
    await session.flush()

    token, jti, expires_in = create_access_token(subject=user.username, role=user.role)
    _logger.info(
        "login_success",
        extra={
            "ip": mask_ip(ip),
            "username": mask_username(user.username),
            "jti": jti,
        },
    )
    return TokenOut(access_token=token, expires_in=expires_in)


@router.post("/logout")
async def logout(user: CurrentUser = Depends(get_current_user)) -> dict:
    TokenBlacklist.instance().revoke(user.jti, float(user.exp))
    _logger.info(
        "logout",
        extra={"username": mask_username(user.username), "jti": user.jti},
    )
    return {"code": 200, "msg": "success", "data": None}


@router.post("/refresh", response_model=TokenOut)
async def refresh(user: CurrentUser = Depends(get_current_user)) -> TokenOut:
    TokenBlacklist.instance().revoke(user.jti, float(user.exp))
    token, _jti, expires_in = create_access_token(
        subject=user.username,
        role=user.role,
        expires_in=ACCESS_TOKEN_EXPIRE_SECONDS,
    )
    return TokenOut(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserOut)
async def me(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    result = await session.execute(select(UserORM).where(UserORM.username == user.username))
    orm = result.scalar_one_or_none()
    if orm is None:
        raise NotFoundError("用户不存在")
    return UserOut.model_validate(orm)


@users_router.post("", response_model=UserOut)
async def create_user(
    body: UserCreateIn,
    _admin: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    try:
        orm = UserORM(
            username=body.username,
            hashed_password=hash_password(body.password),
            email=body.email,
            role=body.role,
            enabled=True,
        )
        session.add(orm)
        await session.flush()
    except IntegrityError as exc:
        raise InvalidParamError("用户名已存在") from exc
    return UserOut.model_validate(orm)


@users_router.get("", response_model=list[UserOut])
async def list_users(
    _admin: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    result = await session.execute(select(UserORM).order_by(UserORM.id))
    return [UserOut.model_validate(u) for u in result.scalars().all()]


class UserUpdateIn(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    role: Literal["admin", "analyst"] | None = None
    enabled: bool | None = None


@users_router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int = Path(...),
    body: UserUpdateIn = ...,
    _admin: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    result = await session.execute(select(UserORM).where(UserORM.id == user_id))
    orm = result.scalar_one_or_none()
    if orm is None:
        raise NotFoundError("用户不存在")
    if body.email is not None:
        orm.email = body.email
    if body.role is not None:
        orm.role = body.role
    if body.enabled is not None:
        orm.enabled = body.enabled
    await session.flush()
    return UserOut.model_validate(orm)


@users_router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: int = Path(...),
    _admin: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> None:
    result = await session.execute(select(UserORM).where(UserORM.id == user_id))
    orm = result.scalar_one_or_none()
    if orm is None:
        raise NotFoundError("用户不存在")
    await session.delete(orm)


__all__ = ["router", "users_router"]

"""
【安全Agent·安全与合规】
安全工具模块：密码哈希、JWT 签发与校验、Token 黑名单、速率限制器、
登录失败追踪。对齐 core/exceptions.py 的异常体系。

强制约束：
- 所有密钥从环境变量读取，禁止硬编码。
- bcrypt cost=12，JWT HS256，Token 默认过期 24h。
- 黑名单与限流均支持内存实现，生产建议接入 Redis。
"""
from __future__ import annotations

import hmac
import os
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from core.exceptions import (
    ErrorCode,
    ForbiddenError,
    InvalidParamError,
    RateLimitedError,
    UnauthorizedError,
)

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS = 86_400  # 24h
BCRYPT_COST = 12
MIN_PASSWORD_LENGTH = 8


def _get_jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET_KEY", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY 未配置或长度不足 32 字节，禁止启动。"
        )
    return secret


# ---------- 密码哈希 ----------
def validate_password_strength(password: str) -> None:
    """密码最少 8 位，含大小写字母与数字。"""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidParamError("密码长度必须 >= 8")
    if not any(c.isupper() for c in password):
        raise InvalidParamError("密码必须包含大写字母")
    if not any(c.islower() for c in password):
        raise InvalidParamError("密码必须包含小写字母")
    if not any(c.isdigit() for c in password):
        raise InvalidParamError("密码必须包含数字")


def hash_password(password: str) -> str:
    validate_password_strength(password)
    salt = bcrypt.gensalt(rounds=BCRYPT_COST)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ---------- JWT ----------
def create_access_token(
    subject: str,
    role: str,
    extra_claims: dict[str, Any] | None = None,
    expires_in: int = ACCESS_TOKEN_EXPIRE_SECONDS,
) -> tuple[str, str, int]:
    """返回 (token, jti, expires_in)。jti 用于黑名单撤销。"""
    now = datetime.now(tz=timezone.utc)
    jti = secrets.token_urlsafe(16)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "jti": jti,
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)
    return token, jti, expires_in


def decode_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Token 已过期") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Token 无效") from exc
    if TokenBlacklist.instance().is_revoked(payload["jti"]):
        raise UnauthorizedError("Token 已被撤销")
    return payload


# ---------- Token 黑名单（单例，内存实现） ----------
class TokenBlacklist:
    _instance: "TokenBlacklist | None" = None
    _singleton_lock = threading.Lock()

    def __init__(self) -> None:
        self._revoked: dict[str, float] = {}
        self._lock = threading.Lock()

    @classmethod
    def instance(cls) -> "TokenBlacklist":
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset(cls) -> None:  # 测试用
        with cls._singleton_lock:
            cls._instance = None

    def revoke(self, jti: str, expires_at: float) -> None:
        with self._lock:
            self._revoked[jti] = expires_at
            self._gc_locked()

    def is_revoked(self, jti: str) -> bool:
        with self._lock:
            exp = self._revoked.get(jti)
            if exp is None:
                return False
            if exp < time.time():
                self._revoked.pop(jti, None)
                return False
            return True

    def _gc_locked(self) -> None:
        now = time.time()
        for k in [k for k, v in self._revoked.items() if v < now]:
            self._revoked.pop(k, None)


# ---------- 速率限制（滑动窗口） ----------
@dataclass
class _Window:
    timestamps: deque = field(default_factory=deque)


class SlidingWindowRateLimiter:
    def __init__(self, max_events: int, window_seconds: int) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._buckets: dict[str, _Window] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.time()
        with self._lock:
            w = self._buckets.setdefault(key, _Window())
            cutoff = now - self.window_seconds
            while w.timestamps and w.timestamps[0] < cutoff:
                w.timestamps.popleft()
            if len(w.timestamps) >= self.max_events:
                raise RateLimitedError(
                    f"速率超限：{self.max_events}/{self.window_seconds}s",
                    code=ErrorCode.RATE_LIMITED,
                )
            w.timestamps.append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)


# ---------- 登录失败追踪 ----------
class LoginFailureTracker:
    """同 IP 5 分钟内失败 N 次则封锁 window 秒。"""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque] = {}
        self._lock = threading.Lock()

    def record_failure(self, ip: str) -> None:
        now = time.time()
        with self._lock:
            dq = self._failures.setdefault(ip, deque())
            cutoff = now - self.window_seconds
            while dq and dq[0] < cutoff:
                dq.popleft()
            dq.append(now)

    def is_locked(self, ip: str) -> bool:
        now = time.time()
        with self._lock:
            dq = self._failures.get(ip)
            if not dq:
                return False
            cutoff = now - self.window_seconds
            while dq and dq[0] < cutoff:
                dq.popleft()
            return len(dq) >= self.max_failures

    def clear(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)


# ---------- 权限工具 ----------
def ensure_role(actual: str, required: str) -> None:
    """严格 RBAC 校验：admin 不隐含 analyst 权限。"""
    if actual != required:
        raise ForbiddenError(f"需要 {required} 权限")


# ---------- 常量时间比较（防时序攻击） ----------
def constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))

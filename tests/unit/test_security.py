"""
【安全Agent·安全与合规】
安全模块单元测试：
- 密码哈希/校验/强度校验
- JWT 生成/过期/黑名单
- 速率限制触发
- 登录失败追踪
- 权限依赖（admin/analyst）
- 输入校验防 SQL 注入（参数化查询 smoke test）
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest

os.environ.setdefault("JWT_SECRET_KEY", "x" * 48)

from core.auth import require_admin, require_analyst  # noqa: E402
from core.exceptions import (  # noqa: E402
    ForbiddenError,
    InvalidParamError,
    RateLimitedError,
    UnauthorizedError,
)
from core.security import (  # noqa: E402
    ACCESS_TOKEN_EXPIRE_SECONDS,
    LoginFailureTracker,
    SlidingWindowRateLimiter,
    TokenBlacklist,
    create_access_token,
    decode_token,
    hash_password,
    validate_password_strength,
    verify_password,
)


# --------------------------------------------------------------------- #
# 密码
# --------------------------------------------------------------------- #
class TestPassword:
    def test_hash_and_verify(self):
        h = hash_password("StrongPass123")
        assert h != "StrongPass123"
        assert verify_password("StrongPass123", h) is True
        assert verify_password("wrong", h) is False

    def test_weak_password_too_short(self):
        with pytest.raises(InvalidParamError):
            validate_password_strength("Abc123")

    def test_weak_password_no_upper(self):
        with pytest.raises(InvalidParamError):
            validate_password_strength("abcdef123")

    def test_weak_password_no_digit(self):
        with pytest.raises(InvalidParamError):
            validate_password_strength("AbcdefGhij")


# --------------------------------------------------------------------- #
# JWT
# --------------------------------------------------------------------- #
class TestJWT:
    def setup_method(self):
        TokenBlacklist.reset()

    def test_create_and_decode(self):
        token, jti, expires_in = create_access_token("alice", "admin")
        assert expires_in == ACCESS_TOKEN_EXPIRE_SECONDS
        payload = decode_token(token)
        assert payload["sub"] == "alice"
        assert payload["role"] == "admin"
        assert payload["jti"] == jti

    def test_expired_token(self):
        token, _, _ = create_access_token("alice", "admin", expires_in=-1)
        with pytest.raises(UnauthorizedError):
            decode_token(token)

    def test_tampered_token(self):
        token, _, _ = create_access_token("alice", "admin")
        bad = token[:-4] + ("aaaa" if not token.endswith("aaaa") else "bbbb")
        with pytest.raises(UnauthorizedError):
            decode_token(bad)

    def test_wrong_secret(self):
        token = jwt.encode(
            {
                "sub": "alice",
                "role": "admin",
                "iat": int(datetime.now(timezone.utc).timestamp()),
                "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
                "jti": "abc",
            },
            "wrong-secret-of-sufficient-length-xxxxxxxxxx",
            algorithm="HS256",
        )
        with pytest.raises(UnauthorizedError):
            decode_token(token)

    def test_revoked_token(self):
        token, jti, expires_in = create_access_token("alice", "admin")
        TokenBlacklist.instance().revoke(jti, time.time() + expires_in)
        with pytest.raises(UnauthorizedError):
            decode_token(token)


# --------------------------------------------------------------------- #
# 速率限制
# --------------------------------------------------------------------- #
class TestRateLimit:
    def test_within_limit(self):
        rl = SlidingWindowRateLimiter(max_events=3, window_seconds=60)
        for _ in range(3):
            rl.check("1.1.1.1")

    def test_exceeds_limit(self):
        rl = SlidingWindowRateLimiter(max_events=2, window_seconds=60)
        rl.check("1.1.1.1")
        rl.check("1.1.1.1")
        with pytest.raises(RateLimitedError):
            rl.check("1.1.1.1")

    def test_per_ip_independent(self):
        rl = SlidingWindowRateLimiter(max_events=1, window_seconds=60)
        rl.check("1.1.1.1")
        rl.check("2.2.2.2")  # 不同 IP 独立计数


# --------------------------------------------------------------------- #
# 登录失败追踪
# --------------------------------------------------------------------- #
class TestLoginFailures:
    def test_lock_after_threshold(self):
        t = LoginFailureTracker(max_failures=3, window_seconds=60)
        for _ in range(3):
            t.record_failure("9.9.9.9")
        assert t.is_locked("9.9.9.9") is True
        assert t.is_locked("8.8.8.8") is False

    def test_clear_on_success(self):
        t = LoginFailureTracker(max_failures=2, window_seconds=60)
        t.record_failure("9.9.9.9")
        t.record_failure("9.9.9.9")
        t.clear("9.9.9.9")
        assert t.is_locked("9.9.9.9") is False

    def test_tracker_uses_config_thresholds(self):
        """验证 LoginFailureTracker 从 core.config.Settings 读取阈值。"""
        from core.auth import get_login_tracker
        from core.config import get_settings

        s = get_settings()
        tracker = get_login_tracker()
        assert tracker.max_failures == s.login_max_failures
        assert tracker.window_seconds == s.login_failure_window_seconds


# --------------------------------------------------------------------- #
# 权限依赖
# --------------------------------------------------------------------- #
class _FakeUser:
    def __init__(self, role: str) -> None:
        self.username = "u"
        self.role = role
        self.jti = "j"
        self.exp = 0


@pytest.mark.asyncio
async def test_require_admin_pass():
    u = _FakeUser("admin")
    out = await require_admin(user=u)  # type: ignore[arg-type]
    assert out is u


@pytest.mark.asyncio
async def test_require_admin_denied_for_analyst():
    u = _FakeUser("analyst")
    with pytest.raises(ForbiddenError):
        await require_admin(user=u)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_require_analyst_allows_both():
    for role in ("admin", "analyst"):
        await require_analyst(user=_FakeUser(role))  # type: ignore[arg-type]


# --------------------------------------------------------------------- #
# SQL 注入防护：Pydantic 校验 + SQLAlchemy 参数化查询
# --------------------------------------------------------------------- #
class TestInjectionGuards:
    def test_username_pattern_rejects_injection(self):
        from app.api.auth import UserCreateIn

        with pytest.raises(Exception):
            UserCreateIn(
                username="admin'; DROP TABLE users;--",
                password="StrongPass123",
                role="admin",
            )

    def test_username_allowed_charset(self):
        from app.api.auth import UserCreateIn

        body = UserCreateIn(
            username="alice_01", password="StrongPass123", role="analyst"
        )
        assert body.username == "alice_01"

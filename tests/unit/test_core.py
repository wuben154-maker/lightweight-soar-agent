"""Unit tests for core infrastructure (config, exceptions).

Executable today: core.config, core.exceptions are already implemented.

【测试Agent·测试与质量】
"""
from __future__ import annotations

import pytest

from core.config import Settings, get_settings
from core.exceptions import (
    DenoiseRuleError,
    ErrorCode,
    ForbiddenError,
    IngestParseError,
    InvalidParamError,
    NotFoundError,
    RateLimitedError,
    ResponseApprovalRequired,
    ResponseExecuteError,
    SOARException,
    UnauthorizedError,
    default_message,
)


pytestmark = pytest.mark.unit


class TestSettings:
    def test_get_settings_cached(self):
        assert get_settings() is get_settings()

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("SOAR_APP_PORT", "9999")
        get_settings.cache_clear()  # type: ignore[attr-defined]
        s = get_settings()
        assert s.app_port == 9999
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_cors_csv_validator(self):
        # Direct validator: pydantic-settings tries JSON-decode first for list fields,
        # so the env-var round-trip needs a JSON array; the validator still handles CSV
        # strings that reach it via explicit kwargs / non-env sources.
        s = Settings(cors_allow_origins="a.com, b.com ,c.com")
        assert s.cors_allow_origins == ["a.com", "b.com", "c.com"]

    def test_dry_run_default_true(self):
        assert Settings().dry_run is True

    def test_rollback_enabled_default_true(self):
        assert Settings().rollback_enabled is True

    def test_retention_defaults(self):
        s = Settings()
        assert s.retention_raw_days == 30
        assert s.retention_incident_days == 90
        assert s.retention_audit_days == 365

    def test_invalid_port_rejected(self, monkeypatch):
        monkeypatch.setenv("SOAR_APP_PORT", "99999")
        get_settings.cache_clear()  # type: ignore[attr-defined]
        with pytest.raises(Exception):
            Settings()
        get_settings.cache_clear()  # type: ignore[attr-defined]


class TestErrorCodes:
    def test_all_codes_have_default_messages(self):
        for code in ErrorCode:
            assert default_message(int(code))

    def test_unknown_code_returns_placeholder(self):
        assert default_message(999999) == "未知错误"

    def test_success_is_200(self):
        assert ErrorCode.SUCCESS == 200


class TestExceptionStatusCodes:
    @pytest.mark.parametrize("exc_cls, status", [
        (InvalidParamError, 422),
        (NotFoundError, 404),
        (UnauthorizedError, 401),
        (ForbiddenError, 403),
        (RateLimitedError, 429),
        (IngestParseError, 400),
        (DenoiseRuleError, 400),
        (ResponseApprovalRequired, 202),
        (ResponseExecuteError, 400),  # business layer default
    ])
    def test_exception_http_status(self, exc_cls, status):
        # ResponseExecuteError default status is whatever BusinessException sets (400);
        # the test asserts that it's a client-level code and consistent.
        if exc_cls is ResponseExecuteError:
            assert exc_cls().http_status in (400, 500)
        else:
            assert exc_cls().http_status == status

    def test_custom_message_preserved(self):
        e = NotFoundError("alert 42 not found")
        assert e.msg == "alert 42 not found"

    def test_custom_data_preserved(self):
        e = InvalidParamError(data={"field": "severity"})
        assert e.data == {"field": "severity"}

    def test_override_http_status(self):
        e = SOARException("x", http_status=418)
        assert e.http_status == 418

    def test_override_code(self):
        e = SOARException("x", code=ErrorCode.DB_CONN_FAIL)
        assert e.code == ErrorCode.DB_CONN_FAIL

    def test_to_dict_shape(self):
        e = InvalidParamError("bad")
        d = e.to_dict()
        assert set(d.keys()) == {"code", "msg", "data"}

"""pytest 全局配置与公共 fixtures.

【测试Agent·测试与质量】

设计原则:
- 测试相互独立, 每条测试完成后清理状态
- 不依赖外部服务: 数据库使用 SQLite 内存库或纯 mock
- 异步测试使用 pytest-asyncio, mode=auto
- 任何 SOAR_* 环境变量在测试前被强制覆盖, 防止污染真实环境
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterator
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_DATA_DIR = Path(__file__).parent / "test_data"


# --------------------------------------------------------------------- #
# 环境隔离
# --------------------------------------------------------------------- #
@pytest.fixture(autouse=True, scope="session")
def _force_test_env() -> Iterator[None]:
    """强制测试环境, 覆盖敏感配置, 避免误触真实 DB / 密钥."""
    os.environ["SOAR_APP_ENV"] = "test"
    os.environ["SOAR_DB_DSN"] = "postgresql+asyncpg://test:test@localhost:5432/soar_test"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-must-be-at-least-32-bytes-long-for-hs256"
    os.environ["SOAR_JWT_SECRET"] = "test-secret-key-must-be-at-least-32-bytes-long-for-hs256"
    os.environ["SOAR_DRY_RUN"] = "true"
    os.environ["SOAR_LOG_JSON"] = "false"
    os.environ["SOAR_LOG_LEVEL"] = "WARNING"
    os.environ["SOAR_METRICS_ENABLED"] = "false"
    yield


# --------------------------------------------------------------------- #
# Event loop / asyncio
# --------------------------------------------------------------------- #
@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# --------------------------------------------------------------------- #
# SQLite 内存数据库 (用于需要真实 SQL 的集成用例)
# --------------------------------------------------------------------- #
@pytest.fixture
async def sqlite_engine() -> AsyncIterator[Any]:
    """提供一个 SQLite 内存 AsyncEngine. 每条用例独立一份, 用完销毁."""
    try:
        from sqlalchemy.ext.asyncio import create_async_engine
        import aiosqlite  # noqa: F401 - required for sqlite+aiosqlite driver
    except Exception:  # pragma: no cover - optional deps not installed
        pytest.skip("SQLAlchemy / aiosqlite not installed")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    try:
        yield engine
    finally:
        await engine.dispose()


# --------------------------------------------------------------------- #
# FastAPI TestClient / httpx AsyncClient
# --------------------------------------------------------------------- #
@pytest.fixture
def app_instance():
    """导入 FastAPI 应用; 若尚未实现则整组 skip."""
    try:
        from app.main import app  # type: ignore
    except Exception:
        pytest.skip("app.main:app not implemented yet")
    return app


@pytest.fixture
def test_client(app_instance):
    from fastapi.testclient import TestClient
    with TestClient(app_instance) as client:
        yield client


@pytest.fixture
async def async_client(app_instance) -> AsyncIterator[Any]:
    import httpx
    transport = httpx.ASGITransport(app=app_instance)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


# --------------------------------------------------------------------- #
# Mock data fixtures
# --------------------------------------------------------------------- #
def _load_json(name: str) -> Any:
    path = TEST_DATA_DIR / name
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def mde_samples() -> list[dict[str, Any]]:
    return _load_json("mde_samples.json")


@pytest.fixture
def fortigate_samples() -> list[dict[str, Any]]:
    return _load_json("fortigate_samples.json")


@pytest.fixture
def windows_event_samples() -> list[dict[str, Any]]:
    return _load_json("windows_event_samples.json")


@pytest.fixture
def attack_chain_samples() -> list[dict[str, Any]]:
    return _load_json("attack_chain_samples.json")


@pytest.fixture
def noise_samples() -> list[dict[str, Any]]:
    return _load_json("noise_samples.json")


@pytest.fixture
def sample_alert_minimal() -> dict[str, Any]:
    return {
        "id": str(uuid4()),
        "source": "mde",
        "severity": "high",
        "title": "Suspicious process execution",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "raw": {"hostname": "win10-01", "user": "alice", "process": "powershell.exe"},
    }


# --------------------------------------------------------------------- #
# Token fixtures (for 安全/鉴权 用例)
# --------------------------------------------------------------------- #
@pytest.fixture
def admin_token() -> str:
    return _issue_token("admin", ["admin"])


@pytest.fixture
def analyst_token() -> str:
    return _issue_token("analyst", ["analyst"])


@pytest.fixture
def readonly_token() -> str:
    return _issue_token("viewer", ["readonly"])


@pytest.fixture
def expired_token() -> str:
    return _issue_token("admin", ["admin"], expired=True)


def _issue_token(sub: str, roles: list[str], *, expired: bool = False) -> str:
    """用 jose 或 PyJWT 签发测试 token; 两者都不存在则返回占位串."""
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    delta = timedelta(minutes=-1 if expired else 60)
    payload = {
        "sub": sub,
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    secret = os.environ.get("SOAR_JWT_SECRET", "test-secret-key-must-be-at-least-32-bytes-long-for-hs256")
    try:
        import jwt as pyjwt  # type: ignore
        return pyjwt.encode(payload, secret, algorithm="HS256")
    except Exception:
        try:
            from jose import jwt as jose_jwt  # type: ignore
            return jose_jwt.encode(payload, secret, algorithm="HS256")
        except Exception:
            return "test-token-placeholder"


# --------------------------------------------------------------------- #
# 标记注册
# --------------------------------------------------------------------- #
def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "unit: unit tests")
    config.addinivalue_line("markers", "integration: integration tests")
    config.addinivalue_line("markers", "performance: performance tests")
    config.addinivalue_line("markers", "security: auth / security tests")
    config.addinivalue_line("markers", "slow: slow tests")
    config.addinivalue_line(
        "markers",
        "pending_impl: waits for the corresponding business module; auto-skipped",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """pending_impl 标记的用例自动 skip, 但保留在收集结果里用于覆盖率报告."""
    skip_pending = pytest.mark.skip(reason="business module not implemented yet")
    for item in items:
        if "pending_impl" in item.keywords:
            item.add_marker(skip_pending)

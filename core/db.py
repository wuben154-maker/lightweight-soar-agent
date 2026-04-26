"""异步数据库连接管理。

- 基于 SQLAlchemy 2.0 异步 API + asyncpg 驱动。
- 连接池：最小 5，最大 20（min + max_overflow）。
- 配置优先级：env `DATABASE_URL` > `SOAR_DB_DSN`（Settings）。
- 暴露 `get_session` FastAPI 依赖、`session_scope` 协程上下文。
- `Base` 统一再导出自 `core.schemas`，避免 ORM 基类分裂。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import create_engine, Engine
from sqlalchemy.orm import sessionmaker, Session

from core.config import get_settings
from core.exceptions import DatabaseError
from core.log import get_logger
from core.metrics import (
    db_pool_checked_out_gauge,
    db_pool_overflow_gauge,
    db_pool_size_gauge,
)
from core.schemas import Base  # re-export 单一 ORM 基类

_logger = get_logger(__name__)

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_sync_engine: "Engine" | None = None
_sync_sessionmaker: "sessionmaker[Session]" | None = None


def _resolve_dsn() -> str:
    """解析数据库 DSN：env `DATABASE_URL` 优先，回退 Settings.db_dsn。"""
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return dsn
    return str(get_settings().db_dsn)


def _create_engine() -> AsyncEngine:
    """根据 Settings 创建异步 Engine（连接池 5/20）。"""
    settings = get_settings()
    engine = create_async_engine(
        _resolve_dsn(),
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_max_overflow,
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_pre_ping=True,
        future=True,
    )
    _logger.info(
        "database engine created",
        extra={
            "pool_size": settings.db_pool_size,
            "max_overflow": settings.db_pool_max_overflow,
        },
    )
    return engine


def get_engine() -> AsyncEngine:
    """返回全局异步 Engine（懒加载单例）。"""
    global _engine, _sessionmaker
    if _engine is None:
        _engine = _create_engine()
        _sessionmaker = async_sessionmaker(
            _engine,
            expire_on_commit=False,
            autoflush=False,
            class_=AsyncSession,
        )
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """返回 AsyncSession 工厂。"""
    if _sessionmaker is None:
        get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


def _resolve_sync_dsn() -> str:
    """将 asyncpg DSN 转换为 psycopg2 DSN（归档脚本同步调用）。"""
    dsn = _resolve_dsn()
    return dsn.replace("+asyncpg", "")


def _create_sync_engine() -> "Engine":
    """创建同步 Engine（归档脚本专用，不使用连接池复用）。"""
    return create_engine(
        _resolve_sync_dsn(),
        echo=False,
        pool_size=2,
        max_overflow=3,
        pool_recycle=300,
        pool_pre_ping=True,
    )


def get_sync_engine() -> "Engine":
    """返回全局同步 Engine（懒加载单例）。"""
    global _sync_engine, _sync_sessionmaker
    if _sync_engine is None:
        _sync_engine = _create_sync_engine()
        _sync_sessionmaker = sessionmaker(
            _sync_engine,
            expire_on_commit=False,
            autoflush=False,
        )
    return _sync_engine


def get_sync_sessionmaker() -> "sessionmaker[Session]":
    """返回同步 Session 工厂（归档脚本用）。"""
    if _sync_sessionmaker is None:
        get_sync_engine()
    assert _sync_sessionmaker is not None
    return _sync_sessionmaker


async def dispose_engine() -> None:
    """销毁全局 Engine（关闭连接池）。应在应用关闭时调用。"""
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _sessionmaker = None
        _logger.info("database engine disposed")


def dispose_sync_engine() -> None:
    """销毁全局同步 Engine（归档任务结束时调用）。"""
    global _sync_engine, _sync_sessionmaker
    if _sync_engine is not None:
        _sync_engine.dispose()
        _sync_engine = None
        _sync_sessionmaker = None
        _logger.info("sync database engine disposed")


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """协程上下文管理器：自动 commit / rollback / close。

    Raises:
        DatabaseError: 任何 SQLAlchemy 异常会被封装抛出。
    """
    maker = get_sessionmaker()
    session: AsyncSession = maker()
    try:
        yield session
        await session.commit()
    except SQLAlchemyError as exc:
        await session.rollback()
        _logger.error("database error, rolled back", exc_info=True)
        raise DatabaseError(msg=str(exc)) from exc
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖注入使用的 AsyncSession 生成器。"""
    async with session_scope() as session:
        yield session


async def healthcheck() -> bool:
    """数据库存活检查。供 /health 端点使用。"""
    from sqlalchemy import text

    try:
        async with session_scope() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - health check must never raise
        _logger.warning("database healthcheck failed", exc_info=True)
        return False


def refresh_pool_metrics() -> None:
    """将连接池状态同步到 Prometheus Gauge。"""
    if _engine is None:
        return
    pool = _engine.pool
    try:
        db_pool_size_gauge.set(pool.size())
        db_pool_checked_out_gauge.set(pool.checkedout())
        db_pool_overflow_gauge.set(pool.overflow())
    except Exception:  # noqa: BLE001 - metrics must never raise
        _logger.debug("failed to refresh pool metrics", exc_info=True)


__all__ = [
    "Base",
    "get_engine",
    "get_sessionmaker",
    "dispose_engine",
    "session_scope",
    "get_session",
    "healthcheck",
    "refresh_pool_metrics",
    "get_sync_engine",
    "get_sync_sessionmaker",
    "dispose_sync_engine",
]

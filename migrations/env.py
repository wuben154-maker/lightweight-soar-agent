"""Alembic 运行时入口。

同时支持同步 / 异步数据库 URL：
- `postgresql+asyncpg://...` → AsyncEngine + `run_sync`
- `postgresql+psycopg2://...` 等同步驱动 → 普通 Engine

DSN 优先级：env `DATABASE_URL` > env `SOAR_DB_DSN` > alembic.ini。

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

import asyncio
import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# 将项目根加入 sys.path，使 `core.*` 可导入
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 加载 .env 文件（如果存在），确保 DATABASE_URL / SOAR_DB_DSN 可用
_dotenv_path = ROOT / ".env"
if _dotenv_path.exists():
    from dotenv import load_dotenv
    load_dotenv(_dotenv_path)

from core.schemas import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _resolve_url() -> str:
    url = os.environ.get("DATABASE_URL") or os.environ.get("SOAR_DB_DSN")
    if url:
        return url
    return config.get_main_option("sqlalchemy.url", "")


target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式：生成 SQL 脚本而非直接执行。"""
    context.configure(
        url=_resolve_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations(url: str) -> None:
    cfg = config.get_section(config.config_ini_section) or {}
    cfg["sqlalchemy.url"] = url
    connectable = async_engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await connectable.dispose()


def _run_sync_migrations(url: str) -> None:
    cfg = config.get_section(config.config_ini_section) or {}
    cfg["sqlalchemy.url"] = url
    connectable = engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        _do_run_migrations(connection)
    connectable.dispose()


def run_migrations_online() -> None:
    """在线模式：基于当前 DSN 创建 Engine 并执行迁移。"""
    url = _resolve_url()
    if not url:
        raise RuntimeError("DATABASE_URL / SOAR_DB_DSN / alembic.ini 未提供数据库连接串")

    if "+asyncpg" in url or url.startswith("postgresql+asyncpg"):
        asyncio.run(_run_async_migrations(url))
    else:
        _run_sync_migrations(url)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

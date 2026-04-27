"""Audit logs append-only trigger integration test.

Verifies that the Alembic migration 20260508_0002 correctly installs
triggers that block UPDATE / DELETE / TRUNCATE on audit_logs table.

This test requires a real PostgreSQL instance (not SQLite) because:
1. The trigger function uses PL/pgSQL syntax
2. TRUNCATE triggers are PostgreSQL-specific
3. ERRCODE 'insufficient_privilege' is PostgreSQL-specific

Run with: pytest tests/integration/test_audit_append_only.py -v

【架构Agent·架构与核心组件】
"""

from __future__ import annotations

import os
import socket
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from core.db import get_engine, session_scope
from core.schemas import AuditLogORM

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _pg_available() -> bool:
    url = os.environ.get("DATABASE_URL", "")
    if not url or "localhost" not in url:
        return False
    try:
        host = url.split("@")[1].split(":")[0]
        port = int(url.split(":")[-1].split("/")[0])
        with socket.create_connection((host, port), timeout=1):
            return True
    except Exception:
        return False


_pg_skip = pytest.mark.skipif(not _pg_available(), reason="requires live PostgreSQL")


@pytest.fixture
async def pg_engine():
    """Real PostgreSQL engine for trigger testing (function-scoped for pytest-asyncio compat)."""
    engine = get_engine()
    yield engine
    # No disposal here - let the app lifecycle handle it


@pytest.fixture
async def audit_record_id():
    """Insert a test audit record and return its ID."""
    record_id = uuid.uuid4()
    async with session_scope() as session:
        audit = AuditLogORM(
            id=record_id,
            requester="test_user",
            action_type="test_action",
            execution_result="success",
            timestamp=datetime.now(timezone.utc),
            detail={},
        )
        session.add(audit)
        await session.commit()
    return record_id


@_pg_skip
class TestAuditLogsAppendOnly:
    """Verify audit_logs table is append-only (R5 requirement)."""

    async def test_insert_allowed(self, pg_engine):
        """Baseline: INSERT should succeed."""
        async with session_scope() as session:
            audit = AuditLogORM(
                id=uuid.uuid4(),
                requester="insert_test",
                action_type="baseline",
                execution_result="ok",
                timestamp=datetime.now(timezone.utc),
                detail={},
            )
            session.add(audit)
            await session.commit()
        # No exception = success

    async def test_update_blocked(self, pg_engine, audit_record_id):
        """UPDATE should raise exception with ERRCODE insufficient_privilege."""
        async with session_scope() as session:
            with pytest.raises(DBAPIError) as exc_info:
                await session.execute(
                    text("UPDATE audit_logs SET execution_result = 'tampered' " "WHERE id = :rid"),
                    {"rid": audit_record_id},
                )
                await session.commit()

            # Verify the exception message contains the trigger error
            assert "audit_logs" in str(exc_info.value).lower()
            assert "UPDATE" in str(exc_info.value)

    async def test_delete_blocked(self, pg_engine, audit_record_id):
        """DELETE should raise exception with ERRCODE insufficient_privilege."""
        async with session_scope() as session:
            with pytest.raises(DBAPIError) as exc_info:
                await session.execute(
                    text("DELETE FROM audit_logs WHERE id = :rid"),
                    {"rid": audit_record_id},
                )
                await session.commit()

            assert "audit_logs 表禁止" in str(exc_info.value)
            assert "DELETE" in str(exc_info.value)

    async def test_truncate_blocked(self, pg_engine):
        """TRUNCATE should raise exception (R5 specific requirement)."""
        async with session_scope() as session:
            with pytest.raises(DBAPIError) as exc_info:
                await session.execute(text("TRUNCATE TABLE audit_logs"))
                await session.commit()

            assert "audit_logs 表禁止" in str(exc_info.value)
            assert "TRUNCATE" in str(exc_info.value)

    async def test_trigger_function_exists(self, pg_engine):
        """Verify soar_audit_logs_block_mutation function is installed."""
        async with session_scope() as session:
            result = await session.execute(
                text(
                    "SELECT proname FROM pg_proc "
                    "WHERE proname = 'soar_audit_logs_block_mutation'"
                )
            )
            row = result.fetchone()
            assert row is not None, "Trigger function not found"

    async def test_all_triggers_installed(self, pg_engine):
        """Verify all three triggers are installed on audit_logs."""
        expected_triggers = {
            "trg_audit_logs_no_update",
            "trg_audit_logs_no_delete",
            "trg_audit_logs_no_truncate",
        }
        async with session_scope() as session:
            result = await session.execute(
                text("SELECT tgname FROM pg_trigger " "WHERE tgrelid = 'audit_logs'::regclass")
            )
            installed = {row[0] for row in result.fetchall()}

        assert expected_triggers.issubset(
            installed
        ), f"Missing triggers: {expected_triggers - installed}"

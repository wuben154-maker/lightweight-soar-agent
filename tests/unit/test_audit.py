"""【处置Agent·自动化处置】审计日志模块单元测试。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from fastapi.responses import PlainTextResponse

from app.audit.schemas import AuditActionType, AuditExportFormat, AuditQuery
from app.audit.service import AuditService, AuditWriteError


@pytest.fixture
def mock_audit_svc() -> AuditService:
    return AuditService()


@pytest.mark.asyncio
async def test_audit_append_only_write_and_query():
    svc = AuditService()
    for i in range(5):
        await svc.write(
            action_type=AuditActionType.EXECUTION,
            incident_id=f"inc-{i}",
            requester="agent",
            execution_result="success",
        )
    records = await svc.query(AuditQuery())
    assert len(records) == 5
    # 默认时间倒序
    assert records[0].incident_id == "inc-4"


@pytest.mark.asyncio
async def test_audit_query_filters():
    svc = AuditService()
    await svc.write(action_type=AuditActionType.DECISION, incident_id="a")
    await svc.write(action_type=AuditActionType.EXECUTION, incident_id="a")
    await svc.write(action_type=AuditActionType.EXECUTION, incident_id="b")
    r1 = await svc.query(AuditQuery(incident_id="a"))
    assert len(r1) == 2
    r2 = await svc.query(AuditQuery(action_type=AuditActionType.EXECUTION))
    assert len(r2) == 2
    assert all(r.action_type == AuditActionType.EXECUTION for r in r2)


@pytest.mark.asyncio
async def test_audit_export_csv_contains_header():
    svc = AuditService()
    await svc.write(action_type=AuditActionType.EXECUTION, incident_id="x", requester="r1")
    csv_text = await svc.export(AuditQuery(), AuditExportFormat.CSV)
    assert "audit_id,action_type,incident_id" in csv_text
    assert "x" in csv_text


@pytest.mark.asyncio
async def test_audit_export_json_parsable():
    svc = AuditService()
    await svc.write(action_type=AuditActionType.EXECUTION, incident_id="x")
    json_text = await svc.export(AuditQuery(), AuditExportFormat.JSON)
    data = json.loads(json_text)
    assert isinstance(data, list) and data[0]["incident_id"] == "x"


@pytest.mark.asyncio
async def test_audit_write_failure_raises_to_block_action():
    """模拟 pydantic 校验失败路径，应抛 AuditWriteError。"""
    svc = AuditService()
    with pytest.raises(AuditWriteError):
        # action_type 传非法值触发校验
        await svc.write(action_type="not-an-enum")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_audit_purge_expired():
    svc = AuditService()
    await svc.write(action_type=AuditActionType.EXECUTION)
    # 手动把一条记录的时间调老
    svc._records[0].timestamp = datetime.utcnow() - timedelta(days=400)
    purged = await svc.purge_expired()
    assert purged == 1
    assert len(svc) == 0


# ---------- AuditQuery 构造测试 ----------
from app.audit.schemas import AuditQuery


def test_audit_query_defaults():
    q = AuditQuery()
    assert q.start_time is None
    assert q.end_time is None
    assert q.limit == 200
    assert q.offset == 0


def test_audit_query_with_filters():
    start = datetime(2025, 1, 1)
    end = datetime(2025, 12, 31)
    q = AuditQuery(
        start_time=start,
        end_time=end,
        action_type=AuditActionType.EXECUTION,
        incident_id="inc-1",
        requester="admin",
        limit=100,
        offset=10,
    )
    assert q.start_time == start
    assert q.end_time == end
    assert q.action_type == AuditActionType.EXECUTION
    assert q.incident_id == "inc-1"
    assert q.requester == "admin"
    assert q.limit == 100
    assert q.offset == 10


async def test_list_audit_empty(mock_audit_svc):
    from app.audit.router import list_audit

    result = await list_audit(q=AuditQuery(), svc=mock_audit_svc)
    assert result["code"] == 200
    assert result["data"]["items"] == []
    assert result["data"]["count"] == 0


async def test_list_audit_with_records(mock_audit_svc):
    from app.audit.router import list_audit

    await mock_audit_svc.write(action_type=AuditActionType.EXECUTION, incident_id="x")
    result = await list_audit(q=AuditQuery(), svc=mock_audit_svc)
    assert result["code"] == 200
    assert result["data"]["count"] == 1
    assert result["data"]["items"][0]["incident_id"] == "x"


async def test_export_audit_csv(mock_audit_svc):
    from app.audit.router import export_audit

    await mock_audit_svc.write(action_type=AuditActionType.EXECUTION, incident_id="y")
    result = await export_audit(
        fmt=AuditExportFormat.CSV,
        q=AuditQuery(),
        svc=mock_audit_svc,
    )
    assert isinstance(result, PlainTextResponse)
    assert "audit_id,action_type,incident_id" in result.body.decode()
    assert "y" in result.body.decode()


async def test_export_audit_json(mock_audit_svc):
    from app.audit.router import export_audit

    await mock_audit_svc.write(action_type=AuditActionType.ROLLBACK, incident_id="z")
    result = await export_audit(
        fmt=AuditExportFormat.JSON,
        q=AuditQuery(),
        svc=mock_audit_svc,
    )
    data = json.loads(result.body.decode())
    assert len(data) == 1
    assert data[0]["incident_id"] == "z"

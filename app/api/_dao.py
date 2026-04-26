"""UI 聚合层 DAO。

UI Agent 只做数据读取与聚合，所有写入/业务逻辑由业务 service 负责。
本模块以 AsyncSession 为输入，将 ORM 查询结果映射为前端可直接渲染的 dict。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.schemas import (
    ApprovalTaskORM,
    AuditLogORM,
    ConnectorStatusORM,
    NormalizedAlertORM,
    SecurityIncidentORM,
    SystemConfigORM,
)


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


def _iso_to_ts(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _alert_row(a: NormalizedAlertORM) -> dict[str, Any]:
    payload = a.raw_payload or {}
    return {
        "id": str(a.id),
        "timestamp": _iso_to_ts(a.timestamp),
        "severity": a.severity,
        "source": a.source,
        "category": a.threat_category or "-",
        "title": a.rule_name or f"{a.threat_category or 'alert'} from {a.source}",
        "src_ip": str(a.src_ip) if a.src_ip else None,
        "dst_ip": str(a.dst_ip) if a.dst_ip else None,
        "user": a.username,
        "disposition": payload.get("disposition", "pending"),
        "confidence": float(payload.get("confidence", 0.0)),
        "incident_id": payload.get("incident_id"),
    }


# --------------------------------------------------------------------- #
# 告警
# --------------------------------------------------------------------- #
async def query_alerts(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    severity: str | None = None,
    source: str | None = None,
    disposition: str | None = None,
    start_ts: int | None = None,
    end_ts: int | None = None,
    q: str | None = None,
    sort: str = "timestamp",
    order: str = "desc",
) -> tuple[list[dict], int]:
    stmt = select(NormalizedAlertORM)
    if severity:
        stmt = stmt.where(NormalizedAlertORM.severity == severity)
    if source:
        stmt = stmt.where(NormalizedAlertORM.source == source)
    if start_ts:
        stmt = stmt.where(
            NormalizedAlertORM.timestamp >= datetime.fromtimestamp(start_ts, tz=timezone.utc)
        )
    if end_ts:
        stmt = stmt.where(
            NormalizedAlertORM.timestamp <= datetime.fromtimestamp(end_ts, tz=timezone.utc)
        )
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            (NormalizedAlertORM.rule_name.ilike(like))
            | (NormalizedAlertORM.hostname.ilike(like))
            | (NormalizedAlertORM.threat_category.ilike(like))
        )

    total_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await session.execute(total_stmt)).scalar_one()

    sort_col = {
        "timestamp": NormalizedAlertORM.timestamp,
        "severity": NormalizedAlertORM.severity,
    }.get(sort, NormalizedAlertORM.timestamp)
    stmt = stmt.order_by(sort_col.desc() if order == "desc" else sort_col.asc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    rows = (await session.execute(stmt)).scalars().all()
    items = [_alert_row(r) for r in rows]
    if disposition:
        items = [x for x in items if x["disposition"] == disposition]
    return items, int(total)


async def get_alert_detail(session: AsyncSession, alert_id: str) -> dict | None:
    try:
        uid = UUID(alert_id)
    except ValueError:
        return None
    stmt = select(NormalizedAlertORM).where(NormalizedAlertORM.id == uid)
    orm = (await session.execute(stmt)).scalar_one_or_none()
    if orm is None:
        return None
    row = _alert_row(orm)
    row["raw"] = orm.raw_payload or {}
    row["recommendation"] = {
        "suggest_action": "block_ip" if orm.severity in ("critical", "high") else "observe",
        "reason": "基于严重级规则生成（具体建议由处置引擎提供）",
        "needs_approval": orm.severity in ("critical", "high"),
    }
    row["rule_hits"] = (
        [
            {
                "rule": orm.rule_name or "-",
                "name": orm.rule_name or "-",
                "confidence": row["confidence"],
            }
        ]
        if orm.rule_name
        else []
    )
    row["history"] = [
        {
            "ts": _iso_to_ts(orm.created_at) or 0,
            "actor": "ingestor",
            "action": "normalized",
            "detail": f"来自 {orm.source} 的 raw_alert_id={orm.raw_alert_id}",
        }
    ]
    row["related_incident"] = None
    return row


# --------------------------------------------------------------------- #
# 看板
# --------------------------------------------------------------------- #
async def dashboard_summary(session: AsyncSession) -> dict[str, Any]:
    now = _utcnow()
    since = now - timedelta(hours=24)

    total_24h = (
        await session.execute(
            select(func.count())
            .select_from(NormalizedAlertORM)
            .where(NormalizedAlertORM.timestamp >= since)
        )
    ).scalar_one()

    open_incidents = (
        await session.execute(
            select(func.count())
            .select_from(SecurityIncidentORM)
            .where(SecurityIncidentORM.status != "closed")
        )
    ).scalar_one()

    pending_approvals = (
        await session.execute(
            select(func.count())
            .select_from(ApprovalTaskORM)
            .where(ApprovalTaskORM.status == "pending")
        )
    ).scalar_one()

    # 以 severity=info 作为噪音基线估算降噪率；真实降噪率应由降噪服务暴露指标。
    noise = (
        await session.execute(
            select(func.count())
            .select_from(NormalizedAlertORM)
            .where(
                NormalizedAlertORM.timestamp >= since,
                NormalizedAlertORM.severity.in_(["info", "low"]),
            )
        )
    ).scalar_one()

    total = int(total_24h or 0)
    retained = max(0, total - int(noise or 0))
    return {
        "total_alerts_24h": total,
        "retained_after_denoise": retained,
        "false_positive_rate": round((noise / total), 4) if total else 0,
        "auto_disposition_rate": 0.0,
        "pending_approvals": int(pending_approvals or 0),
        "open_incidents": int(open_incidents or 0),
        "noise_reduction": round((noise / total), 4) if total else 0,
        "updated_at": int(now.timestamp()),
    }


async def top_categories(session: AsyncSession, limit: int = 5) -> list[dict]:
    since = _utcnow() - timedelta(hours=24)
    stmt = (
        select(
            NormalizedAlertORM.threat_category,
            func.count().label("cnt"),
        )
        .where(NormalizedAlertORM.timestamp >= since)
        .group_by(NormalizedAlertORM.threat_category)
        .order_by(func.count().desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [{"category": r[0] or "unknown", "count": int(r[1])} for r in rows]


async def trend(session: AsyncSession, hours: int = 24) -> list[dict]:
    now = _utcnow()
    buckets = [0] * hours
    start = now - timedelta(hours=hours)
    stmt = select(NormalizedAlertORM.timestamp).where(NormalizedAlertORM.timestamp >= start)
    rows = (await session.execute(stmt)).scalars().all()
    for ts in rows:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        delta = int((now - ts).total_seconds() // 3600)
        if 0 <= delta < hours:
            buckets[hours - 1 - delta] += 1
    return [
        {
            "ts": int((now - timedelta(hours=hours - 1 - i)).timestamp()),
            "count": c,
        }
        for i, c in enumerate(buckets)
    ]


# --------------------------------------------------------------------- #
# 事件
# --------------------------------------------------------------------- #
def _incident_row(i: SecurityIncidentORM) -> dict[str, Any]:
    alert_ids = (
        i.alert_ids if isinstance(i.alert_ids, list) else (i.alert_ids or {}).get("items", [])
    )
    chain = (
        i.attack_chain
        if isinstance(i.attack_chain, list)
        else (i.attack_chain or {}).get("stages", [])
    )
    return {
        "id": str(i.id),
        "title": i.title,
        "severity": i.severity,
        "status": i.status,
        "created_at": _iso_to_ts(i.created_at),
        "updated_at": _iso_to_ts(i.updated_at),
        "alert_count": len(alert_ids) if isinstance(alert_ids, list) else 0,
        "kill_chain": chain if isinstance(chain, list) else [],
        "assignee": "-",
        "summary": i.summary,
    }


async def list_incidents(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    status: str | None = None,
    severity: str | None = None,
) -> tuple[list[dict], int]:
    stmt = select(SecurityIncidentORM)
    if status:
        stmt = stmt.where(SecurityIncidentORM.status == status)
    if severity:
        stmt = stmt.where(SecurityIncidentORM.severity == severity)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    stmt = (
        stmt.order_by(SecurityIncidentORM.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [_incident_row(r) for r in rows], int(total)


async def get_incident_detail(session: AsyncSession, incident_id: str) -> dict | None:
    try:
        uid = UUID(incident_id)
    except ValueError:
        return None
    orm = (
        await session.execute(select(SecurityIncidentORM).where(SecurityIncidentORM.id == uid))
    ).scalar_one_or_none()
    if orm is None:
        return None
    row = _incident_row(orm)
    row["alerts"] = []
    return row


# --------------------------------------------------------------------- #
# 连接器
# --------------------------------------------------------------------- #
async def list_connectors(session: AsyncSession) -> list[dict]:
    since = _utcnow() - timedelta(hours=24)
    rows = (await session.execute(select(ConnectorStatusORM))).scalars().all()
    out = []
    for r in rows:
        cnt = (
            await session.execute(
                select(func.count())
                .select_from(NormalizedAlertORM)
                .where(
                    NormalizedAlertORM.source == r.source_name,
                    NormalizedAlertORM.timestamp >= since,
                )
            )
        ).scalar_one()
        out.append(
            {
                "name": r.source_name,
                "type": r.source_type,
                "status": r.status,
                "last_received_at": _iso_to_ts(r.last_received_at),
                "alert_count_24h": int(cnt or 0),
                "error": r.last_error,
            }
        )
    return out


# --------------------------------------------------------------------- #
# 审计（复用 AuditLogORM，SRS §4.5）
# --------------------------------------------------------------------- #
def _audit_row(a: AuditLogORM) -> dict[str, Any]:
    detail = a.detail or {}
    return {
        "id": str(a.id),
        "timestamp": _iso_to_ts(a.timestamp),
        "actor": a.requester or "system",
        "action": a.action_type,
        "target": detail.get("target", "-"),
        "result": a.execution_result or "-",
        "alert_id": detail.get("alert_id", ""),
        "detail": detail.get("message") or str(detail),
    }


async def query_audit(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    action: str | None = None,
    result: str | None = None,
    start_ts: int | None = None,
    end_ts: int | None = None,
    q: str | None = None,
) -> tuple[list[dict], int]:
    stmt = select(AuditLogORM)
    if action:
        stmt = stmt.where(AuditLogORM.action_type == action)
    if result:
        stmt = stmt.where(AuditLogORM.execution_result == result)
    if start_ts:
        stmt = stmt.where(
            AuditLogORM.timestamp >= datetime.fromtimestamp(start_ts, tz=timezone.utc)
        )
    if end_ts:
        stmt = stmt.where(AuditLogORM.timestamp <= datetime.fromtimestamp(end_ts, tz=timezone.utc))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(AuditLogORM.requester.ilike(like) | AuditLogORM.action_type.ilike(like))

    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    stmt = (
        stmt.order_by(AuditLogORM.timestamp.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [_audit_row(r) for r in rows], int(total)


# --------------------------------------------------------------------- #
# 配置向导：基于 SystemConfigORM 的 key-value 存储
# --------------------------------------------------------------------- #
WIZARD_KEY = "ui.setup_wizard"


async def get_wizard_state(session: AsyncSession) -> dict[str, Any]:
    import json

    row = (
        await session.execute(
            select(SystemConfigORM).where(SystemConfigORM.config_key == WIZARD_KEY)
        )
    ).scalar_one_or_none()
    if row is None:
        return {
            "completed_steps": [],
            "data_sources": [],
            "denoise_rules": [],
            "notification_channels": [],
            "approval_thresholds": {
                "auto_threshold": 0.85,
                "approve_severity": ["critical", "high"],
            },
            "finished": False,
        }
    try:
        return json.loads(row.config_value)
    except Exception:
        return {"finished": False, "completed_steps": []}


async def save_wizard_state(session: AsyncSession, state: dict[str, Any]) -> None:
    import json

    row = (
        await session.execute(
            select(SystemConfigORM).where(SystemConfigORM.config_key == WIZARD_KEY)
        )
    ).scalar_one_or_none()
    value = json.dumps(state, ensure_ascii=False)
    if row is None:
        session.add(
            SystemConfigORM(
                config_key=WIZARD_KEY,
                config_value=value,
                config_type="json",
                description="UI 首次部署向导状态",
            )
        )
    else:
        row.config_value = value
    await session.flush()


__all__ = [
    "query_alerts",
    "get_alert_detail",
    "dashboard_summary",
    "top_categories",
    "trend",
    "list_incidents",
    "get_incident_detail",
    "list_connectors",
    "query_audit",
    "get_wizard_state",
    "save_wizard_state",
]

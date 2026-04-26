"""数据归档与定时任务入口（APScheduler 嵌入 app 生命周期；也可独立 CLI 运行）。

【部署Agent·部署与运维】

调度任务：
- 每日 02:00  规则指标计算（rule_metrics_job）
- 每日 02:15  分区维护：预创建 next month 分区
- 每日 03:00  数据归档（raw/normalized 30d 删；events 90d 删；audit 1y 归档）
- 每 5 分钟  自动回滚检查

集成：
    from scripts.archive_tasks import start_background_scheduler, shutdown_background_scheduler

独立运行（备用方案）：
    python -m scripts.archive_tasks --run-once
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
import signal
import sys
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import PrimaryKeyConstraint

logger = logging.getLogger("soar.archive")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


RETENTION = {
    "raw_alerts": _get_env_int("RETENTION_RAW_ALERTS_DAYS", 30),
    "normalized_alerts": _get_env_int("RETENTION_NORMALIZED_ALERTS_DAYS", 30),
    "security_incidents": _get_env_int("RETENTION_SECURITY_INCIDENTS_DAYS", 90),
    "audit_log": _get_env_int("RETENTION_AUDIT_LOG_DAYS", 365),
}
ARCHIVE_DIR = Path(os.getenv("ARCHIVE_DIR", "/data/archives"))


# --------------------------- 数据访问（尽量解耦） ---------------------------


def _iter_rows_to_archive(
    session, model, time_field: str, cutoff: datetime, batch: int = 5000
) -> Iterable[dict[str, Any]]:
    """按游标分批读取待归档记录。

    处理单主键和复合主键表。对复合主键表（如 raw_alerts、normalized_alerts），
    游标为 (id, timestamp)。
    """
    # 检测是否为复合主键（通过 __table_args__ 中的 PrimaryKeyConstraint）
    pk_cols: tuple[str, ...] = ()
    for arg in getattr(model, "__table_args__", ()):
        if isinstance(arg, PrimaryKeyConstraint):
            pk_cols = tuple(c.name for c in arg.columns)
            break
    if not pk_cols:
        # 回退：尝试 model.__table__.primary_key
        try:
            pk_cols = tuple(c.name for c in model.__table__.primary_key.columns)
        except Exception:
            pk_cols = ("id",)

    last_cursor: tuple[Any, ...] | None = None
    while True:
        q = session.query(model).filter(getattr(model, time_field) < cutoff)
        if last_cursor is not None:
            # 动态构建 > 游标条件
            if len(pk_cols) == 1:
                q = q.filter(getattr(model, pk_cols[0]) > last_cursor[0])
            else:
                for i, col in enumerate(pk_cols):
                    if i < len(last_cursor):
                        q = q.filter(getattr(model, col) > last_cursor[i])
        q = q.order_by(*[getattr(model, c).asc() for c in pk_cols]).limit(batch)
        rows = q.all()
        if not rows:
            break
        for row in rows:
            last_cursor = tuple(getattr(row, c) for c in pk_cols)
            yield _model_to_dict(row)
        session.expire_all()


def _model_to_dict(obj: Any) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for col in obj.__table__.columns:  # type: ignore[attr-defined]
        v = getattr(obj, col.name)
        if isinstance(v, datetime):
            v = v.isoformat()
        data[col.name] = v
    return data


def _delete_before(session, model, time_field: str, cutoff: datetime) -> int:
    q = session.query(model).filter(getattr(model, time_field) < cutoff)
    deleted = q.delete(synchronize_session=False)
    session.commit()
    return int(deleted or 0)


# --------------------------- 任务实现 ---------------------------


def archive_audit_log(session, model, time_field: str = "timestamp") -> dict[str, Any]:
    cutoff = _utcnow() - timedelta(days=RETENTION["audit_log"])
    date_str = cutoff.strftime("%Y%m%d")
    target_dir = ARCHIVE_DIR / cutoff.strftime("%Y") / cutoff.strftime("%m")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"audit_{date_str}.jsonl.gz"

    count = 0
    raw_bytes = 0
    with gzip.open(target, "wt", encoding="utf-8", compresslevel=9) as fp:
        for row in _iter_rows_to_archive(session, model, time_field, cutoff):
            line = json.dumps(row, ensure_ascii=False, default=str)
            raw_bytes += len(line) + 1
            fp.write(line)
            fp.write("\n")
            count += 1

    if count == 0:
        target.unlink(missing_ok=True)
        return {"archived": 0, "path": None}

    compressed = target.stat().st_size
    ratio = 1 - (compressed / raw_bytes) if raw_bytes else 0.0
    deleted = _delete_before(session, model, time_field, cutoff)
    logger.info(
        "audit_log archived",
        extra={
            "archived": count,
            "deleted": deleted,
            "path": str(target),
            "raw_bytes": raw_bytes,
            "compressed_bytes": compressed,
            "ratio": round(ratio, 4),
        },
    )
    return {"archived": count, "deleted": deleted, "path": str(target), "compression_ratio": ratio}


def purge_table(
    session, model, retention_days: int, time_field: str = "created_at"
) -> dict[str, Any]:
    cutoff = _utcnow() - timedelta(days=retention_days)
    deleted = _delete_before(session, model, time_field, cutoff)
    logger.info(
        "purged",
        extra={"table": model.__tablename__, "deleted": deleted, "retention_days": retention_days},
    )
    return {"table": model.__tablename__, "deleted": deleted}


def run_archive_once() -> dict[str, Any]:
    """执行一次完整归档流程。"""
    try:
        from core.db import get_sync_sessionmaker  # type: ignore
        from core.schemas import (  # type: ignore
            AuditLogORM,
            NormalizedAlertORM,
            RawAlertORM,
            SecurityIncidentORM,
        )
    except Exception as exc:
        logger.warning("archive skipped: models unavailable (%s)", exc)
        return {"skipped": True, "reason": str(exc)}

    report: dict[str, Any] = {}
    maker = get_sync_sessionmaker()
    with maker() as session:
        report["raw_alerts"] = purge_table(session, RawAlertORM, RETENTION["raw_alerts"])
        report["normalized_alerts"] = purge_table(
            session, NormalizedAlertORM, RETENTION["normalized_alerts"]
        )
        report["security_incidents"] = purge_table(
            session, SecurityIncidentORM, RETENTION["security_incidents"]
        )
        report["audit_log"] = archive_audit_log(session, AuditLogORM)
    return report


def run_rule_metrics_once() -> dict[str, Any]:
    try:
        from app.denoise.metrics import recompute_rule_metrics  # type: ignore
    except Exception as exc:
        logger.info("rule metrics skipped: %s", exc)
        return {"skipped": True}
    try:
        result = recompute_rule_metrics()
        logger.info("rule metrics recomputed", extra={"result": result})
        return {"ok": True, "result": result}
    except Exception as exc:
        logger.exception("rule metrics failed")
        return {"ok": False, "error": str(exc)}


def run_auto_rollback_check() -> dict[str, Any]:
    try:
        from app.response.rollback import check_and_trigger_rollbacks  # type: ignore
    except Exception as exc:
        logger.debug("auto-rollback skipped: %s", exc)
        return {"skipped": True}
    try:
        result = check_and_trigger_rollbacks()
        return {"ok": True, "result": result}
    except Exception as exc:
        logger.exception("auto-rollback failed")
        return {"ok": False, "error": str(exc)}


def run_partition_maintenance() -> dict[str, Any]:
    """按月预创建下月分区。

    退回通用 SQL：为配置的分区父表创建 `{parent}_pYYYYMM` 子分区。
    使用同步会话以兼容 APScheduler 调度（APScheduler 调用同步函数）。
    """
    try:
        from sqlalchemy import text  # type: ignore

        from core.db import get_sync_sessionmaker  # type: ignore
    except Exception as exc:
        logger.info("partition maintenance skipped: %s", exc)
        return {"skipped": True, "reason": str(exc)}

    tables = [
        t.strip()
        for t in os.getenv(
            "PARTITION_PARENT_TABLES",
            "raw_alerts,normalized_alerts,security_incidents,audit_logs",
        ).split(",")
        if t.strip()
    ]

    now = _utcnow()
    year = now.year + (1 if now.month == 12 else 0)
    month = 1 if now.month == 12 else now.month + 1
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    year2 = year + (1 if month == 12 else 0)
    month2 = 1 if month == 12 else month + 1
    end = datetime(year2, month2, 1, tzinfo=timezone.utc)
    suffix = start.strftime("%Y%m")

    created: list[str] = []
    maker = get_sync_sessionmaker()
    with maker() as session:
        for parent in tables:
            child = f"{parent}_p{suffix}"
            sql = (
                f"CREATE TABLE IF NOT EXISTS {child} PARTITION OF {parent} "
                f"FOR VALUES FROM ('{start.date()}') TO ('{end.date()}');"
            )
            try:
                session.execute(text(sql))
                created.append(child)
            except Exception as exc:
                logger.warning("create partition %s failed: %s", child, exc)
        session.commit()
    logger.info("partition maintenance done", extra={"created": created})
    return {"ok": True, "created": created}


# --------------------------- 调度器 ---------------------------

_SCHED_SINGLETON: Any = None


def _build_jobs(sched: Any) -> None:
    from apscheduler.triggers.cron import CronTrigger  # type: ignore

    sched.add_job(
        run_rule_metrics_once,
        CronTrigger.from_crontab(os.getenv("SCHEDULE_RULE_METRICS", "0 2 * * *")),
        id="rule_metrics",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    sched.add_job(
        run_partition_maintenance,
        CronTrigger.from_crontab(os.getenv("SCHEDULE_PARTITION_MAINTENANCE", "15 2 * * *")),
        id="partition_maintenance",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    sched.add_job(
        run_archive_once,
        CronTrigger.from_crontab(os.getenv("SCHEDULE_DATA_ARCHIVE", "0 3 * * *")),
        id="data_archive",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    sched.add_job(
        run_auto_rollback_check,
        CronTrigger.from_crontab(os.getenv("SCHEDULE_AUTO_ROLLBACK_CHECK", "*/5 * * * *")),
        id="auto_rollback_check",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )


def build_scheduler():
    """独立 CLI 使用的阻塞式调度器。"""
    from apscheduler.schedulers.blocking import BlockingScheduler  # type: ignore

    sched = BlockingScheduler(timezone=os.getenv("TZ", "Asia/Shanghai"))
    _build_jobs(sched)
    return sched


def start_background_scheduler() -> Any:
    """由 app 生命周期调用的后台调度器，幂等。

    `ENABLE_SCHEDULER=false` 时不启动，返回 None。
    """
    global _SCHED_SINGLETON
    if os.getenv("ENABLE_SCHEDULER", "true").lower() in ("0", "false", "no"):
        logger.info("scheduler disabled via ENABLE_SCHEDULER")
        return None
    if _SCHED_SINGLETON is not None:
        return _SCHED_SINGLETON
    try:
        from apscheduler.schedulers.background import BackgroundScheduler  # type: ignore
    except Exception as exc:
        logger.warning("APScheduler not installed, scheduler disabled: %s", exc)
        return None
    sched = BackgroundScheduler(timezone=os.getenv("TZ", "Asia/Shanghai"))
    _build_jobs(sched)
    sched.start()
    _SCHED_SINGLETON = sched
    logger.info("background scheduler started (%d jobs)", len(sched.get_jobs()))
    return sched


def shutdown_background_scheduler() -> None:
    global _SCHED_SINGLETON
    if _SCHED_SINGLETON is None:
        return
    try:
        _SCHED_SINGLETON.shutdown(wait=False)
    finally:
        _SCHED_SINGLETON = None
        logger.info("background scheduler stopped")


def main() -> int:
    try:
        from app.observability.logging import configure_logging

        configure_logging()
    except Exception:
        logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

    parser = argparse.ArgumentParser(prog="archive_tasks")
    parser.add_argument("--run-once", action="store_true", help="立即执行归档一次后退出")
    parser.add_argument("--rule-metrics", action="store_true", help="立即执行规则指标计算后退出")
    args = parser.parse_args()

    if args.run_once:
        report = run_archive_once()
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0
    if args.rule_metrics:
        report = run_rule_metrics_once()
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0

    sched = build_scheduler()

    def _shutdown(signum, _frame):
        logger.info("scheduler shutdown (signal=%s)", signum)
        try:
            sched.shutdown(wait=False)
        finally:
            sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    logger.info("scheduler started")
    sched.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

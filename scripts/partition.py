"""【部署Agent·部署与运维】PostgreSQL 自动分区管理脚本.

功能：
1. 按月预创建分区（当前月 + 下月）
2. 支持 APScheduler 调度（每日凌晨检查）
3. 归档旧分区（默认保留 3 个月前的分区可 detach）

使用方式：
    # 直接运行（单次）
    python scripts/partition.py

    # 作为调度器运行
    python scripts/partition.py --schedule

    # 连接远程数据库
    DATABASE_URL=postgresql://user:pass@host:5432/db python scripts/partition.py

【部署Agent·P4-06】
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import textwrap
from datetime import datetime, timezone
from typing import Any

try:
    import psycopg2
    from psycopg2 import sql
except ImportError:
    print("psycopg2 not installed — install with: pip install psycopg2-binary")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# --------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------- #

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres123@localhost:5432/postgres",
)

PARTITIONED_TABLES = ["raw_alerts", "normalized_alerts", "audit_logs"]

RETENTION_MONTHS = 3  # 保留最近 N 个月的分数据


def _parse_url(url: str) -> dict[str, str]:
    import re
    m = re.match(
        r"postgresql(?:ql)?://(?P<user>[^:@]+):(?P<pw>[^@]+)@(?P<host>[^:]+):(?P<port>\d+)/(?P<db>.+)",
        url,
    )
    if not m:
        raise ValueError(f"Cannot parse DATABASE_URL: {url}")
    return m.groupdict()


# --------------------------------------------------------------- #
# 辅助函数
# --------------------------------------------------------------- #


def _conn():
    params = _parse_url(DATABASE_URL)
    return psycopg2.connect(
        host=params["host"],
        port=int(params["port"]),
        user=params["user"],
        password=params["pw"],
        dbname=params["db"],
        connect_timeout=10,
    )


def _month_bounds(year: int, month: int) -> tuple[str, str]:
    start = f"{year:04d}-{month:02d}-01"
    if month == 12:
        end = f"{year + 1:04d}-01-01"
    else:
        end = f"{year:04d}-{month + 1:02d}-01"
    return start, end


def _partition_exists(cur, child: str) -> bool:
    cur.execute("SELECT 1 FROM pg_class WHERE relname = %s", (child,))
    return cur.fetchone() is not None


def _list_partitions(cur, parent: str) -> list[str]:
    cur.execute(
        """
        SELECT inhrelid::regclass::text AS child
        FROM pg_inherits
        WHERE inhparent = %s::regclass
        ORDER BY inhrelid::regclass::text
        """,
        (parent,),
    )
    return [row[0] for row in cur.fetchall()]


def _partition_suffix(year: int, month: int) -> str:
    return f"{year:04d}{month:02d}"


# --------------------------------------------------------------- #
# 分区管理逻辑
# --------------------------------------------------------------- #


def ensure_partitions_for_month(
    cur,
    parent: str,
    year: int,
    month: int,
) -> bool:
    """确保指定月份的分区存在，不存在则创建。

    Args:
        cur: 数据库 cursor
        parent: 父表名（如 raw_alerts）
        year: 年份
        month: 月份

    Returns:
        True if partition was created or already exists
    """
    suffix = _partition_suffix(year, month)
    child = f"{parent}_{suffix}"

    if _partition_exists(cur, child):
        logger.debug("partition %s already exists", child)
        return True

    start, end = _month_bounds(year, month)
    create_sql = (
        f"CREATE TABLE IF NOT EXISTS {child} "
        f"PARTITION OF {parent} "
        f"FOR VALUES FROM ('{start}') TO ('{end}')"
    )

    try:
        cur.execute(create_sql)
        logger.info("created partition: %s (range: %s to %s)", child, start, end)
        return True
    except psycopg2.Error as exc:
        logger.error("failed to create partition %s: %s", child, exc)
        return False


def ensure_current_and_next_partitions(
    cur,
    parent: str,
) -> dict[str, Any]:
    """确保当前月和下月的分区都存在。

    Returns:
        dict with creation status for each month
    """
    now = datetime.now(timezone.utc)
    results: dict[str, Any] = {}

    # 当前月
    ok = ensure_partitions_for_month(cur, parent, now.year, now.month)
    results["current"] = {"year": now.year, "month": now.month, "created": ok}

    # 下月
    next_y = now.year if now.month < 12 else now.year + 1
    next_m = now.month + 1 if now.month < 12 else 1
    ok = ensure_partitions_for_month(cur, parent, next_y, next_m)
    results["next"] = {"year": next_y, "month": next_m, "created": ok}

    return results


def list_old_partitions(
    cur,
    parent: str,
    months_old: int = RETENTION_MONTHS,
) -> list[str]:
    """列出 N 个月前的所有分区（可归档候选）。

    Args:
        cur: 数据库 cursor
        parent: 父表名
        months_old: 保留月份数

    Returns:
        旧分区名列表
    """
    now = datetime.now(timezone.utc)
    target_y = now.year
    target_m = now.month - months_old
    while target_m <= 0:
        target_y -= 1
        target_m += 12

    suffix = _partition_suffix(target_y, target_m)
    all_parts = _list_partitions(cur, parent)
    old_parts = [p for p in all_parts if p < f"{parent}_{suffix}"]
    return old_parts


def detach_partition(cur, parent: str, child: str) -> bool:
    """Detach 一个旧分区（不会删除数据，只是从父表脱离）。

    Args:
        cur: 数据库 cursor
        parent: 父表名
        child: 子分区名

    Returns:
        True if successful
    """
    detach_sql = f"ALTER TABLE {parent} DETACH PARTITION {child}"
    try:
        cur.execute(detach_sql)
        logger.info("detached partition: %s from %s", child, parent)
        return True
    except psycopg2.Error as exc:
        logger.error("failed to detach partition %s: %s", child, exc)
        return False


# --------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------- #


def run_partition_maintenance() -> dict[str, Any]:
    """执行分区维护主流程。

    Returns:
        执行结果摘要
    """
    try:
        conn = _conn()
    except Exception as exc:
        logger.error("cannot connect to database: %s", exc)
        return {"success": False, "error": str(exc)}

    conn.autocommit = True
    cur = conn.cursor()
    now = datetime.now(timezone.utc)

    results: dict[str, Any] = {
        "timestamp": now.isoformat(),
        "success": True,
        "tables": {},
    }

    for parent in PARTITIONED_TABLES:
        table_result: dict[str, Any] = {}

        # 确保当前月和下月分区存在
        month_results = ensure_current_and_next_partitions(cur, parent)
        table_result["partitions"] = month_results

        # 检查是否有可归档的旧分区
        old_parts = list_old_partitions(cur, parent, RETENTION_MONTHS)
        table_result["old_partitions"] = old_parts
        table_result["old_partition_count"] = len(old_parts)

        results["tables"][parent] = table_result
        logger.info(
            "table %s: current=%d/%d, next=%d/%d, old_candidates=%d",
            parent,
            month_results["current"]["year"],
            month_results["current"]["month"],
            month_results["next"]["year"],
            month_results["next"]["month"],
            len(old_parts),
        )

    cur.close()
    conn.close()

    logger.info("partition maintenance completed")
    return results


def run_detach_old_partitions(dry_run: bool = True) -> dict[str, Any]:
    """执行旧分区脱离（dry_run 模式默认不真正执行）。

    Args:
        dry_run: True 则只打印不执行

    Returns:
        执行结果摘要
    """
    try:
        conn = _conn()
    except Exception as exc:
        logger.error("cannot connect to database: %s", exc)
        return {"success": False, "error": str(exc)}

    conn.autocommit = True
    cur = conn.cursor()

    results: dict[str, Any] = {"dry_run": dry_run, "detached": []}

    for parent in PARTITIONED_TABLES:
        old_parts = list_old_partitions(cur, parent, RETENTION_MONTHS)
        for part in old_parts:
            if dry_run:
                logger.info("[DRY-RUN] would detach: %s from %s", part, parent)
            else:
                ok = detach_partition(cur, parent, part)
                if ok:
                    results["detached"].append(part)

    cur.close()
    conn.close()
    return results


# --------------------------------------------------------------- #
# APScheduler 调度入口
# --------------------------------------------------------------- #


def start_scheduler() -> None:
    """启动 APScheduler 调度（每日凌晨 2 点执行）。"""
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
    except ImportError:
        logger.error("apscheduler not installed — run: pip install apscheduler")
        sys.exit(1)

    scheduler = AsyncIOScheduler(timezone="UTC")

    async def _run() -> None:
        run_partition_maintenance()

    # 每天凌晨 2 点执行
    scheduler.add_job(
        _run,
        "cron",
        hour=2,
        minute=0,
        timezone="UTC",
        id="partition_maintenance",
        name="分区维护（每日凌晨2点）",
        replace_existing=True,
    )

    scheduler.start()
    logger.info("partition scheduler started (runs daily at 02:00 UTC)")
    try:
        import asyncio
        asyncio.get_event_loop().run_forever()
    except (KeyboardInterrupt, SystemExit):
        logger.info("partition scheduler stopped")


# --------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------- #


def main() -> int:
    parser = argparse.ArgumentParser(description="PostgreSQL 分区管理")
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="启动 APScheduler 调度模式（每日凌晨2点执行）",
    )
    parser.add_argument(
        "--detach",
        action="store_true",
        help="执行旧分区脱离（默认 dry-run，仅打印）",
    )
    parser.add_argument(
        "--really",
        action="store_true",
        help="配合 --detach 使用：确认真正执行脱离（默认 dry-run）",
    )
    parser.add_argument(
        "--dsn",
        help="数据库连接字符串（覆盖 DATABASE_URL）",
    )
    args = parser.parse_args()

    global DATABASE_URL
    if args.dsn:
        DATABASE_URL = args.dsn

    if args.schedule:
        start_scheduler()
        return 0

    result = run_partition_maintenance()
    print("\n=== 分区维护结果 ===")
    print(f"时间: {result['timestamp']}")
    print(f"成功: {result['success']}")

    if not result["success"]:
        print(f"错误: {result.get('error')}")
        return 1

    for table, info in result["tables"].items():
        print(f"\n{table}:")
        curr = info["partitions"]["current"]
        print(f"  当前月 ({curr['year']}-{curr['month']:02d}): {'OK' if curr['created'] else 'FAILED'}")
        next_m = info["partitions"]["next"]
        print(f"  下月   ({next_m['year']}-{next_m['month']:02d}): {'OK' if next_m['created'] else 'FAILED'}")
        print(f"  旧分区候选: {info['old_partition_count']} 个")
        for p in info["old_partitions"]:
            print(f"    - {p}")

    if args.detach:
        print("\n=== 旧分区脱离 ===")
        dr = not args.really
        detach_result = run_detach_old_partitions(dry_run=dr)
        if dr:
            print("[DRY-RUN 模式] 以上分区将被脱离（添加 --really 执行）")
        else:
            print(f"已脱离: {detach_result['detached']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

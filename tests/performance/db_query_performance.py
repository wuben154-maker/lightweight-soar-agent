"""【测试Agent·测试与质量】
100 万条告警数据库查询性能验证。

运行方式：
    python -m tests.performance.db_query_performance

前置条件：
- PostgreSQL 运行中，已创建 soar 数据库
- 环境变量 DATABASE_URL 正确配置

测试目标（SRS 验收标准）：
- 100 万条告警 P95 查询 < 1s

测试查询场景：
1. 按时间范围过滤（主场景）
2. 按严重级 + 数据源过滤
3. 按 src_ip 精确查询
4. 分页查询（OFFSET）
5. COUNT(*) 全表
6. JOIN incidents 表
7. GROUP BY 聚合
8. 多字段组合过滤

输出：
- tests/performance/reports/db_query_perf_YYYYMMDD_HHMMSS.json
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import random

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# ── 配置 ──────────────────────────────────────────────────────────────────────

ALERT_COUNT = int(os.environ.get("PERF_TEST_ALERT_COUNT", "1000000"))
BATCH_SIZE = int(os.environ.get("PERF_TEST_BATCH_SIZE", "5000"))
REPORT_DIR = Path(__file__).resolve().parent / "reports"
REPORT_DIR.mkdir(exist_ok=True)

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://soar:soar@localhost:5432/soar"
)


# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class QueryResult:
    query_name: str
    duration_ms: float
    p95_ms: float | None = None
    min_ms: float | None = None
    max_ms: float | None = None
    rows_returned: int = 0
    explain_analyze: str | None = None
    index_used: bool | None = None
    error: str | None = None


@dataclass
class PerfReport:
    timestamp: str
    total_alerts: int
    queries: list[QueryResult]
    summary: dict[str, Any]
    sla_met: bool


# ── SQL 查询定义 ───────────────────────────────────────────────────────────────

QUERIES = [
    {
        "name": "time_range_filter",
        "sql": """
            SELECT * FROM normalized_alerts
            WHERE timestamp BETWEEN :start_ts AND :end_ts
            ORDER BY timestamp DESC
            LIMIT 100;
        """,
        "params": lambda: {
            "start_ts": int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp()),
            "end_ts": int(datetime.now(timezone.utc).timestamp()),
        },
        "iterations": 20,
    },
    {
        "name": "severity_source_filter",
        "sql": """
            SELECT * FROM normalized_alerts
            WHERE severity = :severity
              AND source = :source
            LIMIT 100;
        """,
        "params": lambda: {
            "severity": random.choice(["low", "medium", "high", "critical"]),
            "source": random.choice(["mde", "fortigate", "wazuh", "suricata"]),
        },
        "iterations": 20,
    },
    {
        "name": "src_ip_exact",
        "sql": """
            SELECT * FROM normalized_alerts
            WHERE src_ip = :src_ip
            LIMIT 100;
        """,
        "params": lambda: {
            "src_ip": f"10.{random.randint(1,200)}.{random.randint(1,200)}.{random.randint(1,200)}"
        },
        "iterations": 20,
    },
    {
        "name": "pagination_offset_1000",
        "sql": """
            SELECT * FROM normalized_alerts
            ORDER BY timestamp DESC
            OFFSET 1000 LIMIT 50;
        """,
        "params": lambda: {},
        "iterations": 20,
    },
    {
        "name": "pagination_offset_10000",
        "sql": """
            SELECT * FROM normalized_alerts
            ORDER BY timestamp DESC
            OFFSET 10000 LIMIT 50;
        """,
        "params": lambda: {},
        "iterations": 20,
    },
    {
        "name": "count_total",
        "sql": "SELECT COUNT(*) FROM normalized_alerts;",
        "params": lambda: {},
        "iterations": 10,
    },
    {
        "name": "join_incidents",
        "sql": """
            SELECT na.*, i.id as incident_id, i.severity as incident_severity
            FROM normalized_alerts na
            LEFT JOIN incidents i ON na.incident_id = i.id
            WHERE na.incident_id IS NOT NULL
            LIMIT 100;
        """,
        "params": lambda: {},
        "iterations": 20,
    },
    {
        "name": "group_by_severity",
        "sql": """
            SELECT severity, COUNT(*) as count
            FROM normalized_alerts
            WHERE timestamp > :since
            GROUP BY severity
            ORDER BY count DESC;
        """,
        "params": lambda: {
            "since": int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp()),
        },
        "iterations": 20,
    },
    {
        "name": "group_by_source",
        "sql": """
            SELECT source, COUNT(*) as count
            FROM normalized_alerts
            WHERE timestamp > :since
            GROUP BY source
            ORDER BY count DESC
            LIMIT 20;
        """,
        "params": lambda: {
            "since": int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp()),
        },
        "iterations": 20,
    },
    {
        "name": "multi_field_filter",
        "sql": """
            SELECT * FROM normalized_alerts
            WHERE severity IN (:s1, :s2)
              AND source IN (:src1, :src2)
              AND disposition = :disp
              AND timestamp > :since
            LIMIT 100;
        """,
        "params": lambda: {
            "s1": "high",
            "s2": "critical",
            "src1": "mde",
            "src2": "fortigate",
            "disp": "pending",
            "since": int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp()),
        },
        "iterations": 20,
    },
    {
        "name": "distinct_categories",
        "sql": "SELECT DISTINCT category FROM normalized_alerts;",
        "params": lambda: {},
        "iterations": 10,
    },
    {
        "name": "alert_detail_by_id",
        "sql": """
            SELECT * FROM normalized_alerts
            WHERE id = :id;
        """,
        "params": lambda: {
            "id": f"alert-test-{uuid4().hex[:12]}",
        },
        "iterations": 50,
    },
]


# ── 数据库操作 ─────────────────────────────────────────────────────────────────

async def get_engine():
    """获取数据库引擎."""
    from sqlalchemy.ext.asyncio import create_async_engine

    return create_async_engine(DATABASE_URL, echo=False, pool_size=10, max_overflow=5)


async def run_query(
    engine,
    sql: str,
    params: dict[str, Any],
) -> tuple[float, Any]:
    """运行单个查询，返回 (duration_ms, result)."""
    from sqlalchemy import text

    start = time.perf_counter()
    async with engine.connect() as conn:
        result = await conn.execute(text(sql), params)
        rows = result.fetchall()
    duration_ms = (time.perf_counter() - start) * 1000
    return duration_ms, rows


async def run_explain_analyze(
    engine,
    sql: str,
    params: dict[str, Any],
) -> tuple[str, bool]:
    """运行 EXPLAIN ANALYZE，返回 (plan, uses_index)."""
    from sqlalchemy import text

    explain_sql = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}"
    async with engine.connect() as conn:
        result = await conn.execute(text(explain_sql), params)
        rows = result.fetchall()
        plan = "\n".join(row[0] for row in rows)

    # 检查是否使用索引
    index_used = "Index Scan" in plan or "Index Only Scan" in plan or "Bitmap Index Scan" in plan

    return plan, index_used


async def seed_alerts(engine, count: int, batch_size: int = BATCH_SIZE):
    """批量插入测试告警数据（如果表为空）."""
    from sqlalchemy import text

    # 检查是否已有数据
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT COUNT(*) FROM normalized_alerts"))
        row = result.fetchone()
        existing_count = row[0] if row else 0

    if existing_count >= count:
        print(f"  数据库已有 {existing_count:,} 条告警，足够测试")
        return

    print(f"  开始插入 {count:,} 条测试告警（分批，每批 {batch_size:,}）...")

    inserted = existing_count
    base_time = datetime.now(timezone.utc) - timedelta(days=30)

    while inserted < count:
        batch = min(batch_size, count - inserted)
        values = []
        params: dict[str, Any] = {}

        for i in range(batch):
            idx = inserted + i
            alert_id = f"perf-{uuid4().hex[:12]}"
            ts = base_time + timedelta(seconds=idx * 2.5)  # 30 天内均匀分布

            values.append(
                f"(:id_{i}, :ts_{i}, :severity_{i}, :source_{i}, :title_{i}, "
                f":category_{i}, :src_ip_{i}, :dst_ip_{i}, :user_{i}, "
                f":disposition_{i}, :confidence_{i}, :raw_{i})"
            )

            params[f"id_{i}"] = alert_id
            params[f"ts_{i}"] = int(ts.timestamp())
            params[f"severity_{i}"] = random.choice(["low", "medium", "high", "critical"])
            params[f"source_{i}"] = random.choice(["mde", "fortigate", "wazuh", "suricata", "syslog"])
            params[f"title_{i}"] = f"性能测试告警 {idx}"
            params[f"category_{i}"] = random.choice(["malware", "phishing", "bruteforce", "lateral_movement", "data_exfiltration"])
            params[f"src_ip_{i}"] = f"10.{random.randint(1,200)}.{random.randint(1,200)}.{random.randint(1,200)}"
            params[f"dst_ip_{i}"] = f"192.168.{random.randint(1,200)}.{random.randint(1,200)}"
            params[f"user_{i}"] = f"user-{random.randint(1,1000)}"
            params[f"disposition_{i}"] = random.choice(["pending", "suppressed", "escalated", "resolved"])
            params[f"confidence_{i}"] = round(random.uniform(0.1, 1.0), 3)
            params[f"raw_{i}"] = json.dumps({"test": True, "idx": idx})

        sql = f"""
            INSERT INTO normalized_alerts
            (id, timestamp, severity, source, title, category, src_ip, dst_ip,
             user_name, disposition, confidence, raw)
            VALUES {", ".join(values)}
            ON CONFLICT (id) DO NOTHING
        """

        async with engine.connect() as conn:
            await conn.execute(text(sql), params)
            await conn.commit()

        inserted += batch
        if inserted % 50000 == 0:
            print(f"    已插入 {inserted:,} / {count:,}")

    print(f"  插入完成：总计 {inserted:,} 条告警")


# ── 主测试 ─────────────────────────────────────────────────────────────────────

async def run_db_perf_test(
    total_alerts: int = ALERT_COUNT,
) -> PerfReport:
    """执行数据库性能测试."""
    print("=" * 60)
    print("100 万条告警数据库查询性能验证")
    print("=" * 60)

    engine = await get_engine()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # 1. 确保有足够的测试数据
    print("\n[1/3] 检查/填充测试数据...")
    await seed_alerts(engine, total_alerts)

    # 验证数量
    from sqlalchemy import text
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT COUNT(*) FROM normalized_alerts"))
        row = result.fetchone()
        actual_count = row[0] if row else 0
    print(f"  当前告警总数：{actual_count:,}")

    # 2. 执行查询测试
    print("\n[2/3] 执行查询测试...")
    results: list[QueryResult] = []

    for q_def in QUERIES:
        name = q_def["name"]
        sql = q_def["sql"].strip()
        params_fn = q_def["params"]
        iterations = q_def["iterations"]

        print(f"\n  查询: {name}")
        durations: list[float] = []
        rows_returned = 0
        explain_plan = ""
        index_used = None
        error = None

        for i in range(iterations):
            try:
                params = params_fn()
                duration_ms, rows = await run_query(engine, sql, params)
                durations.append(duration_ms)
                rows_returned = len(rows)
            except Exception as e:
                error = str(e)[:100]
                print(f"    ERROR: {e}")

        if durations:
            durations.sort()
            p95_idx = int(len(durations) * 0.95)
            p95 = durations[p95_idx]
            avg = sum(durations) / len(durations)
            min_d = durations[0]
            max_d = durations[-1]

            # EXPLAIN ANALYZE（仅第一次）
            try:
                explain_plan, index_used = await run_explain_analyze(
                    engine, sql, params_fn()
                )
            except Exception:
                pass

            print(f"    迭代 {iterations} 次 | 平均 {avg:.1f}ms | P95 {p95:.1f}ms | 范围 [{min_d:.1f}, {max_d:.1f}]ms | 行数 {rows_returned}")

            results.append(QueryResult(
                query_name=name,
                duration_ms=avg,
                p95_ms=p95,
                min_ms=min_d,
                max_ms=max_d,
                rows_returned=rows_returned,
                explain_analyze=explain_plan[:500] if explain_plan else None,
                index_used=index_used,
            ))
        else:
            print(f"    ERROR: {error}")
            results.append(QueryResult(
                query_name=name,
                duration_ms=999999,
                error=error,
            ))

    # 3. 生成报告
    print("\n[3/3] 生成报告...")

    p95_results = [r for r in results if r.p95_ms is not None]
    slowest = max(p95_results, key=lambda r: r.p95_ms) if p95_results else None

    # SLA 检查：所有查询 P95 < 1000ms
    sla_met = all((r.p95_ms or 999999) < 1000 for r in p95_results)

    summary = {
        "total_alerts": actual_count,
        "queries_executed": len(results),
        "queries_meeting_sla": sum(1 for r in p95_results if r.p95_ms < 1000),
        "queries_missing_sla": sum(1 for r in p95_results if r.p95_ms >= 1000),
        "slowest_query": slowest.query_name if slowest else None,
        "slowest_p95_ms": slowest.p95_ms if slowest else None,
        "all_p95_values_ms": [r.p95_ms for r in p95_results],
    }

    report = PerfReport(
        timestamp=datetime.now(timezone.utc).isoformat(),
        total_alerts=actual_count,
        queries=results,
        summary=summary,
        sla_met=sla_met,
    )

    # 写文件
    report_path = REPORT_DIR / f"db_query_perf_{timestamp}.json"
    with open(report_path, "w") as f:
        json.dump(
            {
                "timestamp": report.timestamp,
                "total_alerts": report.total_alerts,
                "queries": [
                    {
                        **vars(q),
                        "explain_analyze": q.explain_analyze[:200] if q.explain_analyze else None,
                    }
                    for q in report.queries
                ],
                "summary": report.summary,
                "sla_met": report.sla_met,
            },
            f,
            indent=2,
        )

    # 控制台总结
    print("\n" + "=" * 60)
    print("性能测试结果")
    print("=" * 60)
    print(f"  总告警数:       {actual_count:,}")
    print(f"  查询数量:       {len(results)}")
    print(f"  SLA 通过:       {summary['queries_meeting_sla']}/{len(results)}")
    print(f"  SLA 失败:       {summary['queries_missing_sla']}/{len(results)}")
    if slowest:
        print(f"  最慢查询:       {slowest.query_name} (P95={slowest.p95_ms:.1f}ms)")
    print(f"  最终判定:       {'通过 (P95 < 1s)' if sla_met else '未通过'}")
    print(f"  报告文件:       {report_path}")
    print("=" * 60)

    print("\n详细结果：")
    print(f"{'查询名称':<35} {'P95(ms)':<12} {'索引':<8} {'SLA'}")
    print("-" * 70)
    for r in results:
        status = "PASS" if r.p95_ms and r.p95_ms < 1000 else ("N/A" if r.error else "FAIL")
        idx_str = "Yes" if r.index_used else "No" if r.index_used is not None else "?"
        print(f"{r.query_name:<35} {r.p95_ms:<12.1f} {idx_str:<8} {status}")

    await engine.dispose()
    return report


# ── 入口 ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    asyncio.run(run_db_perf_test())

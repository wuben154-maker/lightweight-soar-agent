"""数据库查询性能 benchmark.

SRS 验收: 100 万条数据下 P95 < 1s.

使用方式:
    python tests/performance/db_benchmark.py                         # 默认 100 万
    python tests/performance/db_benchmark.py --rows 100000 --quick   # 快速烟测

使用 SQLite in-memory (默认) 或传入 --dsn 连接真实 Postgres.

【测试Agent·测试与质量】
"""

from __future__ import annotations

import argparse
import random
import statistics
import string
import sys
import time
from datetime import datetime, timedelta, timezone


def _rand_str(n: int) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=n))


def _gen_row(i: int) -> tuple:
    now = datetime.now(timezone.utc) - timedelta(seconds=random.randint(0, 30 * 86400))
    severities = ["informational", "low", "medium", "high", "critical"]
    sources = ["mde", "fortigate", "windows"]
    return (
        f"alert-{i:09d}",  # id
        random.choice(sources),  # source
        random.choice(severities),  # severity
        f"host-{random.randint(0, 9999):04d}",  # host
        f"10.0.{random.randint(0,255)}.{random.randint(0,255)}",  # src_ip
        now.isoformat(),  # timestamp
        f"title-{_rand_str(40)}",  # title
        _rand_str(200),  # raw_json (stub)
    )


def _setup_sqlite(conn, rows: int, batch: int = 5000) -> None:
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS alerts (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            severity TEXT NOT NULL,
            host TEXT,
            src_ip TEXT,
            ts TEXT NOT NULL,
            title TEXT,
            raw TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_alerts_ts ON alerts(ts);
        CREATE INDEX IF NOT EXISTS ix_alerts_severity_ts ON alerts(severity, ts);
        CREATE INDEX IF NOT EXISTS ix_alerts_source_ts ON alerts(source, ts);
    """
    )
    conn.commit()
    t0 = time.perf_counter()
    data = []
    for i in range(rows):
        data.append(_gen_row(i))
        if len(data) >= batch:
            cur.executemany("INSERT INTO alerts VALUES (?,?,?,?,?,?,?,?)", data)
            conn.commit()
            data.clear()
    if data:
        cur.executemany("INSERT INTO alerts VALUES (?,?,?,?,?,?,?,?)", data)
        conn.commit()
    print(f"[seed] inserted {rows} rows in {time.perf_counter()-t0:.2f}s")


def _run_query(conn, sql: str, params: tuple = ()) -> tuple[int, float]:
    t0 = time.perf_counter()
    cur = conn.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    return len(rows), (time.perf_counter() - t0) * 1000.0


def _bench(conn, iters: int = 30) -> dict:
    queries = {
        "pagination_by_ts": (
            "SELECT id FROM alerts ORDER BY ts DESC LIMIT 50 OFFSET ?",
            lambda: (random.randint(0, 1000) * 50,),
        ),
        "filter_by_severity": (
            "SELECT id FROM alerts WHERE severity = ? ORDER BY ts DESC LIMIT 100",
            lambda: (random.choice(["low", "medium", "high", "critical"]),),
        ),
        "count_by_source": ("SELECT source, COUNT(*) FROM alerts GROUP BY source", lambda: ()),
        "aggregate_severity_last_24h": (
            "SELECT severity, COUNT(*) FROM alerts WHERE ts >= ? GROUP BY severity",
            lambda: ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),),
        ),
        "lookup_by_id": (
            "SELECT * FROM alerts WHERE id = ?",
            lambda: (f"alert-{random.randint(0, 1_000_000):09d}",),
        ),
    }
    results = {}
    for name, (sql, args) in queries.items():
        samples = []
        for _ in range(iters):
            _, ms = _run_query(conn, sql, args())
            samples.append(ms)
        samples.sort()
        p50 = statistics.median(samples)
        p95 = samples[int(0.95 * len(samples)) - 1]
        p99 = samples[int(0.99 * len(samples)) - 1]
        results[name] = {
            "p50_ms": p50,
            "p95_ms": p95,
            "p99_ms": p99,
            "iters": iters,
            "min_ms": samples[0],
            "max_ms": samples[-1],
        }
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=1_000_000)
    ap.add_argument("--iters", type=int, default=30)
    ap.add_argument("--quick", action="store_true", help="smoke test: rows=10k iters=10")
    ap.add_argument(
        "--dsn", default=None, help="optional postgres DSN; defaults to sqlite :memory:"
    )
    args = ap.parse_args()
    if args.quick:
        args.rows = 10_000
        args.iters = 10

    if args.dsn:
        try:
            import psycopg  # type: ignore
        except Exception:
            print("psycopg not available; fallback to sqlite")
            args.dsn = None

    if not args.dsn:
        import sqlite3

        conn = sqlite3.connect(":memory:")
    else:
        import psycopg  # type: ignore

        conn = psycopg.connect(args.dsn)

    _setup_sqlite(conn, rows=args.rows)
    results = _bench(conn, iters=args.iters)

    print("\n=== DB Benchmark ===")
    print(f"rows: {args.rows:,}  iters per query: {args.iters}")
    print(f"{'query':32} {'p50(ms)':>10} {'p95(ms)':>10} {'p99(ms)':>10}")
    worst_p95 = 0.0
    for name, m in results.items():
        print(f"{name:32} {m['p50_ms']:10.2f} {m['p95_ms']:10.2f} {m['p99_ms']:10.2f}")
        worst_p95 = max(worst_p95, m["p95_ms"])
    target_ms = 1000.0
    status = "PASS" if worst_p95 < target_ms else "FAIL"
    print(f"\n[{status}] worst P95 = {worst_p95:.2f}ms (SRS target < {target_ms}ms)")
    return 0 if worst_p95 < target_ms else 1


if __name__ == "__main__":
    sys.exit(main())

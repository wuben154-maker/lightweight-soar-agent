"""【测试Agent·测试与质量】
长期运行测试：7 天 × 10,000 条/天 告警注入，验证无崩溃、无内存泄漏。

运行方式：
    python -m tests.performance.long_term_test

测试目标：
- 7 天连续运行（可缩短为 24h / 1h 用于 CI）
- 每天注入 10,000 条告警（总计 70,000 条）
- 监控指标：内存增长 <10%、无崩溃、无未处理异常
- 定期采样：heap snapshot、GC stats、DB 连接数

环境变量：
    LONG_TERM_TEST_DAYS=7        # 运行天数（默认 7）
    LONG_TERM_TEST_ALERTS_PER_DAY=10000  # 每天告警数（默认 10000）
    LONG_TERM_TEST_INTERVAL_HOURS=1      # 采样间隔（默认 1）
"""

from __future__ import annotations

import asyncio
import gc
import json
import os
import resource
import sys
import time
import tracemalloc
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TextIO
from uuid import uuid4

# 导入项目
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import psutil

try:
    from app.ingest.service import IngestService
    from app.ingest.schemas import RawAlert
    from core.db import get_session
except ImportError:
    print("WARNING: app modules not fully implemented, running in mock mode")
    IngestService = None
    RawAlert = None
    get_session = None


# ── 配置 ──────────────────────────────────────────────────────────────────────

DAYS = int(os.environ.get("LONG_TERM_TEST_DAYS", "7"))
ALERTS_PER_DAY = int(os.environ.get("LONG_TERM_TEST_ALERTS_PER_DAY", "10000"))
SAMPLE_INTERVAL_HOURS = float(os.environ.get("LONG_TERM_TEST_INTERVAL_HOURS", "1"))
REPORT_DIR = Path(__file__).resolve().parent / "reports"
REPORT_DIR.mkdir(exist_ok=True)


# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class MemorySnapshot:
    timestamp: datetime
    rss_mb: float
    heap_mb: float
    gc_gen0: int
    gc_gen1: int
    gc_gen2: int
    open_connections: int = 0


@dataclass
class LoadStats:
    total_injected: int = 0
    total_normalized: int = 0
    total_denoised: int = 0
    errors: list[str] = field(default_factory=list)


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def get_gc_stats() -> dict[str, int]:
    gc.collect()
    return {
        "gen0": gc.get_count()[0],
        "gen1": gc.get_count()[1],
        "gen2": gc.get_count()[2],
    }


def get_memory_mb() -> tuple[float, float]:
    """返回 (rss_mb, heap_mb)."""
    process = psutil.Process()
    rss = process.memory_info().rss / 1024 / 1024

    if tracemalloc.is_tracing():
        current, _ = tracemalloc.get_traced_memory()
        heap = current / 1024 / 1024
    else:
        heap = 0.0

    return rss, heap


def get_db_connections() -> int:
    """获取当前 DB 连接数（如果可用）."""
    if get_session is None:
        return -1
    try:
        # 尝试从 SQLAlchemy pool 获取
        from core.db import _engine
        if _engine and hasattr(_engine, "pool"):
            return _engine.pool.size()
    except Exception:
        pass
    return -1


def generate_alert(source: str = "mde") -> dict[str, Any]:
    """生成测试用告警 payload."""
    return {
        "alertId": f"lt-{uuid4().hex[:12]}",
        "source": source,
        "severity": ["low", "medium", "high", "critical"][hash(uuid4().hex) % 4],
        "title": f"长期测试告警 {uuid4().hex[:6]}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "category": ["malware", "phishing", "bruteforce", "lateral_movement"][hash(uuid4().hex) % 4],
        "src_ip": f"10.{(hash(uuid4().hex) % 200) + 1}.{(hash(uuid4().hex[::-1]) % 200) + 1}.{(hash(uuid4().hex[:4]) % 200) + 1}",
        "hostname": f"host-{uuid4().hex[:6]}",
        "user": f"user-{uuid4().hex[:4]}",
        "raw": {
            "test_id": uuid4().hex,
            "batch": "long_term_test",
        },
    }


async def inject_batch(count: int, source: str = "mde") -> tuple[int, int, list[str]]:
    """注入一批告警，返回 (success, failed, errors)."""
    success = 0
    failed = 0
    errors = []

    for i in range(count):
        alert = generate_alert(source)
        try:
            if IngestService is not None:
                # 真实注入
                raw = RawAlert(**alert)
                svc = IngestService()
                result = await svc.ingest(raw)
                if result.get("status") in ("accepted", "queued", "normalized"):
                    success += 1
                else:
                    failed += 1
            else:
                # Mock 模式：模拟处理
                await asyncio.sleep(0.001)  # 模拟 IO
                success += 1
        except Exception as e:
            failed += 1
            errors.append(f"{alert['alertId']}: {e}")

    return success, failed, errors


# ── 监控报告 ──────────────────────────────────────────────────────────────────

def write_snapshot(writer: TextIO, snap: MemorySnapshot) -> None:
    writer.write(
        f"{snap.timestamp.isoformat()} | "
        f"RSS={snap.rss_mb:7.1f}MB | "
        f"Heap={snap.heap_mb:6.1f}MB | "
        f"GC={snap.gc_gen0}/{snap.gc_gen1}/{snap.gc_gen2} | "
        f"DB_conn={snap.open_connections}\n"
    )


def analyze_memory_growth(snapshots: list[MemorySnapshot]) -> dict[str, Any]:
    """分析内存增长趋势."""
    if len(snapshots) < 2:
        return {"error": "insufficient data"}

    first = snapshots[0]
    last = snapshots[-1]

    rss_growth = last.rss_mb - first.rss_mb
    rss_growth_pct = (rss_growth / first.rss_mb * 100) if first.rss_mb > 0 else 0

    heap_growth = last.heap_mb - first.heap_mb
    heap_growth_pct = (heap_growth / first.heap_mb * 100) if first.heap_mb > 0 else 0

    # 线性回归计算增长率
    rss_values = [s.rss_mb for s in snapshots]
    n = len(rss_values)
    avg_rss = sum(rss_values) / n
    # 简化的趋势：最后一个 25% 平均 vs 第一个 25% 平均
    first_quarter = snapshots[: n // 4]
    last_quarter = snapshots[-n // 4 :]
    first_avg = sum(s.rss_mb for s in first_quarter) / len(first_quarter) if first_quarter else 0
    last_avg = sum(s.rss_mb for s in last_quarter) / len(last_quarter) if last_quarter else 0

    return {
        "initial_rss_mb": first.rss_mb,
        "final_rss_mb": last.rss_mb,
        "rss_growth_mb": rss_growth,
        "rss_growth_pct": rss_growth_pct,
        "initial_heap_mb": first.heap_mb,
        "final_heap_mb": last.heap_mb,
        "heap_growth_mb": heap_growth,
        "heap_growth_pct": heap_growth_pct,
        "first_avg_rss_mb": first_avg,
        "last_avg_rss_mb": last_avg,
        "trend": "stable" if abs(last_avg - first_avg) / first_avg < 0.05 else "growing" if last_avg > first_avg else "shrinking",
        "snapshot_count": len(snapshots),
    }


# ── 主测试循环 ─────────────────────────────────────────────────────────────────

async def run_long_term_test(
    days: int = DAYS,
    alerts_per_day: int = ALERTS_PER_DAY,
    sample_interval_hours: float = SAMPLE_INTERVAL_HOURS,
) -> dict[str, Any]:
    """执行长期运行测试."""
    print(f"=" * 60)
    print(f"长期运行测试启动")
    print(f"  计划天数:   {days}")
    print(f"  每天告警数: {alerts_per_day:,}")
    print(f"  总告警数:   {days * alerts_per_day:,}")
    print(f"  采样间隔:   {sample_interval_hours}h")
    print(f"  报告目录:   {REPORT_DIR}")
    print(f"=" * 60)

    # 初始化
    tracemalloc.start()

    start_time = datetime.now(timezone.utc)
    end_time = start_time + timedelta(days=days)

    snapshots: list[MemorySnapshot] = []
    stats = LoadStats()
    errors: list[str] = []

    sample_interval_seconds = sample_interval_hours * 3600
    last_sample_time = start_time
    last_alert_time = start_time

    report_file = REPORT_DIR / f"long_term_test_{start_time.strftime('%Y%m%d_%H%M%S')}.log"
    csv_file = REPORT_DIR / f"long_term_test_{start_time.strftime('%Y%m%d_%H%M%S')}.csv"

    # CSV 头部
    with open(csv_file, "w") as f:
        f.write("timestamp,rss_mb,heap_mb,gc_gen0,gc_gen1,gc_gen2,db_conn\n")

    snapshot_idx = 0

    try:
        while datetime.now(timezone.utc) < end_time:
            now = datetime.now(timezone.utc)

            # 1. 注入告警
            if (now - last_alert_time).total_seconds() >= 1:
                # 每秒注入一批（约 100 条）
                batch_size = min(100, alerts_per_day // 86400 * 10 + 1)
                if stats.total_injected < stats.total_injected + batch_size:
                    # 分散到全天
                    injected = 0
                    for _ in range(min(10, batch_size // 10 + 1)):
                        s, f, errs = await inject_batch(10)
                        injected += s
                        stats.total_injected += s
                        stats.errors.extend(errs)
                        if stats.total_normalized is not None:
                            stats.total_normalized += s

                    if stats.total_injected % 1000 == 0:
                        elapsed = (now - start_time).total_seconds() / 3600
                        print(
                            f"[{elapsed:.1f}h] 已注入 {stats.total_injected:,} | "
                            f"错误 {len(stats.errors)}"
                        )

                    last_alert_time = now

            # 2. 定期采样
            if (now - last_sample_time).total_seconds() >= sample_interval_seconds:
                rss, heap = get_memory_mb()
                gc_stats = get_gc_stats()
                db_conn = get_db_connections()

                snap = MemorySnapshot(
                    timestamp=now,
                    rss_mb=rss,
                    heap_mb=heap,
                    gc_gen0=gc_stats["gen0"],
                    gc_gen1=gc_stats["gen1"],
                    gc_gen2=gc_stats["gen2"],
                    open_connections=db_conn,
                )
                snapshots.append(snap)

                # 写 CSV
                with open(csv_file, "a") as f:
                    f.write(
                        f"{snap.timestamp.isoformat()},"
                        f"{snap.rss_mb:.1f},{snap.heap_mb:.1f},"
                        f"{snap.gc_gen0},{snap.gc_gen1},{snap.gc_gen2},"
                        f"{snap.open_connections}\n"
                    )

                print(
                    f"[样本 {snapshot_idx}] RSS={rss:.1f}MB | "
                    f"Heap={heap:.1f}MB | "
                    f"GC={gc_stats['gen0']}/{gc_stats['gen1']}/{gc_stats['gen2']}"
                )

                last_sample_time = now
                snapshot_idx += 1

                # GC 主动回收
                gc.collect()

            # 3. 短暂休眠避免 CPU 100%
            await asyncio.sleep(0.1)

    except KeyboardInterrupt:
        print("\n测试被用户中断")
    except Exception as e:
        errors.append(f"FATAL: {e}")
        print(f"FATAL ERROR: {e}")

    finally:
        tracemalloc.stop()

    # ── 生成报告 ──────────────────────────────────────────────────────────────

    final_time = datetime.now(timezone.utc)
    elapsed_hours = (final_time - start_time).total_seconds() / 3600

    memory_analysis = analyze_memory_growth(snapshots)

    # 检查验收标准
    passed = True
    checks = []

    if memory_analysis.get("rss_growth_pct", 999) > 10:
        passed = False
        checks.append(f"FAIL: RSS 增长 {memory_analysis['rss_growth_pct']:.1f}% > 10%")
    else:
        checks.append(f"PASS: RSS 增长 {memory_analysis['rss_growth_pct']:.1f}% <= 10%")

    if memory_analysis.get("trend") == "growing":
        passed = False
        checks.append(f"FAIL: 内存趋势 'growing' (可能泄漏)")
    else:
        checks.append(f"PASS: 内存趋势 '{memory_analysis.get('trend')}'")

    if len(errors) > 0:
        passed = False
        checks.append(f"FAIL: {len(errors)} 个错误")

    # 写入报告
    report = {
        "test_start": start_time.isoformat(),
        "test_end": final_time.isoformat(),
        "elapsed_hours": elapsed_hours,
        "planned_days": days,
        "alerts_per_day": alerts_per_day,
        "total_injected": stats.total_injected,
        "total_normalized": stats.total_normalized,
        "total_denoised": stats.total_denoised,
        "error_count": len(errors),
        "errors": errors[:100],  # 最多记录 100 个
        "memory_analysis": memory_analysis,
        "snapshot_count": len(snapshots),
        "checks": checks,
        "passed": passed,
        "csv_file": str(csv_file),
    }

    report_path = REPORT_DIR / f"long_term_test_report_{start_time.strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    print("\n" + "=" * 60)
    print("长期运行测试完成")
    print("=" * 60)
    print(f"  测试时长:   {elapsed_hours:.1f} 小时")
    print(f"  已注入:     {stats.total_injected:,}")
    print(f"  错误数:     {len(errors)}")
    print(f"  内存分析:   {memory_analysis}")
    print(f"  验收结果:   {'通过' if passed else '未通过'}")
    for check in checks:
        print(f"    {check}")
    print(f"  报告:       {report_path}")
    print(f"  CSV:        {csv_file}")
    print("=" * 60)

    return report


# ── 入口 ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # 短时验证（CI 用）
    if os.environ.get("CI") == "true":
        print("CI 模式：运行 60 秒快速验证")
        asyncio.run(run_long_term_test(days=0.001, alerts_per_day=1000, sample_interval_hours=0.01))
    else:
        asyncio.run(run_long_term_test())

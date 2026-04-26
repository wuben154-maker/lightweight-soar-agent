"""P4-10 关键路径 P95 性能达标验证.

SRS 性能目标:
- 降噪 < 500ms (当前目标)
- 决策 < 100ms
- 关联 < 500ms
- API < 1s

运行方式:
    python tests/performance/pipeline_benchmark.py        # 标准测试
    python tests/performance/pipeline_benchmark.py --quick  # 快速烟测

【测试Agent·测试与质量】
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from datetime import datetime, timezone
from typing import Callable

from app.denoise.decision import DecisionEngine
from app.denoise.engine import DenoiseEngine
from app.denoise.metrics_recorder import MetricsRecorder
from app.denoise.rule_loader import RuleLoader
from core.models import (
    DenoiseActionEnum,
    NormalizedAlert,
    RuleHit,
    SeverityEnum,
)


# --------------------------------------------------------------------- #
# 数据生成
# --------------------------------------------------------------------- #
def make_alert(idx: int = 0) -> NormalizedAlert:
    return NormalizedAlert(
        alert_id=f"bench-{idx:06d}",
        source_type="mde",
        occurred_at=datetime.now(timezone.utc),
        severity=SeverityEnum.HIGH,
        confidence=0.85,
        raw_payload={},
        trace_id=f"trace-{idx}",
    )


# --------------------------------------------------------------------- #
# 单步测量
# --------------------------------------------------------------------- #
def time_fn(fn: Callable, *args, **kwargs) -> tuple[object, float]:
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, (time.perf_counter() - t0) * 1000.0


def benchmark(name: str, fn: Callable, samples: int = 100, warmup: int = 10) -> dict:
    """对 fn 跑 warmup + samples 次，返回 p50/p95/p99."""
    for _ in range(warmup):
        fn()
    times = []
    for _ in range(samples):
        _, ms = time_fn(fn)
        times.append(ms)
    times.sort()
    p50 = times[int(0.50 * len(times))]
    p95 = times[int(0.95 * len(times))]
    p99 = times[int(0.99 * len(times))]
    return {"p50": p50, "p95": p95, "p99": p99, "min": times[0], "max": times[-1], "samples": samples}


# --------------------------------------------------------------------- #
# 规则引擎初始化
# --------------------------------------------------------------------- #
def make_engine() -> DenoiseEngine:
    loader = RuleLoader("app/denoise/baseline_rules.yaml")
    return DenoiseEngine(loader=loader, metrics=MetricsRecorder(), decision=DecisionEngine())


# --------------------------------------------------------------------- #
# 主测试
# --------------------------------------------------------------------- #
def run_pipeline_bench(iters: int = 100) -> dict:
    engine = make_engine()
    alerts = [make_alert(i) for i in range(iters)]

    # 预热
    for a in alerts[:10]:
        engine.process(a)

    # 降噪 benchmark
    denoise_times = []
    for a in alerts:
        _, ms = time_fn(engine.process, a)
        denoise_times.append(ms)
    denoise_times.sort()

    # 决策 benchmark (单独测)
    decision = DecisionEngine()
    ctx = engine._build_context(None)  # type: ignore
    alert = make_alert(0)
    decision_times = []
    for _ in range(iters):
        _, ms = time_fn(
            decision.decide,
            alert=alert,
            severity_after=SeverityEnum.HIGH,
            confidence_score=0.85,
            is_suppressed=False,
            ctx=ctx,
        )
        decision_times.append(ms)
    decision_times.sort()

    # 关联 (compute_aggregation_key / compute_dedupe_key)
    from app.denoise.rules.aggregation import compute_aggregation_key
    from app.denoise.rules.dedup import compute_dedupe_key

    corr_times = []
    for a in alerts:
        _, t1 = time_fn(compute_dedupe_key, a)
        _, t2 = time_fn(compute_aggregation_key, a)
        corr_times.append(t1 + t2)
    corr_times.sort()

    return {
        "denoise": {
            "p50": denoise_times[int(0.50 * len(denoise_times))],
            "p95": denoise_times[int(0.95 * len(denoise_times))],
            "p99": denoise_times[int(0.99 * len(denoise_times))],
            "min": denoise_times[0],
            "max": denoise_times[-1],
        },
        "decision": {
            "p50": decision_times[int(0.50 * len(decision_times))],
            "p95": decision_times[int(0.95 * len(decision_times))],
            "p99": decision_times[int(0.99 * len(decision_times))],
            "min": decision_times[0],
            "max": decision_times[-1],
        },
        "correlation": {
            "p50": corr_times[int(0.50 * len(corr_times))],
            "p95": corr_times[int(0.95 * len(corr_times))],
            "p99": corr_times[int(0.99 * len(corr_times))],
            "min": corr_times[0],
            "max": corr_times[-1],
        },
    }


# --------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--quick", action="store_true", help="10 iterations for smoke test")
    args = ap.parse_args()
    iters = 10 if args.quick else args.iters

    print(f"\n=== P4-10 关键路径性能验证 (iterations={iters}) ===")
    results = run_pipeline_bench(iters)

    targets = {
        "denoise": 500.0,
        "decision": 100.0,
        "correlation": 500.0,
    }

    all_pass = True
    print(f"\n{'Path':20} {'P50(ms)':>10} {'P95(ms)':>10} {'P99(ms)':>10} {'Target':>10} {'Status':>8}")
    print("-" * 75)
    for path, m in results.items():
        target = targets[path]
        p95 = m["p95"]
        status = "PASS" if p95 < target else "FAIL"
        if status == "FAIL":
            all_pass = False
        print(f"{path:20} {m['p50']:10.2f} {p95:10.2f} {m['p99']:10.2f} {target:10.2f} {status:>8}")

    # API 验证需要 HTTP 服务，这里用导入测试代替
    print("\n[INFO] API <1s 验证: 需要服务运行，通过 Locust 压测覆盖 (tests/performance/locustfile.py)")
    print(f"\n[{'PASS' if all_pass else 'FAIL'}] Overall: {'所有路径达标' if all_pass else '存在瓶颈路径'}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
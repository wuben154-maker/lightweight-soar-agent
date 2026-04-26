"""降噪效果统计脚本。

【降噪Agent·降噪与事件关联】

用法：
    python scripts/denoise_stats.py --from 2026-04-01 --to 2026-04-26 --output report.md

输出：
    - 去重率、聚合减少率、噪声抑制率、关联准确率
    - 规则命中率/误报率排名
    - 降噪 P95 性能
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
from rich.console import Console
from rich.table import Table

DEDUP_TARGET = 0.60
AGGREGATION_TARGET = 0.40
NOISE_TARGET = 0.30
CORRELATION_TARGET = 0.70
P95_TARGET_MS = 500.0

_console = Console()


async def fetch_stats(
    dsn: str,
    from_ts: datetime,
    to_ts: datetime,
) -> dict[str, Any]:
    """从 normalized_alerts 表聚合降噪统计指标。"""
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=3)

    try:
        # 总告警数（时间范围内）
        total_row = await pool.fetchrow(
            """
            SELECT COUNT(*) as total,
                   COUNT(*) FILTER (WHERE action = 'suppressed') as suppressed,
                   COUNT(*) FILTER (WHERE action = 'auto_remediated') as auto_remediated,
                   COUNT(*) FILTER (WHERE action = 'queued') as queued,
                   COUNT(*) FILTER (WHERE action = 'escalated') as escalated
            FROM denoise_results
            WHERE created_at >= $1 AND created_at < $2
            """,
            from_ts,
            to_ts,
        )

        # 如果 denoise_results 表没有数据，从 normalized_alerts 反推
        total_alerts = total_row["total"]
        if total_alerts == 0:
            # 从 normalized_alerts 计数（该表在降噪前写入，action 在 denoise_results 记录）
            alert_row = await pool.fetchrow(
                """
                SELECT COUNT(*) as total FROM normalized_alerts
                WHERE timestamp >= $1 AND timestamp < $2
                """,
                from_ts,
                to_ts,
            )
            total_alerts = alert_row["total"]

        # 规则命中统计（从 rule_metrics 表）
        rule_rows = await pool.fetch(
            """
            SELECT rule_id, rule_name, hit_count, false_positive_count,
                   avg_confidence, date
            FROM rule_metrics
            WHERE date >= $1::date AND date < $2::date
            ORDER BY hit_count DESC
            LIMIT 20
            """,
            from_ts.date(),
            to_ts.date(),
        )

        # 安全事件统计（用于关联准确率）
        incident_rows = await pool.fetch(
            """
            SELECT COUNT(*) as total,
                   COUNT(*) FILTER (WHERE attack_chain IS NOT NULL
                                     AND jsonb_array_length(attack_chain) > 0) as with_chain
            FROM security_incidents
            WHERE created_at >= $1 AND created_at < $2
            """,
            from_ts,
            to_ts,
        )

        # 从 audit_logs 估算降噪决策分布（如果有）
        audit_row = await pool.fetchrow(
            """
            SELECT
                COUNT(*) FILTER (WHERE action_type = 'denoise_suppress') as suppress_count,
                COUNT(*) FILTER (WHERE action_type = 'denoise_dedup') as dedup_count,
                COUNT(*) FILTER (WHERE action_type = 'denoise_aggregate') as agg_count
            FROM audit_logs
            WHERE timestamp >= $1 AND timestamp < $2
              AND action_type LIKE 'denoise_%'
            """,
            from_ts,
            to_ts,
        )

        # P95 处理耗时（从 denoise_results processing_ms 字段）
        p95_row = await pool.fetchrow(
            """
            SELECT PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY processing_ms) as p95_ms
            FROM denoise_results
            WHERE created_at >= $1 AND created_at < $2
              AND processing_ms IS NOT NULL
            """,
            from_ts,
            to_ts,
        )

        return {
            "total_alerts": total_alerts,
            "suppressed": total_row["suppressed"] or 0,
            "auto_remediated": total_row["auto_remediated"] or 0,
            "queued": total_row["queued"] or 0,
            "escalated": total_row["escalated"] or 0,
            "rules": [dict(r) for r in rule_rows],
            "incidents_total": incident_rows[0]["total"] or 0,
            "incidents_with_chain": incident_rows[0]["with_chain"] or 0,
            "audit_suppress": audit_row["suppress_count"] or 0,
            "audit_dedup": audit_row["dedup_count"] or 0,
            "audit_agg": audit_row["agg_count"] or 0,
            "p95_ms": p95_row["p95_ms"] or 0.0,
        }
    finally:
        await pool.close()


def compute_metrics(data: dict[str, Any]) -> dict[str, Any]:
    """从原始数据计算各项降噪效果指标。"""
    total = data["total_alerts"] or 1

    # 抑制率（被抑制的告警 / 总告警）
    suppressed = data["suppressed"] or 0
    noise_suppression_rate = suppressed / total

    # 自动化处置率
    auto_rate = data["auto_remediated"] / total

    # 关联准确率（有攻击链的事件 / 总事件）
    inc_total = data["incidents_total"] or 1
    correlation_rate = data["incidents_with_chain"] / inc_total

    # 从 audit_logs 反推去重率和聚合减少率
    # denoise_dedup_count / (denoise_dedup_count + 总告警) 作为去重率近似
    dedup_total = data["audit_dedup"] + total
    dedup_rate = data["audit_dedup"] / dedup_total if dedup_total > 0 else 0.0

    agg_total = data["audit_agg"] + total
    aggregation_rate = data["audit_agg"] / agg_total if agg_total > 0 else 0.0

    return {
        "dedup_rate": dedup_rate,
        "aggregation_rate": aggregation_rate,
        "noise_suppression_rate": noise_suppression_rate,
        "auto_remediated_rate": auto_rate,
        "correlation_accuracy": correlation_rate,
        "p95_ms": data["p95_ms"],
        "total_alerts": total,
        "suppressed": suppressed,
        "queued": data["queued"],
        "escalated": data["escalated"],
        "auto_remediated": data["auto_remediated"],
    }


def render_markdown(
    metrics: dict[str, Any],
    rules: list[dict[str, Any]],
    from_ts: datetime,
    to_ts: datetime,
) -> str:
    """渲染为 Markdown 报告。"""
    lines = [
        f"# 降噪效果统计报告",
        f"",
        f"**统计周期**: {from_ts.date()} ~ {to_ts.date()}",
        f"**生成时间**: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"",
        f"## 降噪效果总览",
        f"",
        f"| 指标 | 数值 | 目标 | 状态 |",
        f"|---|---|---|---|",
    ]

    rows = [
        ("去重率", metrics["dedup_rate"], DEDUP_TARGET, "dedup"),
        ("聚合减少率", metrics["aggregation_rate"], AGGREGATION_TARGET, "aggregation"),
        ("噪声抑制率", metrics["noise_suppression_rate"], NOISE_TARGET, "noise"),
        ("关联准确率", metrics["correlation_accuracy"], CORRELATION_TARGET, "correlation"),
        ("降噪 P95", metrics["p95_ms"] / 1000.0, P95_TARGET_MS / 1000.0, "p95"),
    ]

    for name, value, target, key in rows:
        if key == "p95":
            status = "PASS" if value <= target else "FAIL"
            lines.append(f"| {name} | {value:.2f}s | <{target:.1f}s | {status} |")
        else:
            pct = value * 100
            tgt_pct = target * 100
            status = "PASS" if value >= target else "FAIL"
            lines.append(f"| {name} | {pct:.1f}% | >={tgt_pct:.0f}% | {status} |")

    lines.extend(
        [
            "",
            f"## 处置决策分布",
            f"",
            f"- 总告警量: **{metrics['total_alerts']}**",
            f"- 被抑制: **{metrics['suppressed']}** ({metrics['suppressed']/max(metrics['total_alerts'],1)*100:.1f}%)",
            f"- 进入审批队列: **{metrics['queued']}** ({metrics['queued']/max(metrics['total_alerts'],1)*100:.1f}%)",
            f"- 升级通知: **{metrics['escalated']}** ({metrics['escalated']/max(metrics['total_alerts'],1)*100:.1f}%)",
            f"- 自动处置: **{metrics['auto_remediated']}** ({metrics['auto_remediated']/max(metrics['total_alerts'],1)*100:.1f}%)",
            "",
            f"## 规则效果排名（Top 20）",
            f"",
            f"| 规则ID | 规则名 | 命中次数 | 抑制次数 | 误报率 |",
            f"|---|---|---|---|---|",
        ]
    )

    for r in rules[:20]:
        fp_rate = r.get("false_positive_count", 0) / max(r.get("hit_count", 1), 1)
        lines.append(
            f"| {r['rule_id']} | {r['rule_name']} | {r['hit_count']} | "
            f"{r.get('false_positive_count', 0)} | {fp_rate*100:.1f}% |"
        )

    lines.extend(
        [
            "",
            f"## 说明",
            f"",
            f"- **去重率**: 5分钟滑动时间窗内相同 dedupe_key 首次出现率",
            f"- **聚合减少率**: 15分钟时间窗内相同主机/用户+攻击阶段聚合率",
            f"- **噪声抑制率**: 命中噪声规则（高频/低置信度/已知误报）被抑制的比例",
            f"- **关联准确率**: 生成的安全事件中命中 MITRE ATT&CK 攻击链模式的比例",
            f"- **降噪 P95**: 单条告警完整流水线 P95 处理耗时",
            f"",
            f"生成命令: `python scripts/denoise_stats.py --from {from_ts.date()} --to {to_ts.date()}`",
        ]
    )

    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser(description="降噪效果统计脚本")
    parser.add_argument(
        "--from",
        dest="from_date",
        default=(datetime.utcnow() - timedelta(days=7)).strftime("%Y-%m-%d"),
        help="统计起始日期 (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--to",
        dest="to_date",
        default=datetime.utcnow().strftime("%Y-%m-%d"),
        help="统计结束日期 (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--dsn",
        dest="dsn",
        default=None,
        help="数据库 DSN（默认从 DATABASE_URL 环境变量读取）",
    )
    parser.add_argument(
        "--output",
        dest="output",
        default=None,
        help="输出文件路径（默认输出到 stdout）",
    )
    args = parser.parse_args()

    from_ts = datetime.strptime(args.from_date, "%Y-%m-%d")
    to_ts = datetime.strptime(args.to_date, "%Y-%m-%d") + timedelta(days=1)

    dsn = args.dsn or input("Database DSN: ").strip()
    if not dsn:
        import os

        dsn = os.environ.get("DATABASE_URL", "postgresql://soar:soar@localhost:5432/soar")

    _console.print(f"[cyan]抓取统计数据 {args.from_date} ~ {args.to_date}...[/cyan]")
    data = await fetch_stats(dsn, from_ts, to_ts)
    metrics = compute_metrics(data)

    md = render_markdown(metrics, data["rules"], from_ts, to_ts)

    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        _console.print(f"[green]报告已写入 {args.output}[/green]")
    else:
        print(md)

    # 打印 rich 表格到 stderr（可选）
    table = Table(title="降噪效果统计")
    table.add_column("指标")
    table.add_column("数值")
    table.add_column("目标")
    table.add_column("状态")

    for name, value, target, key in [
        ("去重率", f"{metrics['dedup_rate']*100:.1f}%", f">={DEDUP_TARGET*100:.0f}%",
         metrics["dedup_rate"] >= DEDUP_TARGET),
        ("聚合减少率", f"{metrics['aggregation_rate']*100:.1f}%", f">={AGGREGATION_TARGET*100:.0f}%",
         metrics["aggregation_rate"] >= AGGREGATION_TARGET),
        ("噪声抑制率", f"{metrics['noise_suppression_rate']*100:.1f}%", f">={NOISE_TARGET*100:.0f}%",
         metrics["noise_suppression_rate"] >= NOISE_TARGET),
        ("关联准确率", f"{metrics['correlation_accuracy']*100:.1f}%", f">={CORRELATION_TARGET*100:.0f}%",
         metrics["correlation_accuracy"] >= CORRELATION_TARGET),
        ("降噪 P95", f"{metrics['p95_ms']:.2f}ms", f"<{P95_TARGET_MS:.0f}ms",
         metrics["p95_ms"] <= P95_TARGET_MS),
    ]:
        status = "[green]PASS[/green]" if key else "[red]FAIL[/red]"
        table.add_row(name, value, target, status)

    _console.print(table)

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
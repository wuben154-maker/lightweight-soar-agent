"""规则加载器 —— 支持 YAML 导入/导出与热更新。

【降噪Agent·降噪与事件关联】

特性：
    - mtime 检测变更，自动热更新
    - 热更新指标暴露（reload_count, last_reload_ts, reload_duration_ms）
    - 连续失败 ≥3 次自动禁用规则并写 audit_logs
    - 强制重载 API：POST /api/v1/denoise/rules/reload
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.denoise._compat import get_logger
from app.denoise.rules.aggregation import AggregationRule
from app.denoise.rules.base import BaseRule
from app.denoise.rules.dedup import DeduplicationRule
from app.denoise.rules.noise import NoiseSuppressionRule
from app.denoise.rules.severity_recalc import SeverityRecalcRule
from app.denoise.rules.whitelist import WhitelistRule

_RULE_TYPES: dict[str, type[BaseRule]] = {
    "whitelist": WhitelistRule,
    "dedup": DeduplicationRule,
    "aggregation": AggregationRule,
    "noise": NoiseSuppressionRule,
    "severity_recalc": SeverityRecalcRule,
}

# 热更新指标（模块级单例）
_reload_metrics: dict[str, Any] = {
    "reload_count": 0,
    "reload_success_count": 0,
    "reload_failure_count": 0,
    "last_reload_at": None,
    "last_reload_duration_ms": 0.0,
    "last_error": None,
    "consecutive_failures": 0,
}


def get_reload_metrics() -> dict[str, Any]:
    """返回热更新指标快照（供 /metrics API 使用）。"""
    return dict(_reload_metrics)


def reset_reload_metrics() -> None:
    """重置热更新指标（仅测试用）。"""
    _reload_metrics.update(
        reload_count=0,
        reload_success_count=0,
        reload_failure_count=0,
        last_reload_at=None,
        last_reload_duration_ms=0.0,
        last_error=None,
        consecutive_failures=0,
    )


@dataclass
class LoadedRuleSet:
    """规则集加载快照。"""

    version: int = 1
    rules: list[BaseRule] = field(default_factory=list)
    source_path: Path | None = None
    mtime: float = 0.0

    def by_type(self, rule_type: str) -> list[BaseRule]:
        """按类型筛选规则。"""
        return [r for r in self.rules if r.rule_type == rule_type and r.enabled]


class RuleLoadError(Exception):
    """规则加载失败的异常。"""


class RuleLoader:
    """从 YAML 文件加载规则集，支持热更新与导出。

    热更新监控：
        - 每次 reload 记录 reload_count / success / failure / duration
        - 连续失败 ≥3 次，写入 audit_logs 并触发告警
        - 指标通过 get_reload_metrics() 导出
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._snapshot: LoadedRuleSet | None = None
        self._logger = get_logger("denoise.rule_loader")
        self._enabled = True  # 连续失败 ≥3 次后禁用

    def load(self, force: bool = False) -> LoadedRuleSet:
        """加载规则。若文件 mtime 未变化且 force=False，直接返回缓存。"""
        if not self.path.exists():
            raise FileNotFoundError(f"规则文件不存在: {self.path}")

        start = time.perf_counter()
        mtime = os.path.getmtime(self.path)

        if not force and self._snapshot is not None and self._snapshot.mtime == mtime:
            return self._snapshot

        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}

            rules = self._parse(data)
            snapshot = LoadedRuleSet(
                version=int(data.get("version", 1)),
                rules=rules,
                source_path=self.path,
                mtime=mtime,
            )
            self._snapshot = snapshot

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            _reload_metrics["reload_count"] += 1
            _reload_metrics["reload_success_count"] += 1
            _reload_metrics["last_reload_at"] = _now_iso()
            _reload_metrics["last_reload_duration_ms"] = elapsed_ms
            _reload_metrics["consecutive_failures"] = 0
            _reload_metrics["last_error"] = None

            self._logger.info(
                "rule_loader.loaded path=%s version=%d rules=%d duration_ms=%.2f",
                self.path,
                snapshot.version,
                len(rules),
                elapsed_ms,
            )
            return snapshot

        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            _reload_metrics["reload_count"] += 1
            _reload_metrics["reload_failure_count"] += 1
            _reload_metrics["last_reload_at"] = _now_iso()
            _reload_metrics["last_reload_duration_ms"] = elapsed_ms
            _reload_metrics["consecutive_failures"] += 1
            _reload_metrics["last_error"] = str(exc)

            self._logger.error(
                "rule_loader.load.failed path=%s error=%s consecutive=%d",
                self.path,
                exc,
                _reload_metrics["consecutive_failures"],
            )

            # 连续失败 ≥3 次，禁用热更新并写审计日志
            if _reload_metrics["consecutive_failures"] >= 3:
                self._enabled = False
                self._log_audit_failure(exc)
                self._logger.error(
                    "rule_loader.disabled consecutive_failures=%d",
                    _reload_metrics["consecutive_failures"],
                )

            raise RuleLoadError(f"规则加载失败: {exc}") from exc

    def _log_audit_failure(self, exc: Exception) -> None:
        """写规则加载失败到 audit_logs（异步，不阻塞）。"""
        try:
            import asyncio
            from core.db import get_sessionmaker

            async def _write() -> None:
                maker = get_sessionmaker()
                async with maker() as session:
                    from core.schemas import AuditLogORM
                    from datetime import datetime, timezone
                    from uuid import uuid4
                    entry = AuditLogORM(
                        id=uuid4(),
                        action_type="rule_reload_failure",
                        requester="system",
                        execution_result="failure",
                        detail={
                            "rule_file": str(self.path),
                            "error": str(exc),
                            "consecutive_failures": _reload_metrics["consecutive_failures"],
                        },
                        timestamp=datetime.now(timezone.utc),
                    )
                    session.add(entry)
                    await session.commit()

            loop = asyncio.get_event_loop()
            loop.create_task(_write())
        except Exception:
            pass  # 审计失败不阻塞主流程

    @property
    def is_enabled(self) -> bool:
        """热更新是否启用（连续失败 ≥3 次后禁用）。"""
        return self._enabled

    def reload_if_changed(self) -> tuple[bool, LoadedRuleSet]:
        """若文件 mtime 变化则重新加载。返回 (是否热更新, 快照)。"""
        if not self._enabled:
            return False, self._snapshot or LoadedRuleSet()
        if not self.path.exists():
            return False, self._snapshot or LoadedRuleSet()
        mtime = os.path.getmtime(self.path)
        if self._snapshot is None or self._snapshot.mtime != mtime:
            return True, self.load(force=True)
        return False, self._snapshot

    def force_reload(self) -> LoadedRuleSet:
        """强制重新加载（供 API 调用）。"""
        return self.load(force=True)

    @staticmethod
    def _parse(data: dict[str, Any]) -> list[BaseRule]:
        """把 YAML 文档解析为规则对象列表。"""
        rules: list[BaseRule] = []
        seen_ids: set[str] = set()
        for item in data.get("rules", []):
            rtype = item.get("type")
            if rtype not in _RULE_TYPES:
                raise ValueError(f"未知规则类型: {rtype} (rule_id={item.get('id')})")
            rule_id = str(item.get("id", ""))
            if rule_id in seen_ids:
                raise ValueError(f"重复的 rule_id: {rule_id}")
            seen_ids.add(rule_id)

            cls = _RULE_TYPES[rtype]
            rules.append(
                cls(
                    rule_id=rule_id,
                    name=str(item.get("name", rule_id)),
                    enabled=bool(item.get("enabled", True)),
                    confidence=float(item.get("confidence", 1.0)),
                    params=item.get("params") or {},
                )
            )
        return rules

    @staticmethod
    def export(ruleset: LoadedRuleSet, dst: str | Path) -> Path:
        """把 LoadedRuleSet 导出为 YAML 文件。"""
        dst_path = Path(dst)
        payload: dict[str, Any] = {
            "version": ruleset.version,
            "rules": [
                {
                    "id": r.rule_id,
                    "name": r.name,
                    "type": r.rule_type,
                    "enabled": r.enabled,
                    "confidence": r.confidence,
                    "params": r.params,
                }
                for r in ruleset.rules
            ],
        }
        with dst_path.open("w", encoding="utf-8") as fh:
            yaml.safe_dump(payload, fh, allow_unicode=True, sort_keys=False)
        return dst_path


def _now_iso() -> str:
    """返回当前 UTC 时间 ISO 字符串。"""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
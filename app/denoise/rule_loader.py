"""规则加载器 —— 支持 YAML 导入/导出与热更新。

【降噪Agent·降噪与事件关联】
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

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


@dataclass
class LoadedRuleSet:
    """规则集加载快照。"""

    version: int = 1
    rules: list[BaseRule] = field(default_factory=list)
    source_path: Optional[Path] = None
    mtime: float = 0.0

    def by_type(self, rule_type: str) -> list[BaseRule]:
        """按类型筛选规则。"""
        return [r for r in self.rules if r.rule_type == rule_type and r.enabled]


class RuleLoader:
    """从 YAML 文件加载规则集，支持热更新与导出。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._snapshot: Optional[LoadedRuleSet] = None
        self._logger = get_logger("denoise.rule_loader")

    def load(self, force: bool = False) -> LoadedRuleSet:
        """加载规则。若文件 mtime 未变化且 force=False，直接返回缓存。"""
        if not self.path.exists():
            raise FileNotFoundError(f"规则文件不存在: {self.path}")
        mtime = os.path.getmtime(self.path)

        if (
            not force
            and self._snapshot is not None
            and self._snapshot.mtime == mtime
        ):
            return self._snapshot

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
        self._logger.info(
            "rule_loader.loaded path=%s version=%d rules=%d",
            self.path,
            snapshot.version,
            len(rules),
        )
        return snapshot

    def reload_if_changed(self) -> tuple[bool, LoadedRuleSet]:
        """若文件 mtime 变化则重新加载。返回 (是否热更新, 快照)。"""
        if not self.path.exists():
            return False, self._snapshot or LoadedRuleSet()
        mtime = os.path.getmtime(self.path)
        if self._snapshot is None or self._snapshot.mtime != mtime:
            return True, self.load(force=True)
        return False, self._snapshot

    @staticmethod
    def _parse(data: dict[str, Any]) -> list[BaseRule]:
        """把 YAML 文档解析为规则对象列表。"""
        rules: list[BaseRule] = []
        for item in data.get("rules", []):
            rtype = item.get("type")
            if rtype not in _RULE_TYPES:
                raise ValueError(f"未知规则类型: {rtype} (rule_id={item.get('id')})")
            cls = _RULE_TYPES[rtype]
            rules.append(
                cls(
                    rule_id=str(item["id"]),
                    name=str(item.get("name", item["id"])),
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

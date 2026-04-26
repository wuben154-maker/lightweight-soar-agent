"""BaseAdapter: vendor-specific pre-parser.

An adapter translates a vendor's raw alert dict (e.g. Microsoft Defender
for Endpoint's ``alertId``/``machineId``) into the vendor-neutral shape
expected by the standard parsers. Adapters are strictly key-renaming
plus lightweight value massaging — they never raise, and always log
unmapped fields so that coverage gaps are visible.

YAML 配置支持：
    BaseAdapter.load_from_yaml(yaml_path)  # 加载 deploy/field_mapping.yaml
    BaseAdapter.apply_mapping(vendor, field_map)  # 动态更新 FIELD_MAP
"""

from __future__ import annotations

import abc
import os
from typing import Any, ClassVar

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]


# Registry of YAML-loaded field maps: vendor -> {source: target}
_YAML_FIELD_MAPS: dict[str, dict[str, str]] = {}

# Registry of vendor -> device_type from YAML
_YAML_DEVICE_TYPES: dict[str, str] = {}


class BaseAdapter(abc.ABC):
    """Abstract vendor adapter."""

    #: Human-readable vendor name. Also stamped onto the adapted payload
    #: so the standard parser can populate ``NormalizedAlert.vendor``.
    vendor: ClassVar[str] = "unknown"

    #: Target device_type tag injected into the adapted dict.
    device_type: ClassVar[str] = "unknown"

    #: ``{source_field: target_field}`` rename mapping.
    #: Merged from _YAML_FIELD_MAPS at class construction if YAML loaded.
    FIELD_MAP: ClassVar[dict[str, str]] = {}

    def __init__(self) -> None:
        self._last_unmapped: list[str] = []
        # Per-instance field map: class default merged with YAML override
        _fm = _YAML_FIELD_MAPS.get(self.vendor, None)
        if _fm is not None:
            # YAML overrides class default
            self._field_map: dict[str, str] = {**self.FIELD_MAP, **_fm}
        else:
            self._field_map = dict(self.FIELD_MAP)

    @abc.abstractmethod
    def can_handle(self, raw: dict[str, Any]) -> bool:
        """Return True if ``raw`` looks like this vendor's alert shape."""

    def adapt(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Translate ``raw`` into a vendor-neutral dict.

        Subclasses can override to add value-level transforms — they
        should call ``super().adapt(raw)`` first and then patch the
        returned dict.
        """
        if not isinstance(raw, dict):
            self._last_unmapped = []
            return {"vendor": self.vendor, "device_type": self.device_type}

        out: dict[str, Any] = {"vendor": self.vendor, "device_type": self.device_type}
        unmapped: list[str] = []
        for key, value in raw.items():
            target = self._field_map.get(key)
            if target:
                out[target] = value
            else:
                unmapped.append(key)
        self._last_unmapped = unmapped
        return out

    def get_unmapped_fields(self) -> list[str]:
        """Source-side keys from the last ``adapt()`` call that had no mapping."""
        return list(self._last_unmapped)

    def mapping_coverage(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Return a per-call mapping coverage report (used by the debug API)."""
        if not isinstance(raw, dict):
            return {"total": 0, "mapped": 0, "unmapped": [], "ratio": 1.0}
        total = len(raw)
        mapped = sum(1 for k in raw if k in self._field_map)
        return {
            "total": total,
            "mapped": mapped,
            "unmapped": [k for k in raw if k not in self._field_map],
            "ratio": (mapped / total) if total else 1.0,
        }

    @classmethod
    def load_from_yaml(cls, yaml_path: str | None = None) -> None:
        """Load FIELD_MAP overrides from a YAML config file.

        Environment variable ``SOAR_FIELD_MAPPING_PATH`` is checked first.
        Silently skips if file does not exist or yaml library not installed.
        """
        path = yaml_path or os.environ.get("SOAR_FIELD_MAPPING_PATH")
        if not path:
            return
        if yaml is None:
            return
        if not os.path.isfile(path):
            return
        with open(path, encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}
        adapters_cfg = config.get("adapters", {})
        for vendor_key, cfg in adapters_cfg.items():
            fm = cfg.get("field_map", {})
            if fm:
                _YAML_FIELD_MAPS[vendor_key] = fm
            device_type = cfg.get("device_type")
            if device_type:
                _YAML_DEVICE_TYPES[vendor_key] = device_type

    @classmethod
    def reset_yaml_mappings(cls) -> None:
        """Clear all YAML-loaded mappings (used in tests)."""
        _YAML_FIELD_MAPS.clear()
        _YAML_DEVICE_TYPES.clear()


class PassThroughAdapter(BaseAdapter):
    """Adapter used when the payload is already in canonical form."""

    vendor = "generic"
    device_type = "unknown"

    def can_handle(self, raw: dict[str, Any]) -> bool:
        return isinstance(raw, dict)

    def adapt(self, raw: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, dict):
            self._last_unmapped = []
            return {"vendor": self.vendor, "device_type": self.device_type}
        self._last_unmapped = []
        out = dict(raw)
        out.setdefault("vendor", raw.get("vendor") or self.vendor)
        out.setdefault("device_type", raw.get("device_type") or self.device_type)
        return out

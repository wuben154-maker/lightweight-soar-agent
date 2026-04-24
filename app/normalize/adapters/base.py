"""BaseAdapter: vendor-specific pre-parser.

An adapter translates a vendor's raw alert dict (e.g. Microsoft Defender
for Endpoint's ``alertId``/``machineId``) into the vendor-neutral shape
expected by the standard parsers. Adapters are strictly key-renaming
plus lightweight value massaging — they never raise, and always log
unmapped fields so that coverage gaps are visible.
"""
from __future__ import annotations

import abc
from typing import Any, ClassVar, Optional


class BaseAdapter(abc.ABC):
    """Abstract vendor adapter."""

    #: Human-readable vendor name. Also stamped onto the adapted payload
    #: so the standard parser can populate ``NormalizedAlert.vendor``.
    vendor: ClassVar[str] = "unknown"

    #: Target device_type tag injected into the adapted dict.
    device_type: ClassVar[str] = "unknown"

    #: ``{source_field: target_field}`` rename mapping.
    FIELD_MAP: ClassVar[dict[str, str]] = {}

    def __init__(self) -> None:
        self._last_unmapped: list[str] = []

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
            target = self.FIELD_MAP.get(key)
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
        mapped = sum(1 for k in raw if k in self.FIELD_MAP)
        return {
            "total": total,
            "mapped": mapped,
            "unmapped": [k for k in raw if k not in self.FIELD_MAP],
            "ratio": (mapped / total) if total else 1.0,
        }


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

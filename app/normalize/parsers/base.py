"""BaseParser: contract every standard parser must follow.

A parser consumes an already-adapted ``dict`` (vendor-neutral shape) and
returns a :class:`NormalizedAlert`. Parsers are responsible for:

* mapping the dict's fields onto the canonical schema,
* validating / coercing enum fields,
* marking the result with ``normalization_failed=True`` when the input
  is unsalvageable — but **never** raising.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass
from typing import Any, Optional

from app.normalize.field_mapper import NormalizedAlert


@dataclass
class ParseResult:
    alert: NormalizedAlert
    errors: list[str]

    @property
    def ok(self) -> bool:
        return not self.alert.normalization_failed


class BaseParser(abc.ABC):
    """Abstract standard parser."""

    device_type: str = "unknown"

    @abc.abstractmethod
    def can_parse(self, payload: dict[str, Any]) -> bool:
        """Return True if this parser recognizes ``payload``."""

    @abc.abstractmethod
    def parse(
        self,
        payload: dict[str, Any],
        *,
        source: str,
        raw_payload: Optional[dict[str, Any]] = None,
    ) -> ParseResult:
        """Parse ``payload`` into a :class:`NormalizedAlert`.

        Implementations MUST NOT raise; on failure return a
        ``NormalizedAlert`` with ``normalization_failed=True`` and a
        populated ``normalization_errors`` list.
        """

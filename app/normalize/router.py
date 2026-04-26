"""Debug / introspection API for the normalizer.

* ``POST /api/v1/normalize/debug`` - normalize an arbitrary payload and
  return the canonical alert plus field-mapping coverage report. Useful
  for operators building a new adapter.
* ``GET  /api/v1/normalize/parsers`` - list registered parsers.
* ``GET  /api/v1/normalize/adapters`` - list registered adapters.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query

from app.normalize.field_mapper import check_completeness
from app.normalize.service import NormalizeService, get_normalize_service

router = APIRouter(prefix="/api/v1/normalize", tags=["normalize"])


@router.post("/debug")
async def debug_normalize(
    payload: dict[str, Any] = Body(..., description="Raw alert payload."),
    source: str = Query("debug", description="Logical source name."),
    service: NormalizeService = Depends(get_normalize_service),
) -> dict[str, Any]:
    """Normalize ``payload`` and return the full mapping report."""
    adapter = service.select_adapter(payload)
    coverage = adapter.mapping_coverage(payload)
    result = service.normalize(payload, source=source)
    completeness = check_completeness(result.alert)
    return {
        "adapter": {
            "vendor": adapter.vendor,
            "device_type": adapter.device_type,
            "coverage": coverage,
            "unmapped_fields": adapter.get_unmapped_fields(),
        },
        "alert": result.alert.model_dump(mode="json"),
        "errors": result.errors,
        "completeness": completeness,
    }


@router.get("/parsers")
async def list_parsers(
    service: NormalizeService = Depends(get_normalize_service),
) -> list[dict[str, Any]]:
    return [{"device_type": p.device_type, "class": type(p).__name__} for p in service._parsers]


@router.get("/adapters")
async def list_adapters(
    service: NormalizeService = Depends(get_normalize_service),
) -> list[dict[str, Any]]:
    items = [
        {"vendor": a.vendor, "device_type": a.device_type, "class": type(a).__name__}
        for a in service._adapters
    ]
    items.append(
        {
            "vendor": service._fallback.vendor,
            "device_type": service._fallback.device_type,
            "class": type(service._fallback).__name__,
            "fallback": True,
        }
    )
    return items

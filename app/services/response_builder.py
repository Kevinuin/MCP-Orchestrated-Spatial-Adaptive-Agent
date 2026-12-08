"""Turn the final agent state into the structured API payload (F5).

Pure functions only: no FastAPI, no database, no clock. That keeps the mapping
testable and stops the API layer from re-deriving facts the graph already knows.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from app.schemas.chat import (
    EvidenceOut,
    ReflectionOut,
    SpatialFactOut,
    SpatialResultOut,
    ToolTraceOut,
)

MAX_EVIDENCES = 5
MAX_SPATIAL_ROWS = 20
POLICY_TOOL = "search_urban_policy"
SPATIAL_TOOL = "query_spatial_metrics"

_EVIDENCE_FIELDS = set(EvidenceOut.model_fields)
_SPATIAL_FIELDS = set(SpatialFactOut.model_fields)


def build_structured_payload(state: Mapping[str, Any]) -> dict[str, Any]:
    """Return the additive ChatResponse fields extracted from ``state``."""
    results = list(state.get("tool_results") or [])
    evidences = _policy_evidences(results)
    spatial = _spatial_result(results)
    return {
        "capabilities": list(state.get("required_capabilities") or []),
        "capability_rationale": str(state.get("capability_rationale") or ""),
        "evidences": evidences,
        "spatial": spatial,
        "reflection": _reflection(state),
        "tools": [tool_trace(result) for result in results],
        "degraded": any(bool(getattr(result, "degraded", False)) for result in results),
        "index_version": _index_version(results),
    }


def _last_success(results: list[Any], tool_name: str) -> Any | None:
    for result in reversed(results):
        if result.name == tool_name and result.success and result.output:
            return result
    return None


def _policy_evidences(results: list[Any]) -> list[EvidenceOut]:
    result = _last_success(results, POLICY_TOOL)
    if result is None:
        return []
    items = (result.output or {}).get("evidences") or []
    evidences: list[EvidenceOut] = []
    for item in items[:MAX_EVIDENCES]:
        if not isinstance(item, dict):
            continue
        payload = {key: item[key] for key in _EVIDENCE_FIELDS if key in item}
        try:
            evidences.append(EvidenceOut.model_validate(payload))
        except ValueError:
            continue  # a malformed item must not break the whole answer
    return evidences


def _spatial_result(results: list[Any]) -> SpatialResultOut | None:
    result = _last_success(results, SPATIAL_TOOL)
    if result is None:
        return None
    output = result.output or {}
    rows: list[SpatialFactOut] = []
    for item in (output.get("rows") or [])[:MAX_SPATIAL_ROWS]:
        if not isinstance(item, dict):
            continue
        payload = {key: item[key] for key in _SPATIAL_FIELDS if key in item}
        try:
            rows.append(SpatialFactOut.model_validate(payload))
        except ValueError:
            continue
    if not rows and not output.get("dataset_version"):
        return None
    as_of = rows[0].as_of if rows else None
    raw_as_of = output.get("as_of")
    if isinstance(raw_as_of, str):
        try:
            as_of = date.fromisoformat(raw_as_of)
        except ValueError:
            pass
    if as_of is None:
        return None
    return SpatialResultOut(
        rows=rows,
        matched_count=int(output.get("matched_count") or len(rows)),
        returned_count=len(rows),
        truncated=bool(output.get("truncated")) or len(output.get("rows") or []) > MAX_SPATIAL_ROWS,
        dataset_version=str(output.get("dataset_version") or ""),
        as_of=as_of,
    )


def _reflection(state: Mapping[str, Any]) -> ReflectionOut | None:
    verdict = state.get("reflection")
    if verdict is None:
        return None
    return ReflectionOut(
        status=verdict.status.value,
        action=verdict.action.value,
        reasons=list(verdict.reasons),
        missing_aspects=list(verdict.missing_aspects),
        attempt=verdict.attempt,
    )


def tool_trace(result: Any) -> ToolTraceOut:
    return ToolTraceOut(
        name=result.name,
        success=bool(result.success),
        error=result.error,
        summary=_summary(result),
        degraded=bool(getattr(result, "degraded", False)),
    )


def _summary(result: Any) -> str:
    if not result.success:
        return (result.error or "failed").split(":", 1)[0]
    output = result.output or {}
    if result.name == POLICY_TOOL:
        return f"{len(output.get('evidences') or [])} 条证据"
    if result.name == SPATIAL_TOOL:
        return f"{int(output.get('matched_count') or len(output.get('rows') or []))} 个地块"
    return "ok"


def _index_version(results: list[Any]) -> str | None:
    result = _last_success(results, POLICY_TOOL)
    if result is None:
        return None
    version = (result.output or {}).get("index_version")
    return str(version) if version else None

"""Response builder tests (F5 T1)."""

from __future__ import annotations

from app.core.enums import ToolRisk
from app.schemas.agent import ReflectionAction, ReflectionStatus, ReflectionVerdict, ToolResult
from app.services.response_builder import MAX_SPATIAL_ROWS, build_structured_payload


def _policy(evidences: list[dict], *, success: bool = True, degraded: bool = False) -> ToolResult:
    return ToolResult(
        name="search_urban_policy",
        success=success,
        output={"evidences": evidences, "total": len(evidences), "index_version": "policy-abc"},
        error=None if success else "POLICY_INDEX_UNAVAILABLE: missing",
        risk=ToolRisk.READ,
        degraded=degraded,
    )


def _spatial(rows: list[dict], *, matched: int | None = None) -> ToolResult:
    return ToolResult(
        name="query_spatial_metrics",
        success=True,
        output={
            "rows": rows,
            "matched_count": matched if matched is not None else len(rows),
            "returned_count": len(rows),
            "truncated": False,
            "dataset_version": "2026.01",
            "as_of": "2026-06-30",
        },
        risk=ToolRisk.READ,
    )


def _evidence(index: int = 0) -> dict:
    return {
        "policy_id": "green",
        "chunk_id": f"green_{index:02d}",
        "doc_title": "绿地政策",
        "section": "第三条 补建义务",
        "page": None,
        "excerpt": "应承担补建义务",
        "score": 5.0,
        "score_kind": "bm25",
    }


def _fact(index: int = 1) -> dict:
    return {
        "plot_id": f"PLOT-{index:04d}",
        "district": "杨浦区",
        "area_m2": 10000.0,
        "green_ratio": 0.24,
        "far": 2.4,
        "land_use": "R2",
        "as_of": "2026-06-30",
        "dataset_version": "2026.01",
    }


def test_policy_payload() -> None:
    state = {
        "required_capabilities": ["policy_search"],
        "capability_rationale": "policy_only",
        "tool_results": [_policy([_evidence(1), _evidence(2)])],
    }
    payload = build_structured_payload(state)
    assert payload["capabilities"] == ["policy_search"]
    assert len(payload["evidences"]) == 2
    assert payload["evidences"][0].doc_title == "绿地政策"
    assert payload["spatial"] is None
    assert payload["tools"][0].summary == "2 条证据"
    assert payload["index_version"] == "policy-abc"
    assert payload["degraded"] is False


def test_spatial_payload_is_capped_and_flags_truncation() -> None:
    rows = [_fact(index) for index in range(1, 26)]
    state = {"tool_results": [_spatial(rows, matched=37)]}
    payload = build_structured_payload(state)

    spatial = payload["spatial"]
    assert spatial is not None
    assert len(spatial.rows) == MAX_SPATIAL_ROWS
    assert spatial.returned_count == MAX_SPATIAL_ROWS
    assert spatial.matched_count == 37
    assert spatial.truncated is True
    assert spatial.dataset_version == "2026.01"
    assert payload["tools"][0].summary == "37 个地块"


def test_refusal_payload_maps_reflection() -> None:
    verdict = ReflectionVerdict(
        status=ReflectionStatus.UNSUPPORTED,
        action=ReflectionAction.REFUSE,
        reasons=["policy_search"],
        missing_aspects=["比例"],
        attempt=2,
    )
    state = {"tool_results": [_policy([_evidence()])], "reflection": verdict, "refused": True}
    payload = build_structured_payload(state)

    assert payload["reflection"] is not None
    assert payload["reflection"].status == "unsupported"
    assert payload["reflection"].missing_aspects == ["比例"]
    assert payload["reflection"].attempt == 2


def test_failed_tool_trace_uses_error_code() -> None:
    state = {"tool_results": [_policy([], success=False)]}
    payload = build_structured_payload(state)
    trace = payload["tools"][0]
    assert trace.success is False
    assert trace.summary == "POLICY_INDEX_UNAVAILABLE"
    assert payload["evidences"] == []


def test_degraded_is_aggregated() -> None:
    state = {"tool_results": [_policy([_evidence()], degraded=True)]}
    assert build_structured_payload(state)["degraded"] is True


def test_empty_state_has_safe_defaults() -> None:
    payload = build_structured_payload({})
    assert payload["evidences"] == []
    assert payload["spatial"] is None
    assert payload["reflection"] is None
    assert payload["degraded"] is False
    assert payload["index_version"] is None

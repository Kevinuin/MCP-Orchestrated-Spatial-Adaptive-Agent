"""Reflector tests (F4 T5): three causes, actions and bounded termination."""

from __future__ import annotations

from app.agents.nodes.reflect import (
    POLICY_TOOL,
    SPATIAL_TOOL,
    evaluate,
    reflect_node,
)
from app.core.enums import ToolRisk
from app.schemas.agent import (
    AgentPlan,
    PlanStep,
    ReflectionAction,
    ReflectionStatus,
    ToolResult,
)


def _policy(
    evidences: list[dict] | None = None, *, success: bool = True, error: str | None = None
) -> ToolResult:
    return ToolResult(
        name=POLICY_TOOL,
        success=success,
        output={
            "evidences": evidences or [],
            "total": len(evidences or []),
            "index_version": "policy-x",
        },
        error=error,
        risk=ToolRisk.READ,
    )


def _metrics(
    rows: list[dict] | None = None, *, success: bool = True, error: str | None = None
) -> ToolResult:
    return ToolResult(
        name=SPATIAL_TOOL,
        success=success,
        output={"rows": rows or [], "matched_count": len(rows or []), "dataset_version": "2026.01"},
        error=error,
        risk=ToolRisk.READ,
    )


def _evidence(text: str = "土地使用权人应当承担补建义务", score: float = 5.0) -> dict:
    return {
        "policy_id": "green",
        "chunk_id": "green_01",
        "doc_title": "绿地政策",
        "section": "第三条",
        "excerpt": text,
        "score": score,
        "score_kind": "bm25",
    }


def test_no_tools_means_sufficient() -> None:
    verdict = evaluate("你好", [], [], attempt=0)
    assert verdict.status is ReflectionStatus.SUFFICIENT
    assert verdict.action is ReflectionAction.CONTINUE


def test_good_policy_evidence_is_sufficient() -> None:
    verdict = evaluate("补建义务是什么", ["policy_search"], [_policy([_evidence()])], attempt=0)
    assert verdict.status is ReflectionStatus.SUFFICIENT
    assert verdict.action is ReflectionAction.CONTINUE


def test_missing_aspect_is_unsupported() -> None:
    verdict = evaluate(
        "补建比例是多少",
        ["policy_search"],
        [_policy([_evidence("补建面积 = (规定下限 - 实际绿地率) × 用地面积")])],
        attempt=0,
    )
    assert verdict.status is ReflectionStatus.UNSUPPORTED
    assert verdict.action is ReflectionAction.RETRY
    assert "比例" in verdict.missing_aspects


def test_empty_with_district_anchor_is_insufficient_not_out_of_scope() -> None:
    verdict = evaluate("杨浦区绿地率要求", ["policy_search"], [_policy([])], attempt=2)
    assert verdict.status is ReflectionStatus.EMPTY
    assert verdict.action is ReflectionAction.REFUSE


def test_weak_policy_without_anchor_is_out_of_scope() -> None:
    verdict = evaluate(
        "充电桩补贴有哪些规定",
        ["policy_search"],
        [_policy([_evidence("无关内容", score=0.2)])],
        attempt=2,
    )
    assert verdict.status is ReflectionStatus.OUT_OF_SCOPE
    assert verdict.action is ReflectionAction.REFUSE


def test_metrics_empty_with_plot_id_is_insufficient() -> None:
    verdict = evaluate("PLOT-9999 的绿地率", ["spatial_metrics"], [_metrics([])], attempt=2)
    assert verdict.status is ReflectionStatus.EMPTY
    assert verdict.action is ReflectionAction.REFUSE


def test_tool_failure_retries_once_then_reports_unavailable() -> None:
    failed = _policy([], success=False, error="SPATIAL_DATA_UNAVAILABLE: db missing")

    first = evaluate("杨浦区绿地率", ["policy_search"], [failed], attempt=0)
    assert first.status is ReflectionStatus.TOOL_UNAVAILABLE
    assert first.action is ReflectionAction.RETRY

    second = evaluate("杨浦区绿地率", ["policy_search"], [failed], attempt=1)
    assert second.action is ReflectionAction.REFUSE
    assert "SPATIAL_DATA_UNAVAILABLE" in second.reasons[0]


def test_missing_capability_triggers_replan() -> None:
    verdict = evaluate(
        "哪些地块要承担什么补建义务",
        ["spatial_metrics", "policy_search"],
        [_metrics([{"plot_id": "PLOT-0002"}])],
        attempt=0,
    )
    assert verdict.action is ReflectionAction.REPLAN
    assert any(reason.startswith("missing_capability:") for reason in verdict.reasons)


def _state(
    rounds: int, results: list[ToolResult], question: str = "杨浦区绿地率要求", top_k: int = 5
) -> dict:
    return {
        "user_query": question,
        "required_capabilities": ["policy_search"],
        "tool_results": results,
        "reflection_rounds": rounds,
        "step_count": 1,
        "plan": AgentPlan(
            steps=[
                PlanStep(
                    step_id=1,
                    goal="政策",
                    tool_name=POLICY_TOOL,
                    arguments={"query": "绿地率", "top_k": top_k},
                )
            ],
            rationale="test",
        ),
    }


def test_node_relaxes_then_stops_after_two_rounds() -> None:
    first = reflect_node(_state(0, [_policy([])]))  # type: ignore[arg-type]
    assert first["reflection"].action is ReflectionAction.RETRY
    assert first["plan"].steps[0].arguments["top_k"] == 10
    assert first["reflection_rounds"] == 1

    second = reflect_node(_state(1, [_policy([])], top_k=10))  # type: ignore[arg-type]
    assert second["reflection"].action is ReflectionAction.RETRY
    assert second["plan"].steps[0].arguments["top_k"] == 20
    assert second["reflection_rounds"] == 2

    third = reflect_node(_state(2, [_policy([])], top_k=20))  # type: ignore[arg-type]
    assert third["reflection"].action is ReflectionAction.REFUSE
    assert third["refused"] is True
    assert third["error"] == "EVIDENCE_INSUFFICIENT"


def test_node_refuses_when_plan_cannot_change() -> None:
    state = _state(0, [_policy([])])
    state["plan"].steps[0].arguments.update({"top_k": 20, "filters": {}})  # type: ignore[index]
    result = reflect_node(state)  # type: ignore[arg-type]
    assert result["reflection"].action is ReflectionAction.REFUSE


def test_node_keeps_citations_for_unsupported() -> None:
    state = _state(
        2,
        [_policy([_evidence("补建面积公式")])],
        question="补建比例是多少",
    )
    state["citations"] = [{"document_id": "green", "title": "绿地政策", "chunk_id": "green_01"}]
    result = reflect_node(state)  # type: ignore[arg-type]
    assert result["error"] == "EVIDENCE_UNSUPPORTED"
    assert result["citations"] == state["citations"]

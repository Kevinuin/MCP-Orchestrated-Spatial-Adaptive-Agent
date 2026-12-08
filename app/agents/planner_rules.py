"""Deterministic planner used when no LLM is configured (F4).

Given the detected capabilities and extracted signals, produce the same
``AgentPlan`` shape the LLM planner produces, so downstream nodes never need to
know which planner ran. Arguments are built through the shared contract models,
which means an invalid plan fails here instead of at the MCP server.
"""

from __future__ import annotations

from app.agents.capabilities import Capability, Signals
from app.schemas.agent import AgentPlan, PlanStep
from mosaa_contracts.spatial import (
    AreaRange,
    FarRange,
    GreenRatioRange,
    SpatialFilters,
    SpatialQuery,
)
from mosaa_contracts.tool import PolicyFilters, PolicySearchQuery

SPATIAL_TOOL = "query_spatial_metrics"
POLICY_TOOL = "search_urban_policy"

CAPABILITY_TOOL: dict[Capability, str] = {
    Capability.SPATIAL_METRICS: SPATIAL_TOOL,
    Capability.POLICY_SEARCH: POLICY_TOOL,
}

_FIELD_LABELS = {"green_ratio": "绿地率", "far": "容积率", "area_m2": "面积"}
_OP_LABELS = {"lt": "低于", "lte": "不超过", "gt": "高于", "gte": "不低于"}

_RANGE_MODELS = {
    "green_ratio": GreenRatioRange,
    "far": FarRange,
    "area_m2": AreaRange,
}


def build_spatial_arguments(signals: Signals, *, limit: int = 5) -> dict:
    """Contract-valid arguments for ``query_spatial_metrics``."""
    # Validate through the contract model instead of constructing ranges by hand:
    # one source of truth for bounds, and mypy stays happy with the dynamic keys.
    filters = SpatialFilters.model_validate(
        {
            "district_in": list(signals.districts),
            "land_use_in": list(signals.land_use),
            **{
                name: bounds for name, bounds in signals.thresholds.items() if name in _RANGE_MODELS
            },
        }
    )
    query = SpatialQuery(plot_ids=list(signals.plot_ids), filters=filters, limit=limit)
    return query.model_dump(mode="json", exclude_none=True)


def build_policy_arguments(
    question: str,
    signals: Signals,
    *,
    top_k: int = 5,
    aspects: tuple[str, ...] = (),
) -> dict:
    """Contract-valid arguments for ``search_urban_policy``."""
    filters = (
        PolicyFilters(jurisdiction=signals.districts[0]) if len(signals.districts) == 1 else None
    )
    text = question.strip()
    if aspects:
        text = f"{text} {' '.join(aspects)}".strip()
    query = PolicySearchQuery(query=text[:500], top_k=top_k, filters=filters)
    return query.model_dump(mode="json", exclude_none=True)


def numeric_context(signals: Signals) -> str:
    """Render thresholds back into Chinese so the policy query carries the condition."""
    parts: list[str] = []
    for name, bounds in signals.thresholds.items():
        label = _FIELD_LABELS.get(name, name)
        for operator, value in bounds.items():
            shown = f"{value * 100:g}%" if name == "green_ratio" else f"{value:g}"
            parts.append(f"{label}{_OP_LABELS.get(operator, operator)}{shown}")
    return " ".join(parts)


def build_rule_plan(
    question: str,
    capabilities: tuple[Capability, ...],
    signals: Signals,
    *,
    goal_prefix: str = "rule_plan",
) -> AgentPlan:
    """Build the whole plan in capability order (metrics before policy)."""
    steps: list[PlanStep] = []
    step_id = 1
    context = numeric_context(signals)

    for capability in capabilities:
        if capability is Capability.SPATIAL_METRICS:
            steps.append(
                PlanStep(
                    step_id=step_id,
                    goal="地块指标查询",
                    tool_name=SPATIAL_TOOL,
                    arguments=build_spatial_arguments(signals),
                )
            )
            step_id += 1
        elif capability is Capability.POLICY_SEARCH:
            query_text = question
            if context and context not in question:
                query_text = f"{question} {context}".strip()
            steps.append(
                PlanStep(
                    step_id=step_id,
                    goal="政策条文检索",
                    tool_name=POLICY_TOOL,
                    arguments=build_policy_arguments(query_text, signals),
                    needs_retrieval=True,
                )
            )
            step_id += 1

    return AgentPlan(steps=steps, rationale=goal_prefix)

"""Rule planner tests (F4 T3): offline plans must be contract-shaped."""

from __future__ import annotations

from app.agents.capabilities import Capability, extract_signals
from app.agents.planner_rules import (
    POLICY_TOOL,
    SPATIAL_TOOL,
    build_policy_arguments,
    build_rule_plan,
    build_spatial_arguments,
    numeric_context,
)

METRICS = (Capability.SPATIAL_METRICS,)
POLICY = (Capability.POLICY_SEARCH,)
BOTH = (Capability.SPATIAL_METRICS, Capability.POLICY_SEARCH)


def test_metric_arguments_are_contract_shaped() -> None:
    question = "找出容积率大于 2.0 且绿地率低于 30% 的居住用地"
    arguments = build_spatial_arguments(extract_signals(question))

    assert arguments["filters"]["land_use_in"] == ["R1", "R2"]
    assert arguments["filters"]["far"] == {"gt": 2.0}
    assert arguments["filters"]["green_ratio"] == {"lt": 0.3}
    assert arguments["limit"] == 5


def test_plot_id_and_district_arguments() -> None:
    arguments = build_spatial_arguments(extract_signals("PLOT-0007 在杨浦区的绿地率"))
    assert arguments["plot_ids"] == ["PLOT-0007"]
    assert arguments["filters"]["district_in"] == ["杨浦区"]


def test_policy_arguments_include_jurisdiction_only_when_unambiguous() -> None:
    single = build_policy_arguments("绿地率要求", extract_signals("杨浦区的绿地率要求"))
    assert single["filters"]["jurisdiction"] == "杨浦区"

    multiple = build_policy_arguments("绿地率要求", extract_signals("杨浦区和徐汇区的绿地率要求"))
    assert "filters" not in multiple or "jurisdiction" not in multiple.get("filters", {})


def test_rule_plan_order_is_metrics_then_policy() -> None:
    question = "哪些地块绿地率低于 30%，要承担什么补建义务"
    plan = build_rule_plan(question, BOTH, extract_signals(question))

    assert [step.tool_name for step in plan.steps] == [SPATIAL_TOOL, POLICY_TOOL]
    assert [step.step_id for step in plan.steps] == [1, 2]
    assert plan.steps[1].needs_retrieval is True
    # the policy query carries the numeric condition for better recall
    assert "30" in plan.steps[1].arguments["query"]


def test_single_capability_plans() -> None:
    metrics_plan = build_rule_plan(
        "PLOT-0007 的绿地率", METRICS, extract_signals("PLOT-0007 的绿地率")
    )
    assert [step.tool_name for step in metrics_plan.steps] == [SPATIAL_TOOL]

    policy_plan = build_rule_plan("补建义务是什么", POLICY, extract_signals("补建义务是什么"))
    assert [step.tool_name for step in policy_plan.steps] == [POLICY_TOOL]


def test_numeric_context_renders_percentages() -> None:
    signals = extract_signals("绿地率低于 30% 且容积率大于 2")
    context = numeric_context(signals)
    assert "绿地率低于30%" in context
    assert "容积率高于2" in context


def test_empty_capabilities_produce_no_steps() -> None:
    plan = build_rule_plan("你好", (), extract_signals("你好"))
    assert plan.steps == []

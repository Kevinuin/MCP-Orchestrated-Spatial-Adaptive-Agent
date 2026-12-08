"""Capability routing tests (F4 T2): deterministic, no model involved."""

from __future__ import annotations

import pytest

from app.agents.capabilities import (
    Capability,
    decide_capabilities,
    extract_signals,
)

METRICS = (Capability.SPATIAL_METRICS,)
POLICY = (Capability.POLICY_SEARCH,)
BOTH = (Capability.SPATIAL_METRICS, Capability.POLICY_SEARCH)


@pytest.mark.parametrize(
    ("question", "capabilities", "rationale"),
    [
        ("PLOT-0007 的绿地率是多少", METRICS, "metrics_only"),
        ("哪些地块绿地率低于 30%", METRICS, "metrics_only"),
        ("浦东新区的平均容积率", METRICS, "metrics_only"),
        ("居住用地面积不小于 5000 平方米", METRICS, "metrics_only"),
        ("绿地率不足的补建义务是什么", POLICY, "policy_only"),
        ("第三条规定了什么", POLICY, "policy_only"),
        (
            "哪些地块绿地率低于 30%，要承担什么补建义务",
            BOTH,
            "both_metrics_then_policy",
        ),
        ("绿地率低于 30% 有什么规定", POLICY, "policy_with_numeric_context"),
        ("充电桩补贴怎么申请", POLICY, "fallback_policy"),
        ("你好", (), "greeting"),
    ],
)
def test_capability_matrix(question: str, capabilities, rationale: str) -> None:
    decided, reason = decide_capabilities(question)
    assert decided == capabilities
    assert reason == rationale


def test_out_of_scope_intent_wins() -> None:
    decided, reason = decide_capabilities("讲讲城市规划史", intent_label="out_of_scope")
    assert decided == ()
    assert reason == "intent_out_of_scope"


def test_plot_and_district_extraction() -> None:
    signals = extract_signals("PLOT-0007 和 plott-0012 在杨浦区、浦东新区")
    assert signals.plot_ids == ("PLOT-0007",)
    assert "杨浦区" in signals.districts
    assert "浦东新区" in signals.districts


def test_thresholds_strict_and_inclusive() -> None:
    strict = extract_signals("绿地率低于 30%")
    assert strict.thresholds == {"green_ratio": {"lt": 0.30}}

    inclusive = extract_signals("绿地率不超过 30%")
    assert inclusive.thresholds == {"green_ratio": {"lte": 0.30}}

    far = extract_signals("容积率大于 2.0")
    assert far.thresholds == {"far": {"gt": 2.0}}

    area = extract_signals("面积至少 5000 平方米")
    assert area.thresholds == {"area_m2": {"gte": 5000.0}}


def test_percent_is_normalised_for_green_ratio_only() -> None:
    signals = extract_signals("绿地率低于 0.30，容积率大于 2")
    assert signals.thresholds["green_ratio"]["lt"] == 0.30
    assert signals.thresholds["far"]["gt"] == 2.0


def test_article_number_is_not_a_threshold() -> None:
    signals = extract_signals("第3条对容积率有什么规定")
    assert signals.thresholds == {}
    assert any(cue.startswith("第") for cue in signals.policy_cues)


def test_land_use_aliases() -> None:
    signals = extract_signals("居住用地和公共绿地")
    assert "R1" in signals.land_use and "G1" in signals.land_use


def test_district_filter_ignores_generic_words() -> None:
    signals = extract_signals("全区范围内有哪些地块")
    assert signals.districts == ()

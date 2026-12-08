"""Refusal mapping and answer-check layering tests (F4 T6)."""

from __future__ import annotations

import pytest

from app.agents.nodes.faithfulness import faithfulness_node
from app.agents.nodes.generate import refuse_node
from app.core.enums import RetrievalStrategy, ToolRisk
from app.guardrails.hallucination import FaithfulnessResult
from app.schemas.agent import (
    ReflectionAction,
    ReflectionStatus,
    ReflectionVerdict,
    ToolResult,
)


@pytest.mark.parametrize(
    ("reason", "fragment"),
    [
        ("EVIDENCE_INSUFFICIENT", "没有找到足够信息"),
        ("EVIDENCE_UNSUPPORTED", "不足以支持"),
        ("QUERY_OUT_OF_SCOPE", "不在当前政策库覆盖范围内"),
        ("POLICY_INDEX_UNAVAILABLE", "政策检索当前不可用"),
        ("SPATIAL_DATA_UNAVAILABLE", "空间指标查询当前不可用"),
    ],
)
async def test_refusal_messages_are_distinct(reason: str, fragment: str) -> None:
    result = await refuse_node({"refusal_reason": reason, "error": reason})  # type: ignore[arg-type]
    assert result["refused"] is True
    assert result["error"] == reason
    assert fragment in result["final_answer"]


async def test_tool_unavailable_mentions_partial_evidence() -> None:
    metrics = ToolResult(
        name="query_spatial_metrics",
        success=True,
        output={
            "rows": [{"plot_id": "PLOT-0002"}, {"plot_id": "PLOT-0005"}],
            "dataset_version": "2026.01",
        },
        risk=ToolRisk.READ,
    )
    result = await refuse_node(  # type: ignore[arg-type]
        {
            "refusal_reason": "POLICY_INDEX_UNAVAILABLE",
            "error": "POLICY_INDEX_UNAVAILABLE",
            "tool_results": [metrics],
        }
    )
    assert "PLOT-0002" in result["final_answer"]
    assert "2026.01" in result["final_answer"]


class _CountingChecker:
    def __init__(self, supported: bool = True) -> None:
        self.calls = 0
        self._supported = supported

    async def check(self, **kwargs):
        self.calls += 1
        return FaithfulnessResult(supported=self._supported)


class _FakeLLM:
    async def generate(self, *args, **kwargs):  # pragma: no cover - not used when supported
        raise AssertionError("LLM must not be called when the checker supports the answer")


async def test_faithfulness_is_skipped_after_refusal() -> None:
    checker = _CountingChecker()
    verdict = ReflectionVerdict(
        status=ReflectionStatus.EMPTY, action=ReflectionAction.REFUSE, reasons=["empty"]
    )
    result = await faithfulness_node(
        {"reflection": verdict, "final_answer": "x", "strategy": RetrievalStrategy.AGENT},  # type: ignore[arg-type]
        checker,  # type: ignore[arg-type]
        _FakeLLM(),  # type: ignore[arg-type]
    )
    assert result == {}
    assert checker.calls == 0


async def test_faithfulness_runs_once_when_reflection_is_sufficient() -> None:
    checker = _CountingChecker(supported=True)
    verdict = ReflectionVerdict(
        status=ReflectionStatus.SUFFICIENT, action=ReflectionAction.CONTINUE, reasons=["ok"]
    )
    result = await faithfulness_node(
        {
            "reflection": verdict,
            "final_answer": "按第三条规定应承担补建义务",
            "strategy": RetrievalStrategy.AGENT,
            "user_query": "补建义务",
            "tool_results": [],
            "retrieved_chunks": [],
        },  # type: ignore[arg-type]
        checker,  # type: ignore[arg-type]
        _FakeLLM(),  # type: ignore[arg-type]
    )
    assert checker.calls == 1
    assert result["extra"]["faithfulness"]["supported"] is True

"""End-to-end orchestration tests (F4 T7): real MCP servers + offline LLM.

These run the real graph, the real MCP client and the two real servers. The
planner/reflector are rule-based, so the whole chain is deterministic and needs
no model weights.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from app.agents.graph import build_graph
from app.config.settings import Settings
from app.core.enums import ToolRisk
from app.core.request_scope import request_session
from app.mcp.client import MCPClient, MCPServerConfig
from app.mcp.tools import build_adapters
from app.providers.fake import OfflineLLMProvider
from app.repositories.db import create_session_factory, init_schema
from app.schemas.agent import AgentPlan, ReflectionAction
from app.schemas.common import LatencyBreakdown, TokenUsage
from app.tools.base import Tool, ToolContext
from app.tools.registry import ToolRegistry
from mosaa_contracts.tool import PolicySearchQuery

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CORPUS = REPO_ROOT / "data" / "fixtures" / "urban_policy"
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"


def _build_spatial_db(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("build_spatial_db_orch", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db_path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(db_path)]) == 0
    return db_path


def _policy_config(policy_dir: Path) -> MCPServerConfig:
    return MCPServerConfig(
        name="urban_policy",
        command=sys.executable,
        args=("-m", "mcp_servers.urban_policy"),
        cwd=REPO_ROOT,
        timeout_s=30.0,
        tool_allowlist=frozenset({"search_urban_policy"}),
        env={**os.environ, "MOSAA_POLICY_DIR": str(policy_dir)},
    )


def _spatial_config(db_path: Path) -> MCPServerConfig:
    return MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        timeout_s=20.0,
        tool_allowlist=frozenset({"query_spatial_metrics"}),
        env={**os.environ, "MOSAA_SPATIAL_DB": str(db_path)},
    )


class _EmptyPolicyTool(Tool):
    """Always returns no evidence: used to prove the reflection loop terminates."""

    name = "search_urban_policy"
    description = "Test double that always returns an empty evidence list."
    risk = ToolRisk.READ
    input_model = PolicySearchQuery

    async def execute(self, parsed, context: ToolContext):  # type: ignore[override]
        from app.schemas.agent import ToolResult

        return ToolResult(
            name=self.name,
            success=True,
            output={"evidences": [], "total": 0, "index_version": "test"},
            risk=ToolRisk.READ,
        )


@asynccontextmanager
async def _environment(
    tmp_path: Path,
    *,
    corpus: Path | None = FIXTURE_CORPUS,
    spatial: bool = True,
    registry_override: ToolRegistry | None = None,
):
    registry = registry_override or ToolRegistry()
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    await init_schema(engine)
    factory = create_session_factory(engine)

    async with AsyncExitStack() as stack:
        if registry_override is None and corpus is not None:
            policy_client = await stack.enter_async_context(MCPClient(_policy_config(corpus)))
            for adapter in build_adapters(policy_client):
                registry.register(adapter)
        if registry_override is None and spatial:
            spatial_client = await stack.enter_async_context(
                MCPClient(_spatial_config(_build_spatial_db(tmp_path)))
            )
            for adapter in build_adapters(spatial_client):
                registry.register(adapter)

        graph = build_graph(llm=OfflineLLMProvider(), settings=Settings(), registry=registry)
        try:
            yield graph, factory, registry
        finally:
            await engine.dispose()


def _initial_state(question: str) -> dict:
    return {
        "trace_id": "trace-orch-1",
        "session_id": "sess-orch-1",
        "user_id": "u_demo",
        "user_query": question,
        "messages": [],
        "summary": "",
        "retrieved_chunks": [],
        "tool_results": [],
        "citations": [],
        "refused": False,
        "step_count": 0,
        "reflection_rounds": 0,
        "token_usage": TokenUsage(),
        "latency": LatencyBreakdown(),
    }


async def _run(graph, factory, question: str) -> dict:
    async with request_session(factory) as session:
        result = await graph.ainvoke(_initial_state(question), config={"recursion_limit": 40})
        await session.commit()
    return result


def _tool_names(state: dict) -> list[str]:
    return [result.name for result in state.get("tool_results") or []]


@pytest.mark.mcp
async def test_ac1_policy_only(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "绿地率不足的补建义务是什么")

    assert result["required_capabilities"] == ["policy_search"]
    assert _tool_names(result) == ["search_urban_policy"]
    assert "补建" in result["final_answer"]
    assert result["citations"]
    assert result["reflection"].action is ReflectionAction.CONTINUE


@pytest.mark.mcp
async def test_ac2_metrics_only(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "PLOT-0007 的绿地率是多少")

    assert result["required_capabilities"] == ["spatial_metrics"]
    assert _tool_names(result) == ["query_spatial_metrics"]
    assert "PLOT-0007" in result["final_answer"]
    assert "2026.01" in result["final_answer"]


@pytest.mark.mcp
async def test_ac3_both_capabilities(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "哪些地块绿地率低于 30%，要承担什么补建义务")

    assert result["required_capabilities"] == ["spatial_metrics", "policy_search"]
    assert set(_tool_names(result)) == {"query_spatial_metrics", "search_urban_policy"}
    assert "地块" in result["final_answer"]
    assert "补建" in result["final_answer"]
    assert result["citations"]


@pytest.mark.mcp
async def test_ac4_empty_after_retries_is_insufficient(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "不存在区的绿地率要求是什么")

    assert result["refused"] is True
    assert result["error"] == "EVIDENCE_INSUFFICIENT"
    assert result["reflection"].status.value == "empty"
    assert int(result.get("reflection_rounds") or 0) <= 2


@pytest.mark.mcp
async def test_ac5_missing_aspect_is_unsupported(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "补建比例是多少")

    assert result["refused"] is True
    assert result["error"] == "EVIDENCE_UNSUPPORTED"
    assert "不足以支持" in result["final_answer"]


@pytest.mark.mcp
async def test_ac6_unknown_topic_is_out_of_scope(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "充电桩补贴怎么申请")

    assert result["refused"] is True
    assert result["error"] == "QUERY_OUT_OF_SCOPE"
    assert "覆盖范围" in result["final_answer"]


@pytest.mark.mcp
async def test_ac7_policy_unavailable_is_reported_not_hidden(tmp_path: Path) -> None:
    async with _environment(tmp_path, corpus=tmp_path / "absent", spatial=False) as (
        graph,
        factory,
        _,
    ):
        result = await _run(graph, factory, "绿地率要求是什么")

    assert result["refused"] is True
    assert result["error"] == "POLICY_INDEX_UNAVAILABLE"
    assert "不可用" in result["final_answer"]
    assert "没有找到" not in result["final_answer"]


@pytest.mark.mcp
async def test_ac8_reflection_loop_terminates_with_empty_tool(tmp_path: Path) -> None:
    registry = ToolRegistry()
    registry.register(_EmptyPolicyTool())
    async with _environment(tmp_path, corpus=None, spatial=False, registry_override=registry) as (
        graph,
        factory,
        _,
    ):
        result = await _run(graph, factory, "绿地率要求是什么")

    assert result["refused"] is True
    assert int(result.get("reflection_rounds") or 0) <= 2
    assert result["error"] in {"EVIDENCE_INSUFFICIENT", "QUERY_OUT_OF_SCOPE"}


@pytest.mark.mcp
async def test_ac9_sufficient_path_keeps_answer(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "PLOT-0007 的绿地率是多少")

    assert result["refused"] is False
    assert result["final_answer"]
    assert result["reflection"].status.value == "sufficient"


@pytest.mark.mcp
async def test_rule_planner_is_used_offline(tmp_path: Path) -> None:
    async with _environment(tmp_path) as (graph, factory, _):
        result = await _run(graph, factory, "PLOT-0007 的绿地率是多少")

    plan: AgentPlan = result["plan"]
    assert [step.tool_name for step in plan.steps] == ["query_spatial_metrics"]
    assert "rule_plan" in plan.rationale

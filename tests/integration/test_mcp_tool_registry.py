"""Registry-level integration: a real MCP server registered as a normal Tool."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from app.mcp.client import MCPClient, MCPServerConfig
from app.mcp.tools import build_adapters
from app.tools.base import ToolContext
from app.tools.registry import ToolRegistry

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"
FIXTURE_CORPUS = REPO_ROOT / "data" / "fixtures" / "urban_policy"
TRACE = "trace-registry-1"


def _build_db(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("build_spatial_db_reg", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db_path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(db_path)]) == 0
    return db_path


def _config(db_path: Path) -> MCPServerConfig:
    env = {**os.environ, "MOSAA_SPATIAL_DB": str(db_path)}
    return MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        timeout_s=20.0,
        tool_allowlist=frozenset({"query_spatial_metrics"}),
        env=env,
    )


@pytest.mark.mcp
async def test_registry_can_run_mcp_tool(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    registry = ToolRegistry()
    async with MCPClient(_config(db_path)) as client:
        for adapter in build_adapters(client):
            registry.register(adapter)

        assert "query_spatial_metrics" in registry.names()
        tool = registry.get("query_spatial_metrics")
        result = await tool.run(
            {"plot_ids": ["PLOT-0007"]},
            ToolContext(user_id="u", session_id="s", trace_id=TRACE),
        )

    assert result.success is True
    assert result.output["matched_count"] == 1
    assert result.output["rows"][0]["plot_id"] == "PLOT-0007"


@pytest.mark.mcp
async def test_registry_can_run_policy_tool() -> None:
    """F1 T6: the policy tool is just another Tool from the planner's perspective."""
    env = {**os.environ, "MOSAA_POLICY_DIR": str(FIXTURE_CORPUS)}
    config = MCPServerConfig(
        name="urban_policy",
        command=sys.executable,
        args=("-m", "mcp_servers.urban_policy"),
        cwd=REPO_ROOT,
        timeout_s=30.0,
        tool_allowlist=frozenset({"search_urban_policy"}),
        env=env,
    )
    registry = ToolRegistry()
    async with MCPClient(config) as client:
        for adapter in build_adapters(client):
            registry.register(adapter)

        assert "search_urban_policy" in registry.names()
        tool = registry.get("search_urban_policy")
        result = await tool.run(
            {"query": "绿地率不足的补建义务", "top_k": 3},
            ToolContext(user_id="u", session_id="s", trace_id=TRACE),
        )

    assert result.success is True
    evidences = result.output["evidences"]
    assert evidences
    assert evidences[0]["policy_id"] == "urban_green_space_2026"


@pytest.mark.mcp
async def test_policy_tool_schema_exposes_filters() -> None:
    env = {**os.environ, "MOSAA_POLICY_DIR": str(FIXTURE_CORPUS)}
    config = MCPServerConfig(
        name="urban_policy",
        command=sys.executable,
        args=("-m", "mcp_servers.urban_policy"),
        cwd=REPO_ROOT,
        timeout_s=30.0,
        tool_allowlist=frozenset({"search_urban_policy"}),
        env=env,
    )
    async with MCPClient(config) as client:
        adapters = build_adapters(client)

    schema = str(adapters[0].openai_schema())
    for field in ("query", "top_k", "filters", "jurisdiction", "doc_type", "min_score"):
        assert field in schema


@pytest.mark.mcp
async def test_openai_schema_exposes_contract_fields(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        adapters = build_adapters(client)

    schema = adapters[0].openai_schema()
    serialized = str(schema)
    # The planner sees the same contract the server enforces: far and gt/lt exist.
    assert "far" in serialized
    assert "gt" in serialized
    assert "lt" in serialized

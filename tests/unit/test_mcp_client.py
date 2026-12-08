"""End-to-end tests for the stdio MCP adapter (spawns the real servers).

These tests prove the transport, not the domain: handshake, discovery, one call,
and the failure paths that the orchestrator must degrade on.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from app.mcp.client import MCPClient, MCPClientConnectError, MCPServerConfig
from mosaa_contracts.tool import CONTRACT_VERSION, Risk, ToolDescriptor, ToolErrorCode

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"
FIXTURE_CSV = REPO_ROOT / "data" / "fixtures" / "plots.csv"


def _urban_config(**overrides: object) -> MCPServerConfig:
    defaults: dict[str, object] = {
        "name": "urban_policy",
        "command": sys.executable,
        "args": ("-m", "mcp_servers.urban_policy"),
        "cwd": REPO_ROOT,
        "timeout_s": 20.0,
        "tool_allowlist": frozenset({"health"}),
    }
    defaults.update(overrides)
    return MCPServerConfig(**defaults)  # type: ignore[arg-type]


def _load_build_script():
    spec = importlib.util.spec_from_file_location("build_spatial_db_for_mcp", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.mcp
async def test_urban_policy_health_roundtrip() -> None:
    async with MCPClient(_urban_config()) as client:
        names = [tool.name for tool in client.tools]
        # F1 added search_urban_policy next to health; discovery lists both.
        assert {"health", "search_urban_policy"} <= set(names)

        descriptor = next(tool for tool in client.tools if tool.name == "health")
        # The discovered descriptor must satisfy the shared contract, not just "exist".
        assert ToolDescriptor.model_validate(descriptor.model_dump()).risk is Risk.READ
        assert descriptor.idempotent is True
        assert descriptor.schema_version == CONTRACT_VERSION
        assert descriptor.timeout_s == 20.0
        assert descriptor.input_schema["type"] == "object"

        outcome = await client.call_tool("health", {}, trace_id="trace-test-0001")
        assert outcome.ok is True
        assert outcome.error is None
        assert outcome.meta.source == "urban_policy"
        assert outcome.meta.latency_ms >= 0
        data = outcome.data or {}
        assert data["service"] == "urban_policy"
        assert data["status"] == "ready"
        assert data["contract_version"] == CONTRACT_VERSION
        assert data["policy_docs"] == 3
        # F1 builds a real index at startup, so the version is content-addressed.
        assert data["index_version"].startswith("policy-")


@pytest.mark.mcp
async def test_spatial_metrics_health_roundtrip(tmp_path: Path) -> None:
    module = _load_build_script()
    db_path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(db_path)]) == 0

    env = {**os.environ, "MOSAA_SPATIAL_DB": str(db_path)}
    config = MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        timeout_s=10.0,
        tool_allowlist=frozenset({"health"}),
        env=env,
    )
    async with MCPClient(config) as client:
        outcome = await client.call_tool("health", {}, trace_id="trace-test-0002")
        assert outcome.ok is True
        assert outcome.meta.source == "spatial_metrics"
        data = outcome.data or {}
        assert data["service"] == "spatial_metrics"
        assert data["status"] == "ready"
        assert data["db_exists"] is True
        assert data["rows"] == 40
        assert data["dataset_version"] == "2026.01"
        assert data["as_of"] == "2026-06-30"


@pytest.mark.mcp
async def test_missing_database_reports_degraded_not_crash(tmp_path: Path) -> None:
    """A missing DB is a health problem, not a transport problem."""
    env = {**os.environ, "MOSAA_SPATIAL_DB": str(tmp_path / "absent.db")}
    config = MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        tool_allowlist=frozenset({"health"}),
        env=env,
    )
    async with MCPClient(config) as client:
        outcome = await client.call_tool("health", {}, trace_id="trace-test-0003")
        assert outcome.ok is True  # the tool answered; the *data* says it is unusable
        data = outcome.data or {}
        assert data["status"] == "missing"
        assert data["rows"] is None
        assert data["db_exists"] is False


async def test_allowlist_blocks_before_spawning() -> None:
    """A tool outside the allowlist must never reach the server."""
    config = _urban_config(command="/definitely/not/a/binary")
    client = MCPClient(config)
    outcome = await client.call_tool(
        "search_urban_policy", {"query": "x"}, trace_id="trace-test-0004"
    )
    assert outcome.ok is False
    assert outcome.error is not None
    assert outcome.error.code is ToolErrorCode.TOOL_NOT_ALLOWED
    assert outcome.error.retryable is False


@pytest.mark.mcp
async def test_allowlisted_but_unknown_tool_is_rejected() -> None:
    """Exposure is checked before existence: a stale allowlist entry is INVALID, not DENIED."""
    config = _urban_config(tool_allowlist=frozenset({"health", "does_not_exist"}))
    async with MCPClient(config) as client:
        outcome = await client.call_tool("does_not_exist", {}, trace_id="trace-test-0005")
        assert outcome.ok is False
        assert outcome.error is not None
        assert outcome.error.code is ToolErrorCode.INVALID_TOOL_ARGUMENTS


async def test_unstartable_server_raises_connect_error() -> None:
    config = _urban_config(command="/definitely/not/a/binary")
    with pytest.raises(MCPClientConnectError):
        async with MCPClient(config):
            pass


async def test_server_that_exits_immediately_is_reported() -> None:
    config = _urban_config(command="/bin/false", args=())
    with pytest.raises(MCPClientConnectError):
        async with MCPClient(config):
            pass

"""End-to-end tests for ``query_spatial_metrics`` over a real stdio session.

Each test builds a throwaway SQLite file, starts the MCP server as a child
process, and asserts on the ``ToolOutcome`` the orchestrator would receive.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from app.mcp.client import MCPClient, MCPServerConfig
from mosaa_contracts.spatial import (
    FarRange,
    GreenRatioRange,
    SpatialFilters,
    SpatialQuery,
)
from mosaa_contracts.tool import ToolErrorCode

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"
TRACE = "trace-f2-integration"


def _build_db(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("build_spatial_db_it", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db_path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(db_path)]) == 0
    return db_path


def _config(db_path: Path | None, *, timeout_s: float = 20.0) -> MCPServerConfig:
    env = dict(os.environ)
    if db_path is not None:
        env["MOSAA_SPATIAL_DB"] = str(db_path)
    return MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        timeout_s=timeout_s,
        tool_allowlist=frozenset({"health", "query_spatial_metrics"}),
        env=env,
    )


async def _call(client: MCPClient, query: SpatialQuery):
    # Tool arguments are flat (tool-contract §9), exactly what an external client sends.
    return await client.call_tool(
        "query_spatial_metrics",
        query.model_dump(mode="json", exclude_none=True),
        trace_id=TRACE,
    )


@pytest.mark.mcp
async def test_ac1_single_plot(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        outcome = await _call(client, SpatialQuery(plot_ids=["PLOT-0007"]))

    assert outcome.ok is True, outcome.error
    data = outcome.data or {}
    assert data["matched_count"] == 1
    assert data["truncated"] is False
    row = data["rows"][0]
    assert row["plot_id"] == "PLOT-0007"
    assert row["green_ratio"] == 0.56
    assert row["far"] == 0.05
    assert row["land_use"] == "G1"
    assert data["dataset_version"] == "2026.01"
    assert outcome.meta.dataset_version == "2026.01"


@pytest.mark.mcp
async def test_ac2_multi_condition_golden_set(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    query = SpatialQuery(
        filters=SpatialFilters(
            land_use_in=["R1", "R2"],
            green_ratio=GreenRatioRange(lt=0.30),
            far=FarRange(gt=2.0),
        ),
        order_by="far",
        descending=True,
        limit=20,
    )
    async with MCPClient(_config(db_path)) as client:
        outcome = await _call(client, query)

    assert outcome.ok is True, outcome.error
    data = outcome.data or {}
    assert [row["plot_id"] for row in data["rows"]] == [
        "PLOT-0019",
        "PLOT-0009",
        "PLOT-0005",
        "PLOT-0031",
        "PLOT-0026",
        "PLOT-0002",
    ]
    assert data["matched_count"] == 6
    assert data["returned_count"] == 6
    assert data["truncated"] is False


@pytest.mark.mcp
async def test_ac3_inclusive_vs_exclusive_bounds(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        strict = await _call(
            client,
            SpatialQuery(filters=SpatialFilters(green_ratio=GreenRatioRange(lt=0.30)), limit=50),
        )
        inclusive = await _call(
            client,
            SpatialQuery(filters=SpatialFilters(green_ratio=GreenRatioRange(lte=0.30)), limit=50),
        )

    strict_ids = {row["plot_id"] for row in (strict.data or {})["rows"]}
    inclusive_rows = (inclusive.data or {})["rows"]
    inclusive_ids = {row["plot_id"] for row in inclusive_rows}
    assert strict.ok is True and inclusive.ok is True
    assert inclusive_ids - strict_ids == {"PLOT-0016", "PLOT-0035"}


@pytest.mark.mcp
async def test_ac4_ordering_and_truncation(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    query = SpatialQuery(order_by="green_ratio", limit=5)
    async with MCPClient(_config(db_path)) as client:
        outcome = await _call(client, query)

    data = outcome.data or {}
    rows = data["rows"]
    assert len(rows) == 5
    ratios = [row["green_ratio"] for row in rows]
    assert ratios == sorted(ratios)
    assert data["matched_count"] == 40
    assert data["truncated"] is True
    assert outcome.meta.truncated is True


@pytest.mark.mcp
async def test_ac5_grouped_aggregates(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    query = SpatialQuery(group_by="district", aggregates=["count", "mean_green_ratio"])
    async with MCPClient(_config(db_path)) as client:
        outcome = await _call(client, query)

    data = outcome.data or {}
    aggregates = {item["group_key"]: item for item in data["aggregates"]}
    assert set(aggregates) == {"杨浦区", "徐汇区", "浦东新区", "静安区"}
    assert all(item["count"] == 10 for item in aggregates.values())
    assert all(0 <= item["mean_green_ratio"] <= 1 for item in aggregates.values())


@pytest.mark.mcp
async def test_ac6_no_match_is_success(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        outcome = await _call(
            client, SpatialQuery(filters=SpatialFilters(green_ratio=GreenRatioRange(gt=0.99)))
        )

    assert outcome.ok is True
    assert outcome.error is None
    data = outcome.data or {}
    assert data["rows"] == []
    assert data["matched_count"] == 0
    assert data["dataset_version"] == "2026.01"


@pytest.mark.mcp
async def test_ac7_missing_database_reports_unavailable(tmp_path: Path) -> None:
    async with MCPClient(_config(tmp_path / "absent.db")) as client:
        outcome = await _call(client, SpatialQuery())

    assert outcome.ok is False
    assert outcome.error is not None
    assert outcome.error.code is ToolErrorCode.SPATIAL_DATA_UNAVAILABLE
    assert outcome.error.retryable is True
    # It must not masquerade as "no rows".
    assert outcome.data is None


@pytest.mark.mcp
async def test_ac9_invalid_arguments_are_rejected(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        outcome = await client.call_tool(
            "query_spatial_metrics",
            {"filters": {"greenratio": 0.3}},  # typo must fail loudly
            trace_id=TRACE,
        )

    assert outcome.ok is False
    assert outcome.error is not None
    assert outcome.error.code is ToolErrorCode.INVALID_TOOL_ARGUMENTS


@pytest.mark.mcp
async def test_health_reports_ready_and_contract_version(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    async with MCPClient(_config(db_path)) as client:
        outcome = await client.call_tool("health", {}, trace_id=TRACE)

    assert outcome.ok is True
    data = outcome.data or {}
    assert data["status"] == "ready"
    assert data["spatial_contract_version"] == "2.0.0"
    assert data["rows"] == 40

"""Unit tests for the MCP -> Tool adapter (fake client, no subprocess)."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.enums import ToolRisk
from app.mcp.tools import MCPToolAdapter, build_adapters
from app.tools.base import ToolContext
from mosaa_contracts.spatial import SpatialQuery
from mosaa_contracts.tool import (
    CONTRACT_VERSION,
    Risk,
    ToolDescriptor,
    ToolError,
    ToolErrorCode,
    ToolOutcome,
    ToolOutcomeMeta,
)

CONTEXT = ToolContext(user_id="u", session_id="s", trace_id="trace-adapter-1")


def _descriptor(name: str = "query_spatial_metrics") -> ToolDescriptor:
    return ToolDescriptor(
        name=name,
        description="Query plot-level spatial metrics with filters and aggregates.",
        input_schema={"type": "object"},
        output_schema={"type": "object"},
        risk=Risk.READ,
        idempotent=True,
        timeout_s=10,
        schema_version=CONTRACT_VERSION,
    )


class FakeClient:
    def __init__(self, outcome: ToolOutcome) -> None:
        self._outcome = outcome
        self.calls: list[tuple[str, dict[str, Any], str]] = []

    async def call_tool(self, name: str, arguments: dict[str, Any], *, trace_id: str):
        self.calls.append((name, arguments, trace_id))
        return self._outcome


def _outcome_ok() -> ToolOutcome:
    return ToolOutcome(
        ok=True,
        data={"rows": [{"plot_id": "PLOT-0007"}], "matched_count": 1, "truncated": False},
        meta=ToolOutcomeMeta(
            latency_ms=2.0, source="spatial_metrics", schema_version=CONTRACT_VERSION
        ),
    )


async def test_success_maps_to_tool_result() -> None:
    client = FakeClient(_outcome_ok())
    adapter = MCPToolAdapter(client, _descriptor(), SpatialQuery)  # type: ignore[arg-type]
    result = await adapter.run({"plot_ids": ["PLOT-0007"]}, CONTEXT)

    assert result.success is True
    assert result.name == "query_spatial_metrics"
    assert result.output["matched_count"] == 1
    assert result.truncated is False
    assert adapter.risk is ToolRisk.READ


async def test_arguments_are_sent_flat() -> None:
    client = FakeClient(_outcome_ok())
    adapter = MCPToolAdapter(client, _descriptor(), SpatialQuery)  # type: ignore[arg-type]
    await adapter.run({"plot_ids": ["PLOT-0007"]}, CONTEXT)

    name, arguments, trace_id = client.calls[0]
    assert name == "query_spatial_metrics"
    # tool-contract §9: flat arguments, no wrapper key
    assert arguments["plot_ids"] == ["PLOT-0007"]
    assert "query" not in arguments
    assert trace_id == "trace-adapter-1"


async def test_tool_error_maps_to_failed_result() -> None:
    failure = ToolOutcome(
        ok=False,
        error=ToolError(
            code=ToolErrorCode.SPATIAL_DATA_UNAVAILABLE,
            message="database not found",
            retryable=True,
        ),
        meta=ToolOutcomeMeta(
            latency_ms=1.0, source="spatial_metrics", schema_version=CONTRACT_VERSION
        ),
    )
    adapter = MCPToolAdapter(FakeClient(failure), _descriptor(), SpatialQuery)  # type: ignore[arg-type]
    result = await adapter.run({}, CONTEXT)

    assert result.success is False
    assert result.error is not None
    assert "SPATIAL_DATA_UNAVAILABLE" in result.error


async def test_truncated_flag_is_propagated() -> None:
    outcome = ToolOutcome(
        ok=True,
        data={"rows": [], "matched_count": 37, "truncated": True},
        meta=ToolOutcomeMeta(
            latency_ms=1.0,
            source="spatial_metrics",
            schema_version=CONTRACT_VERSION,
            truncated=True,
        ),
    )
    adapter = MCPToolAdapter(FakeClient(outcome), _descriptor(), SpatialQuery)  # type: ignore[arg-type]
    result = await adapter.run({}, CONTEXT)
    assert result.truncated is True


class _ClientWithTools:
    def __init__(self, tools: list[ToolDescriptor]) -> None:
        self.tools = tools
        self.config = type("Cfg", (), {"name": "spatial_metrics"})()

    async def call_tool(self, *args, **kwargs):  # pragma: no cover - unused
        raise AssertionError("not called")


def test_tools_without_input_model_are_skipped() -> None:
    client = _ClientWithTools([_descriptor("health"), _descriptor("query_spatial_metrics")])
    adapters = build_adapters(client)  # type: ignore[arg-type]
    assert [adapter.name for adapter in adapters] == ["query_spatial_metrics"]


def test_unknown_risk_mapping_is_exhaustive() -> None:
    """Every contract risk level must have an app-side counterpart."""
    from app.mcp.tools import _RISK_MAP

    assert set(_RISK_MAP) == set(Risk)


async def test_adapter_rejects_invalid_arguments_before_calling_server() -> None:
    from app.core.exceptions import InvalidRequestError

    client = FakeClient(_outcome_ok())
    adapter = MCPToolAdapter(client, _descriptor(), SpatialQuery)  # type: ignore[arg-type]
    with pytest.raises(InvalidRequestError):
        # limit 51 violates the contract; Tool.run must fail during parsing and
        # never reach the server.
        await adapter.run({"limit": 51}, CONTEXT)
    assert client.calls == []

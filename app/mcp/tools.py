"""Expose MCP-discovered tools as ordinary ``Tool`` objects.

This is the only bridge between the MCP world and the existing planner/executor
contract: nodes keep calling ``Tool.run`` and receiving ``ToolResult``; nothing
in the graph knows that a subprocess was involved.

Typing rule (global-standards §3.2): a tool is registered only when an explicit
``input_model`` exists - we never fall back to ``dict[str, Any]``, because that
is how the old proxy let any argument shape through.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel

from app.core.enums import ToolRisk
from app.mcp.client import MCPClient
from app.schemas.agent import ToolResult
from app.tools.base import Tool, ToolContext
from mosaa_contracts.spatial import SpatialQuery
from mosaa_contracts.tool import PolicySearchQuery, Risk, ToolDescriptor

logger = logging.getLogger(__name__)

#: Contract tool name -> the Pydantic model the planner must produce.
INPUT_MODELS: dict[str, type[BaseModel]] = {
    "query_spatial_metrics": SpatialQuery,
    "search_urban_policy": PolicySearchQuery,
}

_RISK_MAP: dict[Risk, ToolRisk] = {
    Risk.READ: ToolRisk.READ,
    Risk.WRITE: ToolRisk.WRITE,
    Risk.DESTRUCTIVE: ToolRisk.DESTRUCTIVE,
    Risk.EXTERNAL: ToolRisk.EXTERNAL,
}


class MCPToolAdapter(Tool):
    """A remote (out-of-process) tool that behaves like a local one."""

    def __init__(
        self,
        client: MCPClient,
        descriptor: ToolDescriptor,
        input_model: type[BaseModel],
        *,
        wrap_key: str = "query",
    ) -> None:
        self.name = descriptor.name
        self.description = descriptor.description
        self.risk = _RISK_MAP[descriptor.risk]
        self.input_model = input_model
        self._client = client
        self._descriptor = descriptor
        self._wrap_key = wrap_key

    async def execute(self, parsed: BaseModel, context: ToolContext) -> ToolResult:
        arguments: dict[str, Any] = parsed.model_dump(mode="json", exclude_none=True)
        # Both MCP tools declare a single ``query`` parameter carrying the contract
        # model, so the adapter always nests under that key.
        outcome = await self._client.call_tool(
            self.name,
            {self._wrap_key: arguments},
            trace_id=context.trace_id,
        )
        if outcome.ok:
            return ToolResult(
                name=self.name,
                success=True,
                output=outcome.data or {},
                risk=self.risk,
                truncated=outcome.meta.truncated,
            )
        error = outcome.error
        return ToolResult(
            name=self.name,
            success=False,
            risk=self.risk,
            error=f"{error.code.value}: {error.message}" if error else "unknown tool error",
        )


def build_adapters(client: MCPClient, *, log: logging.Logger | None = None) -> list[Tool]:
    """Wrap every discovered tool that has a registered input model."""
    sink = log or logger
    adapters: list[Tool] = []
    for descriptor in client.tools:
        model = INPUT_MODELS.get(descriptor.name)
        if model is None:
            sink.warning(
                "mcp_tool_without_input_model server=%s tool=%s",
                client.config.name,
                descriptor.name,
            )
            continue
        adapters.append(MCPToolAdapter(client, descriptor, model))
    return adapters

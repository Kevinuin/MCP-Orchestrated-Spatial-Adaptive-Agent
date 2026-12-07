"""Shared contracts for MOSAA (MCP-Orchestrated Spatial Adaptive Agent).

This package is the single code-level source of truth for every structure that
crosses a process boundary: the MCP tool descriptors and envelopes, and the
spatial dataset models.

Boundary rules (see .sdd/tech-stack.md §3.1):

* It MUST NOT import ``app`` or ``mcp_servers``. Contracts are pure data.
* It MUST NOT perform IO. No database, network, filesystem or clock access at
  import time; ``validate_dataset`` takes an explicit ``today`` for the same
  reason.
* Anything that is true of the *algorithm* rather than the *shape* belongs in a
  feature spec, not here.
"""

from mosaa_contracts.spatial import (
    CONTRACT_VERSION as SPATIAL_CONTRACT_VERSION,
    AreaRange,
    FarRange,
    GreenRatioRange,
    SpatialAggregate,
    SpatialFact,
    SpatialFilters,
    SpatialQuery,
    SpatialQueryResult,
    validate_dataset,
)
from mosaa_contracts.tool import (
    CONTRACT_VERSION as TOOL_CONTRACT_VERSION,
    PolicyEvidence,
    PolicyFilters,
    PolicySearchQuery,
    PolicySearchResult,
    Risk,
    ToolDescriptor,
    ToolError,
    ToolErrorCode,
    ToolInvocation,
    ToolOutcome,
    ToolOutcomeMeta,
)

__all__ = [
    "SPATIAL_CONTRACT_VERSION",
    "TOOL_CONTRACT_VERSION",
    "AreaRange",
    "FarRange",
    "GreenRatioRange",
    "SpatialAggregate",
    "SpatialFact",
    "SpatialFilters",
    "SpatialQuery",
    "SpatialQueryResult",
    "validate_dataset",
    "PolicyEvidence",
    "PolicyFilters",
    "PolicySearchQuery",
    "PolicySearchResult",
    "Risk",
    "ToolDescriptor",
    "ToolError",
    "ToolErrorCode",
    "ToolInvocation",
    "ToolOutcome",
    "ToolOutcomeMeta",
]

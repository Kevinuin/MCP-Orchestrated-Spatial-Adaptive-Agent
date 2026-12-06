"""Stable tool error codes and their mapping onto the orchestrator's codes.

The contracts package deliberately does **not** import ``app.core.error_codes``:
the mapping is data, kept here so the boundary rule (no upper-layer imports)
holds. ``tests/unit/test_contracts_tool.py`` asserts the app-side enum really
contains every target code.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ToolErrorCode(StrEnum):
    """Error codes a tool may return in ``ToolOutcome.error.code``."""

    INVALID_TOOL_ARGUMENTS = "INVALID_TOOL_ARGUMENTS"
    TOOL_NOT_ALLOWED = "TOOL_NOT_ALLOWED"
    MCP_TIMEOUT = "MCP_TIMEOUT"
    MCP_UNAVAILABLE = "MCP_UNAVAILABLE"
    MCP_SCHEMA_MISMATCH = "MCP_SCHEMA_MISMATCH"
    POLICY_INDEX_UNAVAILABLE = "POLICY_INDEX_UNAVAILABLE"
    SPATIAL_DATA_UNAVAILABLE = "SPATIAL_DATA_UNAVAILABLE"
    INTERNAL_TOOL_ERROR = "INTERNAL_TOOL_ERROR"


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    """How one tool error surfaces to the orchestrator and to HTTP clients."""

    app_code: str
    http_status: int
    retryable: bool
    description: str


ERROR_SPECS: dict[ToolErrorCode, ErrorSpec] = {
    ToolErrorCode.INVALID_TOOL_ARGUMENTS: ErrorSpec(
        app_code="INVALID_REQUEST",
        http_status=400,
        retryable=False,
        description="Arguments violate the tool input schema or semantic rules.",
    ),
    ToolErrorCode.TOOL_NOT_ALLOWED: ErrorSpec(
        app_code="TOOL_PERMISSION_DENIED",
        http_status=403,
        retryable=False,
        description="Tool is not in the caller's allowlist.",
    ),
    ToolErrorCode.MCP_TIMEOUT: ErrorSpec(
        app_code="MCP_TIMEOUT",
        http_status=503,
        retryable=True,
        description="Tool exceeded its declared timeout_s.",
    ),
    ToolErrorCode.MCP_UNAVAILABLE: ErrorSpec(
        app_code="MCP_UNAVAILABLE",
        http_status=503,
        retryable=True,
        description="MCP server is not running, crashed, or failed the handshake.",
    ),
    ToolErrorCode.MCP_SCHEMA_MISMATCH: ErrorSpec(
        app_code="MCP_SCHEMA_MISMATCH",
        http_status=502,
        retryable=False,
        description="Tool returned data that does not match its output_schema.",
    ),
    ToolErrorCode.POLICY_INDEX_UNAVAILABLE: ErrorSpec(
        app_code="POLICY_INDEX_UNAVAILABLE",
        http_status=503,
        retryable=True,
        description="Policy index is missing or not built.",
    ),
    ToolErrorCode.SPATIAL_DATA_UNAVAILABLE: ErrorSpec(
        app_code="SPATIAL_DATA_UNAVAILABLE",
        http_status=503,
        retryable=True,
        description="Spatial SQLite file is missing or cannot be opened read-only.",
    ),
    ToolErrorCode.INTERNAL_TOOL_ERROR: ErrorSpec(
        app_code="TOOL_EXECUTION_FAILED",
        http_status=502,
        retryable=False,
        description="Unclassified failure inside the tool.",
    ),
}


def spec_for(code: ToolErrorCode) -> ErrorSpec:
    """Return the mapping for ``code``; KeyError means the enum and map drifted."""
    return ERROR_SPECS[code]

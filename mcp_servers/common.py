"""Shared plumbing for the MOSAA MCP servers.

Two hard rules live here:

1. **stdout is protocol only** - every log record is pinned to stderr, because a
   stray print corrupts the JSON-RPC stream and fails the client handshake.
2. **Tool-level failures are enveloped by the server** (tool-contract §6.1), so
   callers receive a machine-readable ``ToolOutcome`` instead of a bare error
   string. Transport failures are enveloped by the client instead.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterable
from typing import Any, Literal

from mosaa_contracts import TOOL_CONTRACT_VERSION
from mosaa_contracts.errors import spec_for
from mosaa_contracts.tool import ToolError, ToolErrorCode, ToolOutcome, ToolOutcomeMeta

SourceName = Literal["urban_policy", "spatial_metrics"]


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Send every record to stderr with a stable, parseable format."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    return logging.getLogger("mosaa_servers")


def validate_allowlist(allowlist: Iterable[str] | None, names: Iterable[str]) -> None:
    """Fail fast when the configured allowlist mentions tools that do not exist."""
    if allowlist is None:
        return
    unknown = sorted(set(allowlist) - set(names))
    if unknown:
        raise ValueError(f"tool_allowlist mentions unknown tools: {unknown}")


def contract_version() -> str:
    """Expose the contract version from one place, so servers cannot drift."""
    return TOOL_CONTRACT_VERSION


def ok_outcome(
    data: dict[str, Any],
    *,
    source: SourceName,
    latency_ms: float,
    index_version: str | None = None,
    dataset_version: str | None = None,
    truncated: bool = False,
    degraded: bool = False,
) -> dict[str, Any]:
    """Build the JSON payload of a successful tool call."""
    outcome = ToolOutcome(
        ok=True,
        data=data,
        meta=ToolOutcomeMeta(
            latency_ms=latency_ms,
            source=source,
            schema_version=TOOL_CONTRACT_VERSION,
            index_version=index_version,
            dataset_version=dataset_version,
            truncated=truncated,
            degraded=degraded,
        ),
    )
    return outcome.model_dump(mode="json")


def error_outcome(
    code: ToolErrorCode,
    message: str,
    *,
    source: SourceName,
    latency_ms: float,
) -> dict[str, Any]:
    """Build the JSON payload of a failed tool call, with retryability from the table."""
    outcome = ToolOutcome(
        ok=False,
        error=ToolError(code=code, message=message[:500], retryable=spec_for(code).retryable),
        meta=ToolOutcomeMeta(
            latency_ms=latency_ms,
            source=source,
            schema_version=TOOL_CONTRACT_VERSION,
        ),
    )
    return outcome.model_dump(mode="json")

"""Shared plumbing for the MOSAA MCP servers.

The single hard rule of this module: **stdout is protocol only**. Anything that
writes to stdout (prints, warnings, library banners) corrupts the JSON-RPC
stream and makes the client fail the handshake, so all logging is pinned to
stderr here.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterable

from mosaa_contracts import TOOL_CONTRACT_VERSION


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Send every record to stderr with a stable, parseable format."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    return logging.getLogger("mosaa_servers")


def validate_allowlist(allowlist: Iterable[str] | None, names: Iterable[str]) -> None:
    """Fail fast when the configured allowlist mentions tools that do not exist.

    A typo in ``MCP_SERVERS`` would otherwise look like a permission problem at
    call time, which is much harder to debug than a startup error.
    """
    if allowlist is None:
        return
    unknown = sorted(set(allowlist) - set(names))
    if unknown:
        raise ValueError(f"tool_allowlist mentions unknown tools: {unknown}")


def contract_version() -> str:
    """Expose the contract version from one place, so servers cannot drift."""
    return TOOL_CONTRACT_VERSION

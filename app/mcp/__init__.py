"""MCP integration layer.

The legacy fake-MCP wiring (``runtime`` / ``adapter``) is kept importable for
existing call sites, but it is resolved **lazily** so that the real stdio
adapter (:mod:`app.mcp.client`) can be imported without dragging in the whole
retrieval/tool stack. Both legacy modules are scheduled for removal in the
e-commerce retirement batch (see ``.sdd/migration-register.md`` M-029 / M-030).
"""

from __future__ import annotations

from typing import Any

__all__ = ["merge_mcp_tools", "LOCAL_CATALOG"]


def __getattr__(name: str) -> Any:
    """PEP 562 lazy re-export of the deprecated fake-MCP symbols."""
    if name == "merge_mcp_tools":
        from app.mcp.adapter import merge_mcp_tools

        return merge_mcp_tools
    if name == "LOCAL_CATALOG":
        from app.mcp.runtime import LOCAL_CATALOG

        return LOCAL_CATALOG
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

"""Tool layer.

``factory`` builds the legacy e-commerce registry and drags in the retrieval
stack; it is imported lazily so that light-weight consumers (the MCP adapter,
contract tests) do not pay for it.
"""

from __future__ import annotations

from typing import Any

__all__ = ["ToolRegistry", "build_tool_registry"]


def __getattr__(name: str) -> Any:
    """PEP 562 lazy re-export of the registry builder."""
    if name == "ToolRegistry":
        from app.tools.registry import ToolRegistry

        return ToolRegistry
    if name == "build_tool_registry":
        from app.tools.factory import build_tool_registry

        return build_tool_registry
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

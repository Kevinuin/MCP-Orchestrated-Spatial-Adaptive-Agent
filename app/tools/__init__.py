"""Tool layer: registry plus base contracts.

Domain tools are delivered by MCP servers and adapted in ``app.mcp.tools``; this
package intentionally contains no business tool implementations.
"""

from app.tools.registry import ToolRegistry

__all__ = ["ToolRegistry"]

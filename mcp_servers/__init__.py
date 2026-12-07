"""Independent MCP servers for MOSAA.

Each subpackage is a standalone FastMCP process speaking JSON-RPC over stdio:

* ``urban_policy``    – owns the policy corpus and its retrieval index (F1);
* ``spatial_metrics`` – owns the read-only SQLite connection (F2).

Servers import ``mosaa_contracts`` only. They must never import ``app``; the
orchestrator reaches them through :mod:`app.mcp.client`, never in-process.
"""

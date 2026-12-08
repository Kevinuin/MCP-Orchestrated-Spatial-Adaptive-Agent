"""MCP integration layer.

Submodules:

* :mod:`app.mcp.client` - stdio client: discovery, calls, error translation;
* :mod:`app.mcp.tools`  - adapts discovered tools to the local ``Tool`` contract.

The previous in-process fake MCP (``runtime``/``adapter``) was retired with F2 T7;
see ``.sdd/migration-register.md`` M-029/M-030.
"""

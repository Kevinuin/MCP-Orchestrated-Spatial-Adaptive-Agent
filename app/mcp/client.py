"""Lightweight MCP client adapter (stdio): discovery + calls + error translation.

This module is deliberately a *translator*, not an orchestrator:

* it turns SDK objects into :mod:`mosaa_contracts` types so that graph nodes never
  see MCP-specific classes;
* it maps transport failures onto ``ToolOutcome`` errors instead of raising, so
  callers can degrade instead of crashing a turn;
* it does **not** touch routing, planning or generation logic.

Contract references: specs/shared/tool-contract.md §2, §5, §6, §7, §11.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
import time
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from mosaa_contracts.errors import spec_for
from mosaa_contracts.tool import (
    CONTRACT_VERSION,
    Risk,
    ToolDescriptor,
    ToolError,
    ToolErrorCode,
    ToolOutcome,
    ToolOutcomeMeta,
)

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]

SourceName = Literal["urban_policy", "spatial_metrics"]
MAX_DESCRIPTION = 2000


class MCPClientConnectError(RuntimeError):
    """Raised when a server cannot be started or cannot finish the handshake."""


class PayloadError(ValueError):
    """Server payload is not a valid ``ToolOutcome`` (shape or provenance)."""


@dataclass(frozen=True, slots=True)
class MCPServerConfig:
    """Everything needed to spawn one MCP server over stdio."""

    name: SourceName
    command: str
    args: tuple[str, ...] = ()
    cwd: Path | None = None
    timeout_s: float = 10.0
    connect_timeout_s: float = 5.0
    tool_allowlist: frozenset[str] | None = None
    env: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.timeout_s <= 0 or self.connect_timeout_s <= 0:
            raise ValueError("timeouts must be positive")
        if self.name not in ("urban_policy", "spatial_metrics"):
            raise ValueError(f"unknown MCP source: {self.name}")


def default_server_configs(
    *, python: str | None = None, cwd: Path | None = None
) -> list[MCPServerConfig]:
    """Configs for the two in-repo servers, launched as child processes."""
    executable = python or sys.executable
    working_dir = cwd or REPO_ROOT
    return [
        MCPServerConfig(
            name="urban_policy",
            command=executable,
            args=("-m", "mcp_servers.urban_policy"),
            cwd=working_dir,
            timeout_s=15.0,
            tool_allowlist=frozenset({"health", "search_urban_policy"}),
        ),
        MCPServerConfig(
            name="spatial_metrics",
            command=executable,
            args=("-m", "mcp_servers.spatial_metrics"),
            cwd=working_dir,
            timeout_s=5.0,
            tool_allowlist=frozenset({"health", "query_spatial_metrics"}),
        ),
    ]


class MCPClient:
    """One live stdio session with one server; use as an async context manager."""

    def __init__(self, config: MCPServerConfig) -> None:
        self._config = config
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._tools: dict[str, ToolDescriptor] = {}

    @property
    def config(self) -> MCPServerConfig:
        return self._config

    @property
    def tools(self) -> list[ToolDescriptor]:
        """Discovered tools, sorted by name for deterministic startup logs."""
        return [self._tools[name] for name in sorted(self._tools)]

    async def __aenter__(self) -> MCPClient:
        self._stack = AsyncExitStack()
        try:
            transport = await asyncio.wait_for(
                self._stack.enter_async_context(self._stdio()), self._config.connect_timeout_s
            )
            read_stream, write_stream = transport
            self._session = await asyncio.wait_for(
                self._stack.enter_async_context(ClientSession(read_stream, write_stream)),
                self._config.connect_timeout_s,
            )
            await asyncio.wait_for(self._session.initialize(), self._config.connect_timeout_s)
            await self._discover()
        except Exception as exc:  # startup failure must not leak the process
            await self._stack.aclose()
            self._stack = None
            self._session = None
            raise MCPClientConnectError(
                f"{self._config.name}: cannot start MCP server ({type(exc).__name__}: {exc})"
            ) from exc
        logger.info(
            "mcp_connected server=%s tools=%s",
            self._config.name,
            [tool.name for tool in self.tools],
        )
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._session = None
        self._tools.clear()

    async def aclose(self) -> None:
        """Close the session without using ``async with`` (container shutdown)."""
        await self.__aexit__(None, None, None)

    def _stdio(self):
        return stdio_client(
            StdioServerParameters(
                command=self._config.command,
                args=list(self._config.args),
                env=dict(self._config.env) or None,
                cwd=str(self._config.cwd) if self._config.cwd else None,
            )
        )

    async def _discover(self) -> None:
        assert self._session is not None
        listing = await asyncio.wait_for(self._session.list_tools(), self._config.connect_timeout_s)
        discovered: dict[str, ToolDescriptor] = {}
        for tool in listing.tools:
            description = (tool.description or tool.name).strip()
            if len(description) < 20:
                raise MCPClientConnectError(
                    f"{self._config.name}.{tool.name}: description is too short for planning"
                )
            discovered[tool.name] = ToolDescriptor(
                name=tool.name,
                description=description[:MAX_DESCRIPTION],
                input_schema=tool.inputSchema or {"type": "object"},
                output_schema=tool.outputSchema or {"type": "object", "additionalProperties": True},
                risk=Risk.READ,
                idempotent=True,
                timeout_s=self._config.timeout_s,
                schema_version=CONTRACT_VERSION,
            )
        unknown = (self._config.tool_allowlist or frozenset()) - set(discovered)
        if unknown:
            logger.warning(
                "mcp_allowlist_unknown_tools server=%s tools=%s",
                self._config.name,
                sorted(unknown),
            )
        self._tools = discovered

    async def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        trace_id: str,
    ) -> ToolOutcome:
        """Call one tool and translate the result into ``ToolOutcome``.

        Check order is deliberate: **exposure first, existence second.**

        * ``TOOL_NOT_ALLOWED`` – the caller is not permitted to see this tool at
          all; rejected before any RPC, so a misconfigured server is never touched.
        * ``INVALID_TOOL_ARGUMENTS`` – the tool is allowlisted but the server does
          not expose it (stale config or typo); only discoverable after startup.

        Never raises for transport/tool failures: the caller decides whether to
        retry, degrade or refuse.
        """
        arguments = dict(arguments or {})
        started = time.perf_counter()
        allowlist = self._config.tool_allowlist
        if allowlist is not None and name not in allowlist:
            return self._failure(
                ToolErrorCode.TOOL_NOT_ALLOWED,
                f"tool {name!r} is not in the allowlist",
                started,
                trace_id=trace_id,
                tool=name,
            )
        if name not in self._tools:
            return self._failure(
                ToolErrorCode.INVALID_TOOL_ARGUMENTS,
                f"unknown tool {name!r} for {self._config.name}",
                started,
                trace_id=trace_id,
                tool=name,
            )
        assert self._session is not None
        try:
            result = await asyncio.wait_for(
                self._session.call_tool(name, arguments), self._config.timeout_s
            )
        except TimeoutError:
            return self._failure(
                ToolErrorCode.MCP_TIMEOUT,
                f"{self._config.name}.{name} timed out after {self._config.timeout_s}s",
                started,
                trace_id=trace_id,
                tool=name,
            )
        except Exception as exc:  # transport broke: server died, pipe closed, ...
            return self._failure(
                ToolErrorCode.MCP_UNAVAILABLE,
                f"{self._config.name}.{name} transport error ({type(exc).__name__})",
                started,
                trace_id=trace_id,
                tool=name,
            )

        if getattr(result, "isError", False):
            text = _first_text(result) or f"{self._config.name}.{name} reported an error"
            # Argument validation happens inside the SDK before the tool body runs,
            # so the only signal is the error text. Contract: bad arguments are a
            # client error, not an internal failure (tool-contract §7.1).
            code = (
                ToolErrorCode.INVALID_TOOL_ARGUMENTS
                if _looks_like_argument_error(text)
                else ToolErrorCode.INTERNAL_TOOL_ERROR
            )
            return self._failure(code, text, started, trace_id=trace_id, tool=name)

        try:
            payload = _extract_payload(result)
        except ValueError as exc:
            return self._failure(
                ToolErrorCode.MCP_SCHEMA_MISMATCH,
                f"{self._config.name}.{name} returned a non-object payload: {exc}",
                started,
                trace_id=trace_id,
                tool=name,
            )

        latency_ms = _elapsed_ms(started)
        try:
            outcome = decode_tool_payload(payload, source=self._config.name, latency_ms=latency_ms)
        except PayloadError as exc:
            return self._failure(
                ToolErrorCode.MCP_SCHEMA_MISMATCH,
                f"{self._config.name}.{name} returned an invalid outcome: {exc}",
                started,
                trace_id=trace_id,
                tool=name,
            )
        logger.info(
            "mcp_tool_call server=%s tool=%s trace_id=%s status=%s latency_ms=%.2f args_hash=%s",
            self._config.name,
            name,
            trace_id,
            "ok" if outcome.ok else "tool_error",
            latency_ms,
            _args_hash(arguments),
        )
        return outcome

    def _failure(
        self,
        code: ToolErrorCode,
        message: str,
        started: float,
        *,
        trace_id: str,
        tool: str,
    ) -> ToolOutcome:
        latency_ms = _elapsed_ms(started)
        logger.warning(
            "mcp_tool_call server=%s tool=%s trace_id=%s status=error code=%s latency_ms=%.2f",
            self._config.name,
            tool,
            trace_id,
            code.value,
            latency_ms,
        )
        return ToolOutcome(
            ok=False,
            error=ToolError(
                code=code,
                message=message[:500],
                retryable=spec_for(code).retryable,
            ),
            meta=ToolOutcomeMeta(
                latency_ms=latency_ms,
                source=self._config.name,
                schema_version=CONTRACT_VERSION,
            ),
        )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


def _args_hash(arguments: Mapping[str, Any]) -> str:
    payload = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _first_text(result: Any) -> str | None:
    for content in getattr(result, "content", []) or []:
        text = getattr(content, "text", None)
        if isinstance(text, str):
            return text[:500]
    return None


def _opt_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _extract_payload(result: Any) -> dict[str, Any]:
    """Return the tool's object payload from structured or text content.

    FastMCP may wrap scalar returns under ``{"result": ...}``; only objects are
    acceptable per the tool contract (§6: ``data`` is an object or null).
    """
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        inner = structured.get("result") if set(structured) == {"result"} else structured
        if isinstance(inner, dict):
            return inner
        raise ValueError("structuredContent is not an object")
    text = _first_text(result)
    if text is None:
        raise ValueError("no content returned")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("content is not JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("content JSON is not an object")
    return parsed


ENVELOPE_KEYS = frozenset({"ok", "meta"})

_ARGUMENT_ERROR_MARKERS = (
    "validation error",
    "arguments validation failed",
    "input should be",
    "extra inputs are not permitted",
    "field required",
)


def _looks_like_argument_error(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _ARGUMENT_ERROR_MARKERS)


def decode_tool_payload(
    payload: dict[str, Any],
    *,
    source: SourceName,
    latency_ms: float,
) -> ToolOutcome:
    """Turn a server payload into ``ToolOutcome``.

    Two shapes are accepted:

    * a full ``ToolOutcome`` envelope (current servers, tool-contract §6.1) -
      validated and provenance-checked;
    * bare data from a server that has not been upgraded yet - wrapped as a
      successful outcome so rollout does not require a flag day.
    """
    if ENVELOPE_KEYS <= payload.keys():
        try:
            outcome = ToolOutcome.model_validate(payload)
        except ValidationError as exc:
            raise PayloadError(f"outcome validation failed: {exc.errors()[:2]}") from exc
        if outcome.meta.source != source:
            raise PayloadError(
                f"outcome claims source {outcome.meta.source!r} but the server is {source!r}"
            )
        return outcome

    return ToolOutcome(
        ok=True,
        data=payload,
        meta=ToolOutcomeMeta(
            latency_ms=latency_ms,
            source=source,
            schema_version=CONTRACT_VERSION,
            index_version=_opt_str(payload.get("index_version")),
            dataset_version=_opt_str(payload.get("dataset_version")),
            truncated=bool(payload.get("truncated", False)),
        ),
    )

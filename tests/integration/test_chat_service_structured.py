"""Integration: real ChatService + real MCP servers, structured response (F5 T2/T7)."""

from __future__ import annotations

import importlib.util
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from app.config.settings import Settings
from app.infra.rate_limit import InMemoryRateLimiter
from app.mcp.client import MCPClient, MCPServerConfig
from app.mcp.tools import build_adapters
from app.providers.fake import OfflineLLMProvider
from app.repositories.db import create_session_factory, init_schema
from app.schemas.chat import ChatRequest
from app.services.chat_service import ChatService
from app.tools.registry import ToolRegistry

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CORPUS = REPO_ROOT / "data" / "fixtures" / "urban_policy"
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"


def _spatial_db(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("build_spatial_db_api", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(path)]) == 0
    return path


def _configs(db_path: Path) -> list[MCPServerConfig]:
    return [
        MCPServerConfig(
            name="urban_policy",
            command=sys.executable,
            args=("-m", "mcp_servers.urban_policy"),
            cwd=REPO_ROOT,
            timeout_s=30.0,
            tool_allowlist=frozenset({"search_urban_policy"}),
            env={**os.environ, "MOSAA_POLICY_DIR": str(FIXTURE_CORPUS)},
        ),
        MCPServerConfig(
            name="spatial_metrics",
            command=sys.executable,
            args=("-m", "mcp_servers.spatial_metrics"),
            cwd=REPO_ROOT,
            timeout_s=20.0,
            tool_allowlist=frozenset({"query_spatial_metrics"}),
            env={**os.environ, "MOSAA_SPATIAL_DB": str(db_path)},
        ),
    ]


@asynccontextmanager
async def _service(tmp_path: Path, capsys=None):
    registry = ToolRegistry()
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    await init_schema(engine)
    factory = create_session_factory(engine)
    async with AsyncExitStack() as stack:
        for config in _configs(_spatial_db(tmp_path)):
            client = await stack.enter_async_context(MCPClient(config))
            for adapter in build_adapters(client):
                registry.register(adapter)
        service = ChatService(
            settings=Settings(),
            llm=OfflineLLMProvider(),
            retriever=None,  # type: ignore[arg-type]
            reranker=None,  # type: ignore[arg-type]
            session_factory=factory,
            rate_limiter=InMemoryRateLimiter(limit=1000),
            registry=registry,
        )
        try:
            yield service, factory
        finally:
            await engine.dispose()


@pytest.mark.mcp
async def test_policy_question_returns_evidence_and_trace(tmp_path: Path) -> None:
    async with _service(tmp_path) as (service, _):
        response = await service.chat(
            ChatRequest(message="绿地率不足的补建义务是什么", user_id="u_demo"),
            trace_id="trace-api-1",
        )

    assert response.refused is False
    assert response.capabilities == ["policy_search"]
    assert response.evidences
    assert response.evidences[0].section
    assert any(tool.name == "search_urban_policy" for tool in response.tools)
    assert response.degraded is True  # no embedding model in this environment
    assert response.index_version and response.index_version.startswith("policy-")


@pytest.mark.mcp
async def test_metrics_question_returns_spatial_table(tmp_path: Path) -> None:
    async with _service(tmp_path) as (service, _):
        response = await service.chat(
            ChatRequest(message="PLOT-0007 的绿地率是多少", user_id="u_demo"),
            trace_id="trace-api-2",
        )

    assert response.spatial is not None
    assert response.spatial.rows[0].plot_id == "PLOT-0007"
    assert response.spatial.dataset_version == "2026.01"
    assert response.spatial.as_of.isoformat() == "2026-06-30"


@pytest.mark.mcp
async def test_refusal_carries_code_and_reflection(tmp_path: Path) -> None:
    async with _service(tmp_path) as (service, _):
        response = await service.chat(
            ChatRequest(message="补建比例是多少", user_id="u_demo"),
            trace_id="trace-api-3",
        )

    assert response.refused is True
    assert response.error_code == "EVIDENCE_UNSUPPORTED"
    assert response.reflection is not None
    assert response.reflection.status == "unsupported"


@pytest.mark.mcp
async def test_stream_emits_tool_events(tmp_path: Path) -> None:
    async with _service(tmp_path) as (service, _):
        events = [
            event
            async for event in service.stream(
                ChatRequest(message="哪些地块绿地率低于 30%，要承担什么补建义务", user_id="u_demo"),
                trace_id="trace-api-4",
            )
        ]

    kinds = [event["event"] for event in events]
    assert kinds[0] == "started"
    assert kinds[-1] == "done"
    tools = [event for event in events if event["event"] == "tool"]
    assert {tool["name"] for tool in tools} == {"search_urban_policy", "query_spatial_metrics"}
    answer = next(event for event in events if event["event"] == "answer")
    assert answer["data"]["spatial"] is not None
    assert answer["data"]["evidences"]

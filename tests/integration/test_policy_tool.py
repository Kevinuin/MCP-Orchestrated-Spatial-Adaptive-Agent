"""End-to-end tests for ``search_urban_policy`` over a real stdio session."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from app.mcp.client import MCPClient, MCPServerConfig
from mosaa_contracts.tool import PolicyFilters, PolicySearchQuery, ToolErrorCode

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CORPUS = REPO_ROOT / "data" / "fixtures" / "urban_policy"
TRACE = "trace-f1-integration"


def _config(policy_dir: Path | None, *, timeout_s: float = 30.0) -> MCPServerConfig:
    env = dict(os.environ)
    if policy_dir is not None:
        env["MOSAA_POLICY_DIR"] = str(policy_dir)
    return MCPServerConfig(
        name="urban_policy",
        command=sys.executable,
        args=("-m", "mcp_servers.urban_policy"),
        cwd=REPO_ROOT,
        timeout_s=timeout_s,
        tool_allowlist=frozenset({"health", "search_urban_policy"}),
        env=env,
    )


async def _search(client: MCPClient, query: PolicySearchQuery):
    # Flat arguments per tool-contract §8.1.
    return await client.call_tool(
        "search_urban_policy",
        query.model_dump(mode="json", exclude_none=True),
        trace_id=TRACE,
    )


@pytest.mark.mcp
async def test_ac1_single_topic_hits_the_right_article() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await _search(client, PolicySearchQuery(query="绿地率不足的补建义务", top_k=3))

    assert outcome.ok is True, outcome.error
    data = outcome.data or {}
    evidences = data["evidences"]
    assert evidences, "expected at least one policy snippet"
    top = evidences[0]
    assert top["policy_id"] == "urban_green_space_2026"
    assert "第三条" in (top["section"] or "")
    assert "补建面积" in top["excerpt"]


@pytest.mark.mcp
async def test_ac2_jurisdiction_filter_never_leaks() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await _search(
            client,
            PolicySearchQuery(
                query="绿地率 补建",
                top_k=10,
                filters=PolicyFilters(jurisdiction="浦东新区"),
            ),
        )

    data = outcome.data or {}
    assert outcome.ok is True
    for evidence in data["evidences"]:
        assert evidence["jurisdiction"] == "浦东新区"
    # the fixture corpus has no 浦东 policy, so the honest answer is "nothing"
    assert data["evidences"] == []


@pytest.mark.mcp
async def test_ac3_citations_are_complete_and_resolvable() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await _search(client, PolicySearchQuery(query="更新单元 认定条件", top_k=5))

    evidences = (outcome.data or {})["evidences"]
    assert evidences
    for evidence in evidences:
        assert evidence["policy_id"]
        assert evidence["chunk_id"].startswith(evidence["policy_id"] + "_")
        assert evidence["doc_title"]
        assert evidence["excerpt"]
        assert len(evidence["excerpt"]) <= 800
        assert evidence["score_kind"] in {"bm25", "rrf", "rerank"}


@pytest.mark.mcp
async def test_ac4_no_match_is_success_not_fabrication() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        loose = await _search(client, PolicySearchQuery(query="充电桩补贴", top_k=3))
        strict = await _search(
            client, PolicySearchQuery(query="充电桩补贴", top_k=3, min_score=999.0)
        )

    assert loose.ok is True and strict.ok is True
    assert (strict.data or {})["evidences"] == []
    # the caller (F4) decides sufficiency; the tool never invents a citation
    for evidence in (loose.data or {})["evidences"]:
        assert evidence["excerpt"]


@pytest.mark.mcp
async def test_ac5_degraded_flag_is_honest() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await _search(client, PolicySearchQuery(query="补建义务", top_k=3))

    # This environment has no sentence-transformers, so the server must degrade.
    assert outcome.meta.degraded is True
    score_kind = (outcome.data or {})["evidences"][0]["score_kind"]
    assert score_kind in {"bm25", "rrf"}


@pytest.mark.mcp
async def test_ac8_truncation_reports_total() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await _search(client, PolicySearchQuery(query="绿地率", top_k=1))

    data = outcome.data or {}
    assert data["returned_count"] == 1
    assert data["total"] >= 2
    assert data["truncated"] is True
    assert outcome.meta.truncated is True


@pytest.mark.mcp
async def test_ac9_missing_corpus_is_unavailable(tmp_path: Path) -> None:
    async with MCPClient(_config(tmp_path / "absent")) as client:
        outcome = await _search(client, PolicySearchQuery(query="绿地率"))

    assert outcome.ok is False
    assert outcome.error is not None
    assert outcome.error.code is ToolErrorCode.POLICY_INDEX_UNAVAILABLE
    assert outcome.error.retryable is True


@pytest.mark.mcp
async def test_health_reports_index_capabilities() -> None:
    async with MCPClient(_config(FIXTURE_CORPUS)) as client:
        outcome = await client.call_tool("health", {}, trace_id=TRACE)

    data = outcome.data or {}
    assert outcome.ok is True
    assert data["status"] == "ready"
    assert data["docs"] == 3
    assert data["chunks"] >= 3
    assert data["policy_docs"] == 3
    assert data["tokenizer"] in {"jieba", "fallback"}
    assert data["index_version"].startswith("policy-")
    assert data["degraded"] is True  # no embedding/rerank model in this env

"""``urban_policy`` MCP server: policy index + ``search_urban_policy``.

The server owns the corpus and the retrieval kernel (``mosaa_core``); it never
imports ``app`` and never calls an LLM. Results are single-shot, deterministic
and carry an honest ``degraded`` flag when embeddings or reranking are missing.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_servers.common import (
    SourceName,
    configure_logging,
    contract_version,
    error_outcome,
    ok_outcome,
)
from mosaa_contracts.tool import (
    PolicyFilters,
    PolicySearchQuery,
    PolicySearchResult,
    ToolErrorCode,
)
from mosaa_core.index import IndexStats, PolicyCorpusUnavailable, PolicyIndex
from mosaa_core.rerank import Reranker, build_reranker
from mosaa_core.search import PolicySearcher
from mosaa_core.vector import build_embedder

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICY_DIR = REPO_ROOT / "knowledge" / "urban_policy"
SERVICE_NAME: SourceName = "urban_policy"

logger = configure_logging()
mcp = FastMCP(SERVICE_NAME)


@dataclass
class _PolicyState:
    index: PolicyIndex | None
    reranker: Reranker | None
    error: str | None


_state: _PolicyState | None = None
_state_lock = threading.Lock()


def policy_dir() -> Path:
    """Resolve the policy corpus directory, allowing an env override for tests."""
    return Path(os.environ.get("MOSAA_POLICY_DIR", str(DEFAULT_POLICY_DIR))).resolve()


def count_policy_documents(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    suffixes = {".md", ".markdown", ".txt", ".pdf", ".docx", ".html"}
    return sum(
        1 for path in directory.rglob("*") if path.is_file() and path.suffix.lower() in suffixes
    )


def policy_state() -> _PolicyState:
    """Build the index once per process; failures are remembered, not retried."""
    global _state
    if _state is not None:
        return _state
    with _state_lock:
        if _state is not None:
            return _state
        logger.info("policy_index_building dir=%s", policy_dir())
        try:
            embedder = build_embedder()
            index = PolicyIndex.build(policy_dir(), embedder=embedder)
            reranker = build_reranker()
            logger.info(
                "policy_index_ready docs=%s chunks=%s embedder=%s reranker=%s version=%s",
                index.stats.docs,
                index.stats.chunks,
                index.stats.has_embedder,
                reranker is not None,
                index.stats.index_version,
            )
            _state = _PolicyState(index=index, reranker=reranker, error=None)
        except PolicyCorpusUnavailable as exc:
            logger.warning("policy_index_unavailable reason=%s", exc)
            _state = _PolicyState(index=None, reranker=None, error=str(exc))
        return _state


def _stats(state: _PolicyState) -> IndexStats | None:
    return state.index.stats if state.index is not None else None


@mcp.tool(
    name="health",
    description=(
        "服务健康检查。"
        "何时用：客户端启动自检、确认政策索引是否就绪、查看是否会降级。"
        "何时不用：检索政策条文（用 search_urban_policy）。"
        "无需必填参数。"
        "返回 service、status、contract_version、policy_dir、policy_docs、docs、chunks、"
        "index_version、tokenizer、embedder、reranker、degraded、missing_metadata；"
        "status 不是 ready 时政策检索不可用。"
    ),
)
def health() -> dict[str, Any]:
    started = time.perf_counter()
    directory = policy_dir()
    state = policy_state()
    stats = _stats(state)
    status = "ready" if state.error is None else "unavailable"
    index_version: str | None = stats.index_version if stats else None
    embedder_ready = bool(stats and stats.has_embedder)
    reranker_ready = state.reranker is not None
    degraded = not (embedder_ready and reranker_ready)
    payload = {
        "service": SERVICE_NAME,
        "status": status,
        "contract_version": contract_version(),
        "policy_dir": str(directory),
        "policy_docs": count_policy_documents(directory),
        "docs": stats.docs if stats else 0,
        "chunks": stats.chunks if stats else 0,
        "index_version": index_version,
        "tokenizer": stats.tokenizer if stats else None,
        "embedder": embedder_ready,
        "reranker": reranker_ready,
        "degraded": degraded,
        "missing_metadata": stats.missing_metadata if stats else 0,
        "error": state.error,
    }
    logger.info("health_checked status=%s chunks=%s", status, payload["chunks"])
    return ok_outcome(
        payload,
        source=SERVICE_NAME,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        index_version=index_version,
        degraded=degraded,
    )


@mcp.tool(
    name="search_urban_policy",
    description=(
        "在空间治理政策库中检索条文片段，返回可回溯的证据（文件、章节、页码、生效期、辖区）。"
        "何时用：问规则、条件、义务、豁免、时限、适用范围等文本类问题。"
        "何时不用：问某地块的数值（用 query_spatial_metrics）；库中没有的话题不要编造。"
        "参数：query 为自然语言问句（1–500 字）；top_k 默认 5、最大 20；"
        "filters 支持 jurisdiction（中文辖区名）、doc_type（plan/regulation/guideline/other）、"
        "effective_after/effective_before（含当日）；min_score 只在同一 score_kind 内可比。"
        "返回 evidences（按分数降序，excerpt 为原文摘录）、returned_count、total、truncated、"
        "index_version；服务降级时 meta.degraded=true。"
    ),
)
def search_urban_policy(
    query: Annotated[str, Field(min_length=1, max_length=500)],
    top_k: Annotated[int, Field(ge=1, le=20)] = 5,
    filters: PolicyFilters | None = None,
    min_score: Annotated[float | None, Field(ge=0)] = None,
) -> dict[str, Any]:
    """Flat arguments, exactly as advertised in tool-contract §8.1."""
    started = time.perf_counter()
    try:
        validated = PolicySearchQuery(
            query=query, top_k=top_k, filters=filters, min_score=min_score
        )
    except ValueError as exc:
        return error_outcome(
            ToolErrorCode.INVALID_TOOL_ARGUMENTS,
            str(exc),
            source=SERVICE_NAME,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
        )

    state = policy_state()
    if state.index is None:
        return error_outcome(
            ToolErrorCode.POLICY_INDEX_UNAVAILABLE,
            state.error or "policy index is unavailable",
            source=SERVICE_NAME,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
        )

    searcher = PolicySearcher(state.index, reranker=state.reranker)
    result = searcher.search(validated)
    payload = PolicySearchResult(
        evidences=result.evidences,
        returned_count=len(result.evidences),
        total=result.total,
        truncated=result.truncated,
        index_version=result.index_version,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    logger.info(
        "policy_search completed hits=%s total=%s score_kind=%s degraded=%s query_hash=%s",
        payload.returned_count,
        payload.total,
        result.score_kind,
        result.degraded,
        _query_hash(validated.query),
    )
    return ok_outcome(
        payload.model_dump(mode="json"),
        source=SERVICE_NAME,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        index_version=result.index_version,
        truncated=result.truncated,
        degraded=result.degraded,
    )


def _query_hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def main() -> None:
    logger.info("starting service=%s transport=stdio", SERVICE_NAME)
    mcp.run()


if __name__ == "__main__":
    main()

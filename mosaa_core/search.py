"""Single-shot policy search: filter -> dual recall -> RRF -> optional rerank.

Deliberately stateless: no rewriting, no reflection, no LLM. Multi-hop belongs to
the orchestrator (F4); this module only guarantees that one query yields citable
evidence, an honest ``total`` and an honest degradation flag.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from mosaa_contracts.tool import PolicyEvidence, PolicyFilters, PolicySearchQuery
from mosaa_core.fusion import reciprocal_rank_fusion
from mosaa_core.index import PolicyIndex
from mosaa_core.policy import PolicyChunk
from mosaa_core.rerank import Reranker

MAX_EXCERPT_CHARS = 800
CANDIDATE_MULTIPLIER = 5
#: "bm25" = lexical only; "rrf" = fused lexical+dense; "rerank" = cross-encoder.
ScoreKind = Literal["bm25", "rrf", "rerank"]


@dataclass(frozen=True, slots=True)
class SearchResult:
    evidences: list[PolicyEvidence]
    total: int
    score_kind: ScoreKind
    degraded: bool
    truncated: bool
    index_version: str


class PolicySearcher:
    def __init__(
        self,
        index: PolicyIndex,
        *,
        reranker: Reranker | None = None,
        candidate_multiplier: int = CANDIDATE_MULTIPLIER,
    ) -> None:
        self._index = index
        self._reranker = reranker
        self._multiplier = max(1, candidate_multiplier)

    def search(self, query: PolicySearchQuery) -> SearchResult:
        top_k = query.top_k
        candidate_k = top_k * self._multiplier

        bm25_hits = self._index.bm25.search(query.query, top_k=candidate_k)
        vector_hits: list[tuple[PolicyChunk, float]] = []
        if self._index.vector is not None and self._index.embedder is not None:
            query_vector = self._index.embedder.embed([query.query])[0]
            vector_hits = self._index.vector.search(query_vector, top_k=candidate_k)

        bm25_hits = [hit for hit in bm25_hits if _matches(hit[0], query.filters)]
        vector_hits = [hit for hit in vector_hits if _matches(hit[0], query.filters)]

        if vector_hits:
            fused = reciprocal_rank_fusion([bm25_hits, vector_hits])
        else:
            fused = list(bm25_hits)

        if self._reranker is not None and fused:
            documents = [chunk.content for chunk, _ in fused]
            ranked = self._reranker.rerank(query.query, documents, top_n=min(top_k, len(documents)))
            candidates = [(fused[index][0], score) for index, score in ranked]
            score_kind: ScoreKind = "rerank"
        else:
            candidates = fused[:top_k]
            score_kind = "rrf" if vector_hits else "bm25"

        if query.min_score is not None:
            candidates = [(chunk, score) for chunk, score in candidates if score >= query.min_score]

        evidences: list[PolicyEvidence] = []
        excerpt_cut = False
        for chunk, score in candidates[:top_k]:
            excerpt = chunk.content[:MAX_EXCERPT_CHARS]
            excerpt_cut = excerpt_cut or len(chunk.content) > MAX_EXCERPT_CHARS
            evidences.append(
                PolicyEvidence(
                    policy_id=chunk.policy_id,
                    chunk_id=chunk.chunk_id,
                    doc_title=chunk.doc_title,
                    section=chunk.section,
                    page=chunk.page,
                    excerpt=excerpt,
                    effective_date=chunk.effective_date,
                    jurisdiction=chunk.jurisdiction,
                    score=float(score),
                    score_kind=score_kind,
                )
            )

        total = len(fused)
        degraded = self._index.vector is None or self._reranker is None
        return SearchResult(
            evidences=evidences,
            total=total,
            score_kind=score_kind,
            degraded=degraded,
            truncated=total > len(evidences) or excerpt_cut,
            index_version=self._index.stats.index_version,
        )


def _matches(chunk: PolicyChunk, filters: PolicyFilters | None) -> bool:
    if filters is None:
        return True
    if filters.jurisdiction is not None and chunk.jurisdiction != filters.jurisdiction:
        return False
    if filters.doc_type and chunk.doc_type not in filters.doc_type:
        return False
    if filters.effective_after is not None:
        if chunk.effective_date is None or chunk.effective_date < filters.effective_after:
            return False
    if filters.effective_before is not None:
        if chunk.effective_date is None or chunk.effective_date > filters.effective_before:
            return False
    return True

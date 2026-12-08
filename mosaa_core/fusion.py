"""Reciprocal Rank Fusion over heterogeneous ranked lists.

BM25 scores and cosine similarities live on different scales, so fusion uses
rank positions only: ``score(d) = sum(1 / (k + rank_i(d)))``.
"""

from __future__ import annotations

from mosaa_core.policy import PolicyChunk

DEFAULT_RRF_K = 60


def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[PolicyChunk, float]]],
    *,
    k: int = DEFAULT_RRF_K,
) -> list[tuple[PolicyChunk, float]]:
    if k <= 0:
        raise ValueError("k must be positive")

    scores: dict[str, float] = {}
    chunks: dict[str, PolicyChunk] = {}
    for ranked in ranked_lists:
        for position, (chunk, _) in enumerate(ranked, start=1):
            scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (k + position)
            chunks.setdefault(chunk.chunk_id, chunk)
    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return [(chunks[chunk_id], score) for chunk_id, score in ordered]

"""BM25 lexical index over policy chunks."""

from __future__ import annotations

from rank_bm25 import BM25Okapi

from mosaa_core.policy import PolicyChunk
from mosaa_core.tokenize import tokenize


class BM25Index:
    """Lexical recall: strong on policy numbers and exact terms (e.g. 补建义务).

    Section titles are indexed together with the body: in policy text the heading
    ("第三条 补建义务") often carries the query term, while the body only explains
    it. Evidence still quotes the body verbatim - only the index is enriched.
    """

    def __init__(self, chunks: list[PolicyChunk]) -> None:
        self._chunks = list(chunks)
        tokenized = [tokenize(_index_text(chunk)) for chunk in self._chunks]
        self._bm25 = BM25Okapi(tokenized) if tokenized else None

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, query: str, *, top_k: int) -> list[tuple[PolicyChunk, float]]:
        if self._bm25 is None or not self._chunks or top_k <= 0:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(
            range(len(scores)),
            key=lambda index: (-float(scores[index]), self._chunks[index].chunk_id),
        )[:top_k]
        return [(self._chunks[index], float(scores[index])) for index in ranked]


def _index_text(chunk: PolicyChunk) -> str:
    """Index title + section + body, repeating the headings to weight them.

    Policy questions usually quote the heading ("补建义务", "认定条件"), while the
    bodies of every document mention the same generic terms. Repeating headings
    gives them the weight a human reader would give them.
    """
    parts = [chunk.doc_title, chunk.doc_title]
    if chunk.section and chunk.section != "body":
        parts.extend([chunk.section, chunk.section])
    parts.append(chunk.content)
    return "\n".join(parts)

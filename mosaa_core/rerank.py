"""Optional cross-encoder reranking.

Kept behind a protocol so tests can inject a deterministic fake and so a machine
without ``sentence-transformers`` still runs the server (BM25/RRF degradation).
"""

from __future__ import annotations

from typing import Protocol


class Reranker(Protocol):
    def rerank(self, query: str, documents: list[str], *, top_n: int) -> list[tuple[int, float]]:
        """Return ``(original_index, score)`` ordered by score descending."""


class CrossEncoderReranker:
    """Lazy wrapper around ``sentence_transformers.CrossEncoder``."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        self._model_name = model_name
        self._model = None

    def _load(self):  # pragma: no cover - optional heavy path
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self._model_name)
        return self._model

    def rerank(
        self, query: str, documents: list[str], *, top_n: int
    ) -> list[tuple[int, float]]:  # pragma: no cover - optional heavy path
        if not documents or top_n <= 0:
            return []
        model = self._load()
        scores = model.predict([(query, document) for document in documents])
        ranked = sorted(
            enumerate(float(score) for score in scores),
            key=lambda item: (-item[1], item[0]),
        )
        return ranked[: min(top_n, len(ranked))]


def build_reranker(model_name: str = "BAAI/bge-reranker-base") -> Reranker | None:
    """Return a reranker only when the optional dependency is importable."""
    try:  # pragma: no cover - depends on the optional extra
        import sentence_transformers  # noqa: F401
    except ImportError:  # pragma: no cover
        return None
    return CrossEncoderReranker(model_name)

"""Dense recall: an embedder protocol plus an in-memory cosine index.

The server runs on one machine with a small corpus; in-memory is enough and it
keeps the degradation story simple (no embedder -> no vector index at all).
"""

from __future__ import annotations

import math
from typing import Protocol

from mosaa_core.policy import PolicyChunk


class Embedder(Protocol):
    """Anything that can turn text into fixed-length vectors."""

    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


class MemoryVectorIndex:
    """Exhaustive cosine search; fine for thousands of chunks."""

    def __init__(self, chunks: list[PolicyChunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunk/vector length mismatch")
        self._chunks = list(chunks)
        self._vectors = list(vectors)

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, query_vector: list[float], *, top_k: int) -> list[tuple[PolicyChunk, float]]:
        if top_k <= 0:
            return []
        scored = [
            (chunk, cosine(query_vector, vector))
            for chunk, vector in zip(self._chunks, self._vectors, strict=False)
        ]
        scored.sort(key=lambda item: (-item[1], item[0].chunk_id))
        return scored[:top_k]


def build_embedder(model_name: str = "BAAI/bge-small-zh-v1.5") -> Embedder | None:
    """Return a sentence-transformers embedder, or ``None`` when unavailable."""
    try:  # pragma: no cover - depends on the optional extra
        from sentence_transformers import SentenceTransformer
    except ImportError:  # pragma: no cover
        return None

    class _STEmbedder:  # pragma: no cover - heavy optional path
        def __init__(self) -> None:
            self._model = SentenceTransformer(model_name)
            self.dim = int(self._model.get_sentence_embedding_dimension())

        def embed(self, texts: list[str]) -> list[list[float]]:
            vectors = self._model.encode(texts, normalize_embeddings=True)
            return [list(map(float, vector)) for vector in vectors]

    try:  # pragma: no cover
        return _STEmbedder()
    except Exception:
        return None

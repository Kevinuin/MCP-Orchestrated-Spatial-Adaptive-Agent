"""Unit tests for index building: stats, dedupe, stability, versioning."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from mosaa_core.index import PolicyCorpusUnavailable, PolicyIndex
from mosaa_core.vector import MemoryVectorIndex

POLICY_A = """---
doc_type: regulation
jurisdiction: 上海市
effective_date: 2026-01-01
---

# 绿地政策

## 第三条 补建义务

补建面积 = (规定下限 - 实际绿地率) × 用地面积。
"""

POLICY_B = """---
doc_type: plan
jurisdiction: 杨浦区
effective_date: 2026-03-01
---

# 更新单元

## 第二条 认定条件

单元内平均绿地率低于 30%。
"""


class HashEmbedder:
    """Deterministic toy embedder: token hashing, no model download."""

    dim = 32

    def embed(self, texts: list[str]) -> list[list[float]]:
        from mosaa_core.tokenize import tokenize

        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self.dim
            for token in tokenize(text):
                bucket = int(hashlib.sha1(token.encode()).hexdigest()[:8], 16) % self.dim
                vector[bucket] += 1.0
            vectors.append(vector)
        return vectors


def _corpus(tmp_path: Path) -> Path:
    root = tmp_path / "policies"
    root.mkdir()
    (root / "green_space.md").write_text(POLICY_A, encoding="utf-8")
    (root / "renewal.md").write_text(POLICY_B, encoding="utf-8")
    return root


def test_build_reports_stats(tmp_path: Path) -> None:
    index = PolicyIndex.build(_corpus(tmp_path))
    assert index.stats.docs == 2
    assert index.stats.chunks == len(index.chunks) == 2
    assert index.stats.deduped == 0
    assert index.stats.missing_metadata == 0
    assert index.stats.has_embedder is False
    assert index.vector is None
    assert index.stats.index_version.startswith("policy-")


def test_build_with_embedder_creates_vector_index(tmp_path: Path) -> None:
    index = PolicyIndex.build(_corpus(tmp_path), embedder=HashEmbedder())
    assert index.stats.has_embedder is True
    assert isinstance(index.vector, MemoryVectorIndex)
    assert len(index.vector) == len(index.chunks)


def test_duplicate_chunks_are_dropped(tmp_path: Path) -> None:
    root = tmp_path / "dup"
    root.mkdir()
    duplicated = (
        POLICY_A + "\n## 第三条 补建义务\n\n补建面积 = (规定下限 - 实际绿地率) × 用地面积。\n"
    )
    (root / "dup.md").write_text(duplicated, encoding="utf-8")

    index = PolicyIndex.build(root)
    assert index.stats.deduped == 1
    assert len(index.chunks) == 1
    assert index.chunks[0].section == "第三条 补建义务"


def test_index_version_is_content_sensitive(tmp_path: Path) -> None:
    root = _corpus(tmp_path)
    first = PolicyIndex.build(root).stats.index_version
    second = PolicyIndex.build(root).stats.index_version
    assert first == second

    (root / "green_space.md").write_text(POLICY_A + "\n补充一句。\n", encoding="utf-8")
    third = PolicyIndex.build(root).stats.index_version
    assert third != first


def test_missing_or_empty_corpus_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(PolicyCorpusUnavailable):
        PolicyIndex.build(tmp_path / "absent")

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(PolicyCorpusUnavailable):
        PolicyIndex.build(empty)

    unsupported = tmp_path / "unsupported"
    unsupported.mkdir()
    (unsupported / "image.png").write_bytes(b"not a policy")
    with pytest.raises(PolicyCorpusUnavailable):
        PolicyIndex.build(unsupported)

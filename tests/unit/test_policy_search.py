"""Unit tests for single-shot policy search (fake embedder/reranker)."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pytest

from mosaa_contracts.tool import PolicyFilters, PolicySearchQuery
from mosaa_core.index import PolicyIndex
from mosaa_core.search import MAX_EXCERPT_CHARS, PolicySearcher

POLICY_GREEN = """---
doc_type: regulation
jurisdiction: 上海市
effective_date: 2026-01-01
---

# 绿地政策

## 第三条 补建义务

补建面积 = (规定下限 - 实际绿地率) × 用地面积。绿地率低于 30% 的居住用地须承担补建义务。
"""

POLICY_RENEWAL = """---
doc_type: plan
jurisdiction: 杨浦区
effective_date: 2026-03-01
---

# 更新单元

## 第二条 认定条件

单元内平均绿地率低于 30%，且用地面积不小于 5000 平方米。
"""

POLICY_GUIDE = """---
doc_type: guideline
jurisdiction: 上海市
effective_date: 2025-09-01
---

# 数据口径

## 第二条 定义

绿地率是绿地面积与用地面积之比，以小数比例表示。
"""


class HashEmbedder:
    dim = 64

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


class OverlapReranker:
    """Deterministic fake: score = number of shared characters with the query."""

    def rerank(self, query: str, documents: list[str], *, top_n: int) -> list[tuple[int, float]]:
        shared = [len(set(query) & set(document)) for document in documents]
        order = sorted(range(len(documents)), key=lambda index: (-shared[index], index))
        return [(index, float(shared[index])) for index in order[:top_n]]


def _index(tmp_path: Path, *, embedder=None) -> PolicyIndex:
    root = tmp_path / "policies"
    root.mkdir()
    (root / "green.md").write_text(POLICY_GREEN, encoding="utf-8")
    (root / "renewal.md").write_text(POLICY_RENEWAL, encoding="utf-8")
    (root / "guide.md").write_text(POLICY_GUIDE, encoding="utf-8")
    return PolicyIndex.build(root, embedder=embedder)


def _chunk_ids(result) -> list[str]:
    return [evidence.chunk_id for evidence in result.evidences]


def test_bm25_only_is_marked_degraded(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(PolicySearchQuery(query="补建面积 绿地率"))

    assert result.score_kind == "bm25"
    assert result.degraded is True
    assert result.evidences[0].policy_id == "green"
    assert result.evidences[0].section == "第三条 补建义务"
    assert result.evidences[0].excerpt


def test_vector_without_reranker_uses_rrf(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path, embedder=HashEmbedder()))
    result = searcher.search(PolicySearchQuery(query="补建面积 绿地率"))

    assert result.score_kind == "rrf"
    assert result.degraded is True
    assert result.evidences[0].policy_id == "green"


def test_full_stack_uses_rerank_and_is_not_degraded(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path, embedder=HashEmbedder()), reranker=OverlapReranker())
    result = searcher.search(PolicySearchQuery(query="补建面积 绿地率"))

    assert result.score_kind == "rerank"
    assert result.degraded is False
    assert result.evidences[0].policy_id == "green"


def test_jurisdiction_filter_never_leaks(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(
        PolicySearchQuery(
            query="绿地率 补建",
            filters=PolicyFilters(jurisdiction="杨浦区"),
            top_k=10,
        )
    )
    assert result.evidences
    assert {evidence.jurisdiction for evidence in result.evidences} == {"杨浦区"}


def test_effective_date_filter_excludes_missing_dates(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(
        PolicySearchQuery(
            query="绿地率",
            filters=PolicyFilters(effective_after=date(2026, 2, 1)),
            top_k=10,
        )
    )
    assert result.evidences
    assert all(
        evidence.effective_date is not None and evidence.effective_date >= date(2026, 2, 1)
        for evidence in result.evidences
    )
    assert {evidence.policy_id for evidence in result.evidences} == {"renewal"}


def test_doc_type_filter(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(
        PolicySearchQuery(query="绿地率", filters=PolicyFilters(doc_type=["guideline"]), top_k=10)
    )
    assert {evidence.policy_id for evidence in result.evidences} == {"guide"}


def test_min_score_filters_weak_hits(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    unfiltered = searcher.search(PolicySearchQuery(query="补建面积", top_k=10))
    assert unfiltered.evidences

    threshold = max(evidence.score for evidence in unfiltered.evidences) + 1.0
    filtered = searcher.search(PolicySearchQuery(query="补建面积", min_score=threshold, top_k=10))
    assert filtered.evidences == []


def test_truncation_reports_total(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(PolicySearchQuery(query="绿地率", top_k=1))
    assert len(result.evidences) == 1
    assert result.total >= 2
    assert result.truncated is True


def test_ordering_is_stable_and_excerpts_bounded(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path, embedder=HashEmbedder()))
    first = searcher.search(PolicySearchQuery(query="绿地率", top_k=3))
    second = searcher.search(PolicySearchQuery(query="绿地率", top_k=3))

    assert _chunk_ids(first) == _chunk_ids(second)
    assert all(len(evidence.excerpt) <= MAX_EXCERPT_CHARS for evidence in first.evidences)
    scores = [evidence.score for evidence in first.evidences]
    assert scores == sorted(scores, reverse=True)


def test_empty_query_result_is_not_an_error(tmp_path: Path) -> None:
    searcher = PolicySearcher(_index(tmp_path))
    result = searcher.search(PolicySearchQuery(query="充电桩补贴"))
    # BM25 always returns ranked chunks; the contract forbids inventing an answer,
    # so the caller decides sufficiency. Here we only assert the shape is honest.
    assert result.total >= 0
    assert len(result.evidences) <= 5
    assert all(evidence.excerpt for evidence in result.evidences)


def test_search_requires_positive_top_k() -> None:
    with pytest.raises(Exception):
        PolicySearchQuery(query="x", top_k=0)

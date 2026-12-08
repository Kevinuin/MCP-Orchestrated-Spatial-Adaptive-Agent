"""Build an in-memory policy index from a directory of Markdown policy files."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from mosaa_core.bm25 import BM25Index
from mosaa_core.chunking import chunk_policy
from mosaa_core.policy import SUPPORTED_SUFFIXES, PolicyChunk, parse_policy_file
from mosaa_core.textnorm import dedupe_key
from mosaa_core.tokenize import tokenizer_name
from mosaa_core.vector import Embedder, MemoryVectorIndex

KERNEL_VERSION = "f1-v1"


class PolicyCorpusUnavailable(RuntimeError):
    """The corpus directory is missing, empty, or produced no chunks."""


@dataclass(frozen=True, slots=True)
class IndexStats:
    docs: int
    chunks: int
    deduped: int
    skipped_files: int
    missing_metadata: int
    tokenizer: str
    has_embedder: bool
    index_version: str


class PolicyIndex:
    """Chunks + lexical index + optional dense index + provenance stats."""

    def __init__(
        self,
        chunks: list[PolicyChunk],
        stats: IndexStats,
        bm25: BM25Index,
        vector: MemoryVectorIndex | None,
        embedder: Embedder | None,
    ) -> None:
        self.chunks = chunks
        self.stats = stats
        self.bm25 = bm25
        self.vector = vector
        self.embedder = embedder

    @classmethod
    def build(cls, directory: Path, *, embedder: Embedder | None = None) -> PolicyIndex:
        if not directory.is_dir():
            raise PolicyCorpusUnavailable(f"policy directory not found: {directory}")

        files = sorted(
            path
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
        )
        skipped = sum(
            1
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() not in SUPPORTED_SUFFIXES
        )
        if not files:
            raise PolicyCorpusUnavailable(f"no supported policy files under {directory}")

        chunks: list[PolicyChunk] = []
        seen: set[str] = set()
        deduped = 0
        missing_metadata = 0
        digests: list[str] = []
        docs = 0

        for path in files:
            meta, body, warnings = parse_policy_file(path, root=directory)
            relpath = path.relative_to(directory).as_posix()
            if warnings:
                missing_metadata += 1
            digests.append(f"{relpath}:{_sha256_bytes(path)}")
            file_chunks = chunk_policy(meta, body, source_relpath=relpath)
            if file_chunks:
                docs += 1
            for chunk in file_chunks:
                key = f"{chunk.policy_id}|{chunk.section}|{dedupe_key(chunk.content)}"
                if key in seen:
                    deduped += 1
                    continue
                seen.add(key)
                chunks.append(chunk)

        if not chunks:
            raise PolicyCorpusUnavailable(f"policy corpus produced no chunks: {directory}")

        bm25 = BM25Index(chunks)
        vector: MemoryVectorIndex | None = None
        if embedder is not None:
            vectors = embedder.embed([chunk.content for chunk in chunks])
            vector = MemoryVectorIndex(chunks, vectors)

        stats = IndexStats(
            docs=docs,
            chunks=len(chunks),
            deduped=deduped,
            skipped_files=skipped,
            missing_metadata=missing_metadata,
            tokenizer=tokenizer_name(),
            has_embedder=embedder is not None,
            index_version=_index_version(digests),
        )
        return cls(chunks=chunks, stats=stats, bm25=bm25, vector=vector, embedder=embedder)


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _index_version(digests: list[str]) -> str:
    payload = KERNEL_VERSION + "|" + "|".join(sorted(digests))
    return "policy-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]

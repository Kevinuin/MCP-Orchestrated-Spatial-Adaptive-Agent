"""Heading-aware chunking with sliding windows.

Chunks never cross section or file boundaries: a chunk must be quotable as
continuous source text, otherwise a citation points at something that does not
exist in the document.
"""

from __future__ import annotations

import re

from mosaa_core.policy import PolicyChunk, PolicyMeta
from mosaa_core.textnorm import normalize_text

MAX_CHUNK_CHARS = 500
OVERLAP_CHARS = 60
BODY_SECTION = "body"

_HEADING = re.compile(r"^#{1,3}\s+(.*)$")


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split on ``#``/``##``/``###`` headings, keeping the nearest heading name."""
    sections: list[tuple[str, str]] = []
    current = BODY_SECTION
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        body = "\n".join(buffer).strip("\n")
        if body.strip():
            sections.append((current, body))
        buffer = []

    for line in text.split("\n"):
        heading = _HEADING.match(line.strip())
        if heading:
            flush()
            current = heading.group(1).strip() or BODY_SECTION
        else:
            buffer.append(line)
    flush()
    return sections or [(BODY_SECTION, text)]


def window(text: str, size: int = MAX_CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Fixed-size sliding windows; the tail is kept even when shorter than ``size``."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]
    pieces: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        pieces.append(cleaned[start:end])
        if end == len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_policy(
    meta: PolicyMeta,
    body: str,
    *,
    source_relpath: str,
    page: int | None = None,
) -> list[PolicyChunk]:
    """Turn one parsed document into chunks with stable, file-local ids."""
    chunks: list[PolicyChunk] = []
    index = 0
    for section, text in split_sections(body):
        for piece in window(text):
            content = normalize_text(piece)
            if not content:
                continue
            chunks.append(
                PolicyChunk(
                    policy_id=meta.policy_id,
                    chunk_id=f"{meta.policy_id}_{index:02d}",
                    doc_title=meta.doc_title,
                    section=section,
                    page=page,
                    content=content,
                    policy_version=meta.policy_version,
                    effective_date=meta.effective_date,
                    jurisdiction=meta.jurisdiction,
                    doc_type=meta.doc_type,
                    source_relpath=source_relpath,
                )
            )
            index += 1
    return chunks

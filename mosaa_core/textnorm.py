"""Text normalisation helpers shared by chunking and indexing."""

from __future__ import annotations

import re

_INLINE_SPACE = re.compile(r"[ \t\u3000]+")
_BLANK_RUN = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """Trim per line, collapse horizontal whitespace, cap blank runs at one."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    collapsed = "\n".join(_INLINE_SPACE.sub(" ", line).strip() for line in lines)
    return _BLANK_RUN.sub("\n\n", collapsed).strip()


def dedupe_key(text: str) -> str:
    """Whitespace-insensitive identity, so reflowed duplicates collapse."""
    return re.sub(r"\s+", " ", text).strip()

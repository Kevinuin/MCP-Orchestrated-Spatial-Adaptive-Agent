"""Chinese-aware tokenisation with a deterministic fallback.

``jieba`` is a project dependency, but the kernel must still work (in a degraded,
explicitly reported way) on machines where it is missing. The fallback splits
CJK into single characters plus bigrams, which keeps BM25 usable without a
dictionary and, more importantly, keeps results reproducible.
"""

from __future__ import annotations

import re

try:  # pragma: no cover - exercised implicitly by the installed environment
    import jieba

    _JIEBA_AVAILABLE = True
except ImportError:  # pragma: no cover - only on minimal installs
    jieba = None  # type: ignore[assignment]
    _JIEBA_AVAILABLE = False

_CJK = re.compile(r"[\u4e00-\u9fff]")
_LATIN = re.compile(r"[a-z0-9]+")
_BACKEND = "jieba" if _JIEBA_AVAILABLE else "fallback"


def tokenizer_name() -> str:
    """Return the backend actually in use, for health reporting."""
    return _BACKEND


def tokenize(text: str) -> list[str]:
    """Tokenise ``text``; punctuation and whitespace are dropped."""
    lowered = text.lower()
    if _JIEBA_AVAILABLE:
        return [token for token in jieba.cut(lowered) if token.strip()]

    tokens: list[str] = []
    for segment in _LATIN.findall(lowered):
        tokens.append(segment)
    cjk_chars = _CJK.findall(lowered)
    tokens.extend(cjk_chars)
    tokens.extend(cjk_chars[index] + cjk_chars[index + 1] for index in range(len(cjk_chars) - 1))
    return tokens

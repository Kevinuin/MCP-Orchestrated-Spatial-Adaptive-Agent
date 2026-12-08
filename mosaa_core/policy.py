"""Policy document metadata and chunk model.

Front matter is a deliberately tiny YAML subset (``key: value`` lines between
``---`` fences): no dependency, no surprises. Unknown keys are kept so the corpus
checker can report typos instead of silently dropping them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

SUPPORTED_SUFFIXES = frozenset({".md", ".markdown", ".txt"})
DOC_TYPES = frozenset({"plan", "regulation", "guideline", "other"})
DEFAULT_DOC_TYPE = "other"
DEFAULT_POLICY_VERSION = "v1"


@dataclass(frozen=True, slots=True)
class PolicyMeta:
    """Everything that identifies a policy file, independent of its text."""

    policy_id: str
    doc_title: str
    doc_type: str = DEFAULT_DOC_TYPE
    jurisdiction: str | None = None
    effective_date: date | None = None
    policy_version: str = DEFAULT_POLICY_VERSION
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PolicyChunk:
    """One citable snippet; mirrors ``PolicyEvidence`` minus score fields."""

    policy_id: str
    chunk_id: str
    doc_title: str
    section: str | None
    page: int | None
    content: str
    policy_version: str
    effective_date: date | None
    jurisdiction: str | None
    doc_type: str
    source_relpath: str


class PolicyParseError(ValueError):
    """Raised when a file cannot be turned into chunks at all."""


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split ``---`` front matter from the body; unterminated fences are body."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, normalized

    closing: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            closing = index
            break
    if closing is None:
        return {}, normalized

    meta: dict[str, str] = {}
    for line in lines[1:closing]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if not key:
            continue
        meta[key] = value.strip().strip('"').strip("'")
    body = "\n".join(lines[closing + 1 :])
    return meta, body


def parse_policy_file(path: Path, *, root: Path | None = None) -> tuple[PolicyMeta, str, list[str]]:
    """Parse one file into ``(meta, body, warnings)``; never raises for bad metadata."""
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:  # pragma: no cover - filesystem race
        raise PolicyParseError(f"cannot read {path.name}: {exc}") from exc

    raw_meta, body = parse_front_matter(raw)
    warnings: list[str] = []

    doc_type = raw_meta.get("doc_type", DEFAULT_DOC_TYPE).lower()
    if doc_type not in DOC_TYPES:
        warnings.append(f"{path.name}: unknown doc_type {doc_type!r}, using 'other'")
        doc_type = DEFAULT_DOC_TYPE

    effective_date: date | None = None
    raw_date = raw_meta.get("effective_date", "").strip()
    if raw_date:
        try:
            effective_date = date.fromisoformat(raw_date)
        except ValueError:
            warnings.append(f"{path.name}: invalid effective_date {raw_date!r}")
    else:
        warnings.append(f"{path.name}: missing effective_date")

    jurisdiction = raw_meta.get("jurisdiction") or None
    if jurisdiction is None:
        warnings.append(f"{path.name}: missing jurisdiction")

    known = {"doc_type", "jurisdiction", "effective_date", "policy_version", "policy_id"}
    declared_id = raw_meta.get("policy_id", "").strip()
    if declared_id and declared_id != path.stem:
        warnings.append(
            f"{path.name}: front-matter policy_id {declared_id!r} differs from file stem; using stem"
        )
    extra = {key: value for key, value in raw_meta.items() if key not in known}

    meta = PolicyMeta(
        policy_id=path.stem,
        doc_title=_title(body) or path.stem,
        doc_type=doc_type,
        jurisdiction=jurisdiction,
        effective_date=effective_date,
        policy_version=raw_meta.get("policy_version") or DEFAULT_POLICY_VERSION,
        extra=extra,
    )
    return meta, body, warnings


def _title(body: str) -> str:
    for line in body.split("\n"):
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
        if stripped and not stripped.startswith("#"):
            break
    return ""

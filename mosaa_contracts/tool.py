"""MCP tool contract: descriptors, envelopes and the two M1 tool schemas.

See specs/shared/tool-contract.md. Shapes only; no transport code lives here so
that both the client (app side) and the servers can depend on this package
without depending on each other.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mosaa_contracts.errors import ERROR_SPECS, ToolErrorCode

CONTRACT_VERSION = "1.2.0"

TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_]{2,63}$"
SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"

#: Decision tool-Q1 (2026-12-07): M1 only ships the rerank score kind. The
#: remaining kinds stay in the schema for forward compatibility, but a server
#: must not emit them until the contract version says otherwise.
ENABLED_SCORE_KINDS: frozenset[str] = frozenset({"rerank"})

Source = Literal["urban_policy", "spatial_metrics"]
ScoreKind = Literal["rrf", "rerank", "bm25"]
DocType = Literal["plan", "regulation", "guideline", "other"]


class Risk(StrEnum):
    """Risk level; ``read`` tools are the only ones M1 may expose."""

    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"
    EXTERNAL = "external"


class ToolDescriptor(BaseModel):
    """One entry of ``tools/list``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=TOOL_NAME_PATTERN)
    title: str | None = Field(default=None, max_length=80)
    description: str = Field(min_length=20, max_length=2000)
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    risk: Risk
    idempotent: bool
    timeout_s: float = Field(ge=1, le=60)
    schema_version: str = Field(pattern=SEMVER_PATTERN)
    tags: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _validate(self) -> ToolDescriptor:
        for field_name in ("input_schema", "output_schema"):
            schema = getattr(self, field_name)
            if schema.get("type") != "object":
                raise ValueError(f"{field_name} must be a JSON Schema object")
        if self.risk is Risk.READ and not self.idempotent:
            raise ValueError("read tools must be idempotent; otherwise clients cannot retry")
        return self


class InvocationMeta(BaseModel):
    """Cross-process metadata that must survive the trip to the server."""

    model_config = ConfigDict(extra="forbid")

    trace_id: str = Field(min_length=8, max_length=64)
    caller: Literal["app", "cli", "test"] = "app"
    schema_version: str = Field(pattern=SEMVER_PATTERN)
    requested_at: datetime | None = None


class ToolInvocation(BaseModel):
    """One ``tools/call`` request as seen by the server."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(pattern=TOOL_NAME_PATTERN)
    arguments: dict[str, Any]
    meta: InvocationMeta


class ToolError(BaseModel):
    """Failure branch of :class:`ToolOutcome`."""

    model_config = ConfigDict(extra="forbid")

    code: ToolErrorCode
    message: str = Field(min_length=1, max_length=500)
    retryable: bool
    details: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _validate(self) -> ToolError:
        expected = ERROR_SPECS[self.code].retryable
        if self.retryable is not expected:
            raise ValueError(
                f"{self.code.value} is retryable={expected} per the error table; "
                f"got retryable={self.retryable}"
            )
        return self


class ToolOutcomeMeta(BaseModel):
    """Provenance of one outcome; ``source`` must match the owning server."""

    model_config = ConfigDict(extra="forbid")

    latency_ms: float = Field(ge=0)
    source: Source
    schema_version: str = Field(pattern=SEMVER_PATTERN)
    index_version: str | None = None
    dataset_version: str | None = None
    truncated: bool = False
    degraded: bool = Field(
        default=False,
        description=(
            "True when the tool answered with reduced capability, e.g. BM25-only "
            "retrieval because no embedding model is installed. Score kinds are "
            "only comparable within the same run when this is false."
        ),
    )
    retry_count: int = Field(default=0, ge=0)


class ToolOutcome(BaseModel):
    """The only success/failure shape a tool may return.

    ``ok`` and ``error`` are mutually exclusive: partial success is not
    representable on purpose.
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None
    meta: ToolOutcomeMeta

    @model_validator(mode="after")
    def _validate(self) -> ToolOutcome:
        if self.ok and self.error is not None:
            raise ValueError("ok=true must not carry an error")
        if self.ok and self.data is None:
            raise ValueError("ok=true must carry data")
        if not self.ok and self.error is None:
            raise ValueError("ok=false must carry an error")
        if not self.ok and self.data is not None:
            raise ValueError("ok=false must not carry data")
        return self


class PolicyEvidence(BaseModel):
    """One citable policy snippet. ``excerpt`` is verbatim source text."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=3, max_length=64)
    chunk_id: str = Field(min_length=3, max_length=128)
    doc_title: str = Field(min_length=1, max_length=200)
    section: str | None = Field(default=None, max_length=200)
    page: int | None = Field(default=None, ge=1)
    excerpt: str = Field(min_length=1, max_length=800)
    effective_date: date | None = None
    jurisdiction: str | None = Field(default=None, max_length=32)
    score: float = Field(ge=0)
    score_kind: ScoreKind


class PolicyFilters(BaseModel):
    """Optional narrowing for policy search; all conditions are AND-ed."""

    model_config = ConfigDict(extra="forbid")

    jurisdiction: str | None = Field(default=None, min_length=2, max_length=32)
    doc_type: list[DocType] = Field(default_factory=list, max_length=4)
    effective_after: date | None = None
    effective_before: date | None = None

    @model_validator(mode="after")
    def _validate(self) -> PolicyFilters:
        if (
            self.effective_after is not None
            and self.effective_before is not None
            and self.effective_after > self.effective_before
        ):
            raise ValueError("effective_after must be <= effective_before")
        return self


class PolicySearchQuery(BaseModel):
    """Arguments of the ``search_urban_policy`` MCP tool."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    filters: PolicyFilters | None = None
    min_score: float | None = Field(default=None, ge=0)


class PolicySearchResult(BaseModel):
    """Result of ``search_urban_policy``; ordering is part of the contract."""

    model_config = ConfigDict(extra="forbid")

    evidences: list[PolicyEvidence] = Field(default_factory=list, max_length=20)
    returned_count: int = Field(ge=0)
    total: int = Field(ge=0)
    truncated: bool = False
    index_version: str = Field(min_length=1, max_length=64)
    elapsed_ms: float = Field(ge=0)

    @model_validator(mode="after")
    def _validate(self) -> PolicySearchResult:
        if self.returned_count != len(self.evidences):
            raise ValueError(
                f"returned_count ({self.returned_count}) must equal len(evidences) "
                f"({len(self.evidences)})"
            )
        if self.total < self.returned_count:
            raise ValueError("total cannot be smaller than returned_count")
        if self.truncated != (self.total > self.returned_count):
            raise ValueError("truncated must be exactly total > returned_count")
        scores = [evidence.score for evidence in self.evidences]
        if scores != sorted(scores, reverse=True):
            raise ValueError("evidences must be ordered by score descending")
        return self

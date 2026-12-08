"""Chat request/response and action-proposal schemas."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.enums import IntentLabel, QueryComplexity, RetrievalStrategy, ToolRisk
from app.schemas.common import LatencyBreakdown, TokenUsage
from app.schemas.retrieval import Citation


class EvidenceOut(BaseModel):
    """One citable policy snippet, shaped for the UI (F5)."""

    policy_id: str
    doc_title: str
    section: str | None = None
    page: int | None = None
    excerpt: str
    effective_date: date | None = None
    jurisdiction: str | None = None
    score: float
    score_kind: str


class SpatialFactOut(BaseModel):
    plot_id: str
    district: str
    area_m2: float
    green_ratio: float
    far: float
    land_use: str
    as_of: date
    dataset_version: str


class SpatialResultOut(BaseModel):
    rows: list[SpatialFactOut] = Field(default_factory=list)
    matched_count: int = 0
    returned_count: int = 0
    truncated: bool = False
    dataset_version: str
    as_of: date


class ReflectionOut(BaseModel):
    status: str
    action: str
    reasons: list[str] = Field(default_factory=list)
    missing_aspects: list[str] = Field(default_factory=list)
    attempt: int = 0


class ToolTraceOut(BaseModel):
    name: str
    success: bool
    error: str | None = None
    summary: str = ""
    degraded: bool = False


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system", "tool"]
    content: str
    name: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)
    user_id: str = Field(default="anonymous", min_length=1, max_length=64)
    stream: bool = False
    confirm_action_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class ActionProposal(BaseModel):
    action_id: str
    tool_name: str
    arguments: dict[str, Any]
    risk: ToolRisk
    summary: str


class ChatResponse(BaseModel):
    answer: str
    session_id: str
    trace_id: str
    intent: IntentLabel | None = None
    complexity: QueryComplexity | None = None
    strategy: RetrievalStrategy | None = None
    citations: list[Citation] = Field(default_factory=list)
    pending_action: ActionProposal | None = None
    refused: bool = False
    error_code: str | None = None
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    latency: LatencyBreakdown = Field(default_factory=LatencyBreakdown)
    # F5 additive fields; every one of them has a safe default so older clients
    # (and older payloads) keep validating unchanged.
    capabilities: list[str] = Field(default_factory=list)
    capability_rationale: str = ""
    evidences: list[EvidenceOut] = Field(default_factory=list)
    spatial: SpatialResultOut | None = None
    reflection: ReflectionOut | None = None
    tools: list[ToolTraceOut] = Field(default_factory=list)
    degraded: bool = False
    index_version: str | None = None

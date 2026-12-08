"""Agent planning, intent, complexity and tool-result schemas."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import IntentLabel, QueryComplexity, RetrievalStrategy, ToolRisk


class ReflectionStatus(StrEnum):
    """Why the reflector did or did not accept the collected evidence."""

    SUFFICIENT = "sufficient"
    EMPTY = "empty"
    UNSUPPORTED = "unsupported"
    OUT_OF_SCOPE = "out_of_scope"
    TOOL_UNAVAILABLE = "tool_unavailable"


class ReflectionAction(StrEnum):
    CONTINUE = "continue"
    RETRY = "retry"
    REPLAN = "replan"
    REFUSE = "refuse"


class ReflectionVerdict(BaseModel):
    status: ReflectionStatus
    action: ReflectionAction
    reasons: list[str] = Field(default_factory=list)
    missing_aspects: list[str] = Field(default_factory=list)
    attempt: int = 0


class IntentResult(BaseModel):
    label: IntentLabel
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = ""
    prompt_version: str


class ComplexityResult(BaseModel):
    complexity: QueryComplexity
    strategy: RetrievalStrategy
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = ""


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    name: str
    success: bool
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    risk: ToolRisk = ToolRisk.READ
    truncated: bool = False
    degraded: bool = False


class PlanStep(BaseModel):
    step_id: int
    goal: str
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    needs_retrieval: bool = False


class AgentPlan(BaseModel):
    steps: list[PlanStep]
    rationale: str = ""

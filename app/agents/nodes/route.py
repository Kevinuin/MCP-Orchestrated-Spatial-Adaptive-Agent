"""Capability routing node: decide which tools this question needs (F4)."""

from __future__ import annotations

import time

from app.agents.capabilities import decide_capabilities
from app.agents.state import AgentState
from app.core.enums import QueryComplexity, RetrievalStrategy
from app.schemas.common import LatencyBreakdown


async def route_capabilities_node(state: AgentState) -> dict:
    started = time.perf_counter()
    intent = state.get("intent")
    capabilities, rationale = decide_capabilities(
        state["user_query"], intent.label.value if intent else None
    )

    if not capabilities:
        strategy = (
            RetrievalStrategy.REFUSE
            if rationale in {"intent_out_of_scope"}
            else RetrievalStrategy.DIRECT
        )
    else:
        strategy = RetrievalStrategy.AGENT

    if rationale == "intent_out_of_scope":
        complexity = QueryComplexity.OUT_OF_SCOPE
    elif not capabilities:
        complexity = QueryComplexity.SIMPLE
    elif len(capabilities) > 1:
        complexity = QueryComplexity.MULTI_HOP
    else:
        complexity = QueryComplexity.TOOL_REQUIRED

    latency = state.get("latency") or LatencyBreakdown()
    latency.routing_ms = (time.perf_counter() - started) * 1000
    return {
        "required_capabilities": [capability.value for capability in capabilities],
        "capability_rationale": rationale,
        "strategy": strategy,
        "query_complexity": complexity,
        "latency": latency,
    }

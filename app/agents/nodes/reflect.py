"""Reflector: decide whether the collected evidence is good enough (F4).

Three insufficient-evidence causes are kept apart on purpose (spec §4):

* ``empty``         - nothing came back, but the topic is in scope (A);
* ``unsupported``   - snippets exist but miss the asked aspect (B);
* ``out_of_scope``  - the topic is not covered at all (C).

Tool failures are reported as ``tool_unavailable`` **before** any of the above,
so "the service is down" can never be dressed up as "there is no data".
"""

from __future__ import annotations

import json
import logging
import re
import time

from app.agents.capabilities import Capability, extract_signals
from app.agents.planner_rules import POLICY_TOOL, SPATIAL_TOOL, build_rule_plan
from app.agents.state import AgentState
from app.schemas.agent import (
    AgentPlan,
    PlanStep,
    ReflectionAction,
    ReflectionStatus,
    ReflectionVerdict,
    ToolResult,
)
from app.schemas.common import LatencyBreakdown

logger = logging.getLogger(__name__)

CAPABILITY_BY_TOOL: dict[str, Capability] = {
    POLICY_TOOL: Capability.POLICY_SEARCH,
    SPATIAL_TOOL: Capability.SPATIAL_METRICS,
}
RETRYABLE_CODES = {
    "MCP_TIMEOUT",
    "MCP_UNAVAILABLE",
    "SPATIAL_DATA_UNAVAILABLE",
    "POLICY_INDEX_UNAVAILABLE",
}
OUT_OF_SCOPE_SCORE_FLOOR = 1.0
MAX_REFLECTION_ROUNDS = 2
MAX_TOOL_CALLS = 6

_STATUS_TO_ERROR = {
    ReflectionStatus.EMPTY: "EVIDENCE_INSUFFICIENT",
    ReflectionStatus.UNSUPPORTED: "EVIDENCE_UNSUPPORTED",
    ReflectionStatus.OUT_OF_SCOPE: "QUERY_OUT_OF_SCOPE",
}

_ASPECT_RULES: dict[str, tuple[str, ...]] = {
    # A bare "%" is not enough: policy text is full of thresholds like "30%",
    # which say nothing about the ratio/amount that was actually asked for.
    "比例": ("比例", "额度", "百分"),
    "义务": ("应当", "须", "应", "不得", "禁止", "可以"),
    "时限": ("工作日", "日内", "个月", "年", "天"),
}


def evaluate(
    question: str,
    required: list[str],
    results: list[ToolResult],
    *,
    attempt: int,
) -> ReflectionVerdict:
    """Pure decision function; no state mutation, easy to test."""
    required_caps = [Capability(name) for name in required]
    if not required_caps:
        return ReflectionVerdict(
            status=ReflectionStatus.SUFFICIENT,
            action=ReflectionAction.CONTINUE,
            reasons=["no_tools_required"],
            attempt=attempt,
        )

    by_capability = _group_results(results)
    unavailable = _first_unavailable(required_caps, by_capability)
    if unavailable is not None:
        capability, result = unavailable
        code = _error_code(result)
        if code in RETRYABLE_CODES and attempt == 0:
            return ReflectionVerdict(
                status=ReflectionStatus.TOOL_UNAVAILABLE,
                action=ReflectionAction.RETRY,
                reasons=[f"{capability.value}:{code}"],
                attempt=attempt,
            )
        return ReflectionVerdict(
            status=ReflectionStatus.TOOL_UNAVAILABLE,
            action=ReflectionAction.REFUSE,
            reasons=[f"{capability.value}:{code}"],
            attempt=attempt,
        )

    missing_capabilities = [cap for cap in required_caps if cap not in by_capability]
    if missing_capabilities and attempt < MAX_REFLECTION_ROUNDS:
        return ReflectionVerdict(
            status=ReflectionStatus.EMPTY,
            action=ReflectionAction.REPLAN,
            reasons=[f"missing_capability:{cap.value}" for cap in missing_capabilities],
            attempt=attempt,
        )

    empty: list[str] = []
    unsupported: list[str] = []
    missing_aspects: list[str] = []
    weak_policy = False

    for capability in required_caps:
        capability_result = by_capability.get(capability)
        if capability_result is None or not capability_result.success:
            continue
        if capability is Capability.POLICY_SEARCH and not _policy_ok(capability_result):
            weak_policy = True
            empty.append(capability.value)
            continue
        if capability is Capability.SPATIAL_METRICS and not _metrics_ok(capability_result):
            empty.append(capability.value)
            continue
        aspects = _missing_aspects(question, capability, capability_result)
        if aspects:
            unsupported.append(capability.value)
            missing_aspects.extend(aspects)

    if empty or unsupported:
        status = _classify(question, unsupported, weak_policy)
        action = (
            ReflectionAction.RETRY if attempt < MAX_REFLECTION_ROUNDS else ReflectionAction.REFUSE
        )
        return ReflectionVerdict(
            status=status,
            action=action,
            reasons=[*empty, *unsupported],
            missing_aspects=sorted(set(missing_aspects)),
            attempt=attempt,
        )

    return ReflectionVerdict(
        status=ReflectionStatus.SUFFICIENT,
        action=ReflectionAction.CONTINUE,
        reasons=["evidence_ok"],
        attempt=attempt,
    )


def _group_results(results: list[ToolResult]) -> dict[Capability, ToolResult]:
    grouped: dict[Capability, ToolResult] = {}
    for result in results:
        capability = CAPABILITY_BY_TOOL.get(result.name)
        if capability is not None:
            grouped[capability] = result
    return grouped


def _first_unavailable(
    required: list[Capability], grouped: dict[Capability, ToolResult]
) -> tuple[Capability, ToolResult] | None:
    for capability in required:
        result = grouped.get(capability)
        if result is not None and not result.success:
            return capability, result
    return None


def _error_code(result: ToolResult) -> str:
    return (result.error or "INTERNAL_TOOL_ERROR").split(":", 1)[0].strip()


def _policy_ok(result: ToolResult) -> bool:
    output = result.output or {}
    evidences = output.get("evidences") or []
    if not evidences:
        return False
    best = max(float(item.get("score", 0.0)) for item in evidences)
    return best >= OUT_OF_SCOPE_SCORE_FLOOR


def _metrics_ok(result: ToolResult) -> bool:
    output = result.output or {}
    return bool(output.get("rows"))


def _missing_aspects(question: str, capability: Capability, result: ToolResult) -> list[str]:
    if capability is not Capability.POLICY_SEARCH:
        return []
    output = result.output or {}
    evidences = output.get("evidences") or []
    excerpts = [str(item.get("excerpt", "")) for item in evidences]
    subjects = _subject_terms(question) - _ASPECT_WORDS
    missing: list[str] = []
    for aspect, keywords in _ASPECT_RULES.items():
        if not _asks(question, aspect):
            continue
        covered = any(
            _excerpt_covers(excerpt, keywords, subjects - set(keywords)) for excerpt in excerpts
        )
        if not covered:
            missing.append(aspect)
    return missing


_GENERIC_CHARS = set("的是了吗么什哪能可以要多少怎么这那些")
_ASPECT_WORDS = {word for words in _ASPECT_RULES.values() for word in words}


def _subject_terms(text: str) -> set[str]:
    """Two-character subject candidates, ignoring question-word noise."""
    terms: set[str] = set()
    for segment in re.findall(r"[\u4e00-\u9fff]+", text):
        for index in range(len(segment) - 1):
            window = segment[index : index + 2]
            if any(char in _GENERIC_CHARS for char in window):
                continue
            terms.add(window)
    return terms


def _excerpt_covers(excerpt: str, aspect_keywords: tuple[str, ...], subjects: set[str]) -> bool:
    """The same **sentence** must mention the aspect and the question's subject.

    Paragraph-level matching is too generous: an excerpt may say "折算比例…" in
    one sentence and "补建绿地…" in the next, which does not answer "补建比例".
    """
    for sentence in re.split(r"[。；;\n]", excerpt):
        if not any(keyword in sentence for keyword in aspect_keywords):
            continue
        if not subjects:
            return True
        if any(subject in sentence for subject in subjects):
            return True
    return False


def _asks(question: str, aspect: str) -> bool:
    if aspect == "比例":
        return any(word in question for word in ("比例", "额度", "百分", "%"))
    if aspect == "义务":
        return any(word in question for word in ("义务", "承担", "允许", "禁止", "能不能", "是否"))
    if aspect == "时限":
        return any(word in question for word in ("多久", "期限", "时限", "几日", "多少天"))
    return False


def _classify(question: str, unsupported: list[str], weak_policy: bool) -> ReflectionStatus:
    if unsupported:
        return ReflectionStatus.UNSUPPORTED
    signals = extract_signals(question)
    has_anchor = bool(
        signals.plot_ids
        or signals.districts
        or signals.land_use
        or signals.thresholds
        or any(cue.startswith("第") for cue in signals.policy_cues)
    )
    if weak_policy and not has_anchor:
        return ReflectionStatus.OUT_OF_SCOPE
    return ReflectionStatus.EMPTY


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------


def _plan_fingerprint(plan: AgentPlan | None) -> str:
    if plan is None:
        return ""
    return json.dumps([step.model_dump(mode="json") for step in plan.steps], sort_keys=True)


def _relaxed_plan(plan: AgentPlan, verdict: ReflectionVerdict) -> AgentPlan | None:
    steps: list[PlanStep] = []
    changed = False
    for step in plan.steps:
        arguments = dict(step.arguments)
        if step.tool_name == POLICY_TOOL:
            top_k = int(arguments.get("top_k", 5))
            if top_k < 20:
                arguments["top_k"] = min(20, top_k * 2)
                changed = True
            arguments.pop("min_score", None)
            filters = dict(arguments.get("filters") or {})
            filters.pop("doc_type", None)
            filters.pop("effective_after", None)
            filters.pop("effective_before", None)
            if filters != (step.arguments.get("filters") or {}):
                changed = True
            if filters:
                arguments["filters"] = filters
            else:
                arguments.pop("filters", None)
            if verdict.missing_aspects:
                arguments["query"] = (
                    f"{arguments.get('query', '')} {' '.join(verdict.missing_aspects)}".strip()
                )
                changed = True
        elif step.tool_name == SPATIAL_TOOL:
            if arguments.get("plot_ids"):
                continue  # an explicit plot id cannot be widened without inventing data
            filters = dict(arguments.get("filters") or {})
            for key in ("district_in", "land_use_in"):
                if filters.pop(key, None) is not None:
                    changed = True
            if filters:
                arguments["filters"] = filters
            else:
                arguments.pop("filters", None)
            arguments.setdefault("limit", 5)
        steps.append(step.model_copy(update={"arguments": arguments}))
    if not changed:
        return None
    return AgentPlan(steps=steps, rationale=f"{plan.rationale};relaxed")


def _replanned_plan(plan: AgentPlan, question: str, missing: list[str]) -> AgentPlan:
    extra = build_rule_plan(
        question, tuple(Capability(name) for name in missing), extract_signals(question)
    )
    next_id = len(plan.steps) + 1
    filled = [
        step.model_copy(update={"step_id": next_id + index})
        for index, step in enumerate(extra.steps)
    ]
    return AgentPlan(steps=[*plan.steps, *filled][:8], rationale=f"{plan.rationale};replanned")


def _refuse_payload(verdict: ReflectionVerdict, state: AgentState) -> dict:
    code = _STATUS_TO_ERROR.get(verdict.status)
    if verdict.status is ReflectionStatus.TOOL_UNAVAILABLE:
        code = verdict.reasons[0].split(":", 1)[-1] if verdict.reasons else "MCP_UNAVAILABLE"
    citations = state.get("citations") or []
    if verdict.status is not ReflectionStatus.UNSUPPORTED:
        citations = []
    return {
        "refused": True,
        "refusal_reason": code,
        "error": code,
        "citations": citations,
        "reflection": verdict,
    }


def reflect_node(state: AgentState) -> dict:
    started = time.perf_counter()
    attempt = int(state.get("reflection_rounds") or 0)
    required = list(state.get("required_capabilities") or [])
    results = list(state.get("tool_results") or [])
    plan = state.get("plan")

    verdict = evaluate(state["user_query"], required, results, attempt=attempt)

    updates: dict = {"reflection": verdict}
    latency = state.get("latency") or LatencyBreakdown()

    if verdict.action in (ReflectionAction.RETRY, ReflectionAction.REPLAN):
        at_limit = (
            attempt >= MAX_REFLECTION_ROUNDS or int(state.get("step_count") or 0) >= MAX_TOOL_CALLS
        )
        if at_limit:
            verdict = verdict.model_copy(update={"action": ReflectionAction.REFUSE})
            updates["reflection"] = verdict
        elif verdict.status is ReflectionStatus.TOOL_UNAVAILABLE:
            # A transport/tool failure is retried with the same arguments exactly once;
            # the "plan must change" rule only applies to evidence-driven retries.
            updates.update(
                {"reflection": verdict, "reflection_rounds": attempt + 1, "latency": latency}
            )
            logger.info(
                "reflection_action action=retry_tool round=%s reasons=%s",
                attempt + 1,
                verdict.reasons,
            )
            return updates
        else:
            if verdict.action is ReflectionAction.RETRY and plan is not None:
                new_plan = _relaxed_plan(plan, verdict)
            else:
                missing = [
                    reason.split(":", 1)[1]
                    for reason in verdict.reasons
                    if reason.startswith("missing_capability:")
                ]
                new_plan = (
                    _replanned_plan(plan, state["user_query"], missing)
                    if plan is not None and missing
                    else None
                )

            if new_plan is None or _plan_fingerprint(new_plan) == _plan_fingerprint(plan):
                verdict = verdict.model_copy(update={"action": ReflectionAction.REFUSE})
                updates["reflection"] = verdict
            else:
                updates.update(
                    {
                        "plan": new_plan,
                        "tool_results": [],
                        "reflection_rounds": attempt + 1,
                        "reflection": verdict,
                        "latency": latency,
                    }
                )
                logger.info(
                    "reflection_action action=%s status=%s round=%s reasons=%s",
                    verdict.action.value,
                    verdict.status.value,
                    attempt + 1,
                    verdict.reasons,
                )
                return updates

    if verdict.action is ReflectionAction.REFUSE:
        updates.update(_refuse_payload(verdict, state))

    latency.reflect_ms = (time.perf_counter() - started) * 1000
    updates["latency"] = latency
    logger.info(
        "reflection_verdict status=%s action=%s round=%s reasons=%s",
        verdict.status.value,
        verdict.action.value,
        attempt,
        verdict.reasons,
    )
    return updates

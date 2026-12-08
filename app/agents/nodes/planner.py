"""Planner: deterministic rule plan offline, capability-constrained LLM plan online."""

from __future__ import annotations

from app.agents.capabilities import Capability, extract_signals
from app.agents.planner_rules import CAPABILITY_TOOL, build_rule_plan
from app.agents.state import AgentState
from app.core.exceptions import LLMOutputError, LLMProviderError
from app.core.ids import new_id
from app.prompts.planner import PLANNER_SYSTEM, PLANNER_USER
from app.providers.base import LLMProvider
from app.providers.fake import OfflineLLMProvider
from app.providers.json_parser import parse_model
from app.schemas.agent import AgentPlan, PlanStep
from app.schemas.chat import ActionProposal
from app.tools.permissions import WRITE_RISKS
from app.tools.registry import ToolRegistry


class Planner:
    def __init__(self, llm: LLMProvider, registry: ToolRegistry) -> None:
        self._llm = llm
        self._registry = registry

    def _tool_catalog(self, allowed: set[str] | None = None) -> str:
        lines = []
        for tool in self._registry.all():
            if allowed is not None and tool.name not in allowed:
                continue
            lines.append(f"- {tool.name}: {tool.description} [{tool.risk.value}]")
        return "\n".join(lines) or "- (no tools)"

    async def create_plan(
        self,
        query: str,
        intent_label: str,
        summary: str,
        capabilities: tuple[Capability, ...] | None = None,
    ) -> AgentPlan:
        if capabilities is None:
            capabilities = ()
        if isinstance(self._llm, OfflineLLMProvider):
            return build_rule_plan(query, capabilities, extract_signals(query))

        allowed = {CAPABILITY_TOOL[capability] for capability in capabilities}
        try:
            response = await self._llm.generate(
                [
                    {
                        "role": "system",
                        "content": PLANNER_SYSTEM.format(
                            tools=self._tool_catalog(allowed or None),
                            skill_context="无",
                        ),
                    },
                    {
                        "role": "user",
                        "content": PLANNER_USER.format(
                            query=query, intent=intent_label, summary=summary or "无"
                        ),
                    },
                ],
                temperature=0.0,
                max_tokens=512,
                response_format={"type": "json_object"},
            )
            plan = parse_model(response.content, AgentPlan)
            plan = _sanitize_plan(plan, self._registry, allowed)
            plan = _enforce_capabilities(plan, capabilities, query)
            if plan.steps:
                return plan
        except (LLMOutputError, LLMProviderError):
            pass
        return build_rule_plan(query, capabilities, extract_signals(query))


def _enforce_capabilities(
    plan: AgentPlan,
    capabilities: tuple[Capability, ...],
    query: str,
) -> AgentPlan:
    """Keep only tools the router allowed, then fill any missing capability."""
    allowed = {CAPABILITY_TOOL[capability] for capability in capabilities}
    kept = [step for step in plan.steps if not step.tool_name or step.tool_name in allowed]
    present = {step.tool_name for step in kept if step.tool_name}
    missing = tuple(
        capability for capability in capabilities if CAPABILITY_TOOL[capability] not in present
    )
    if not missing:
        return AgentPlan(steps=kept[:6], rationale=f"{plan.rationale};capability_ok")

    extra = build_rule_plan(query, missing, extract_signals(query), goal_prefix="capability_fill")
    next_id = len(kept) + 1
    filled = [
        step.model_copy(update={"step_id": next_id + index})
        for index, step in enumerate(extra.steps)
    ]
    return AgentPlan(steps=[*kept, *filled][:8], rationale=f"{plan.rationale};filled:{len(filled)}")


def _sanitize_plan(
    plan: AgentPlan,
    registry: ToolRegistry,
    allowed: set[str] | None,
) -> AgentPlan:
    names = set(registry.names())
    if allowed is not None:
        names = names & allowed
    steps = [step for step in plan.steps if not step.tool_name or step.tool_name in names]
    return AgentPlan(steps=steps[:6], rationale=plan.rationale)


async def planner_node(state: AgentState, planner: Planner) -> dict:
    confirmed = state.get("confirmed_action")
    if confirmed is not None:
        return {
            "plan": AgentPlan(
                steps=[
                    PlanStep(
                        step_id=1,
                        goal="confirmed action",
                        tool_name=confirmed.tool_name,
                        arguments=confirmed.arguments,
                    )
                ],
                rationale="confirmed_action",
            ),
            "pending_action": None,
        }
    intent = state.get("intent")
    raw_capabilities = state.get("required_capabilities")
    capabilities = (
        tuple(Capability(capability) for capability in raw_capabilities)
        if raw_capabilities is not None
        else None
    )
    plan = await planner.create_plan(
        state["user_query"],
        intent.label.value if intent else "policy_question",
        state.get("summary") or "",
        capabilities,
    )
    pending = None
    for step in plan.steps:
        if not step.tool_name:
            continue
        tool = planner._registry.get(step.tool_name)
        if tool.risk in WRITE_RISKS and not state.get("confirm_action_id"):
            pending = ActionProposal(
                action_id=new_id("act_"),
                tool_name=tool.name,
                arguments=step.arguments,
                risk=tool.risk,
                summary=f"确认后将执行 {tool.name}。",
            )
            break
    if pending is not None:
        plan = plan.model_copy(
            update={"steps": [step for step in plan.steps if step.tool_name != pending.tool_name]}
        )
    return {"plan": plan, "pending_action": pending}

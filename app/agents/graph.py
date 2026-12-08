"""LangGraph state machine for the spatial agent (F4 topology).

Flow: guardrail -> intent -> capability route -> plan -> execute -> reflect ->
(answer | retry | replan | refuse). The reflector is the only loop, and it is
bounded by the rules in ``app/agents/nodes/reflect.py``.
"""

from __future__ import annotations

from functools import partial

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.nodes.executor import executor_node
from app.agents.nodes.faithfulness import faithfulness_node
from app.agents.nodes.generate import generate_node, refuse_node
from app.agents.nodes.guardrail import guardrail_node
from app.agents.nodes.intent import IntentClassifier
from app.agents.nodes.memory import memory_node
from app.agents.nodes.planner import Planner, planner_node
from app.agents.nodes.reflect import reflect_node
from app.agents.nodes.route import route_capabilities_node
from app.agents.nodes.router import intent_node
from app.agents.state import AgentState
from app.config.settings import Settings
from app.core.enums import RetrievalStrategy
from app.guardrails.hallucination import FaithfulnessChecker
from app.memory.summarizer import ConversationSummarizer
from app.providers.base import LLMProvider
from app.schemas.agent import ReflectionAction
from app.tools.registry import ToolRegistry


def _after_guardrail(state: AgentState) -> str:
    return "refuse_answer" if state.get("refused") else "classify_intent"


def _after_route(state: AgentState) -> str:
    if state.get("refused") or state.get("strategy") == RetrievalStrategy.REFUSE:
        return "refuse_answer"
    if state.get("required_capabilities"):
        return "plan_tasks"
    return "generate_answer"


def _after_reflect(state: AgentState) -> str:
    verdict = state.get("reflection")
    if verdict is None:
        return "generate_answer"
    if verdict.action is ReflectionAction.CONTINUE:
        return "generate_answer"
    if verdict.action is ReflectionAction.RETRY:
        return "execute_tools"
    if verdict.action is ReflectionAction.REPLAN:
        return "plan_tasks"
    return "refuse_answer"


def build_graph(
    *,
    llm: LLMProvider,
    settings: Settings,
    registry: ToolRegistry,
) -> CompiledStateGraph:
    classifier = IntentClassifier(llm)
    planner = Planner(llm, registry)
    checker = FaithfulnessChecker(llm)
    summarizer = ConversationSummarizer(llm)

    graph = StateGraph(AgentState)
    graph.add_node("apply_guardrail", guardrail_node)
    graph.add_node("classify_intent", partial(intent_node, classifier=classifier))
    graph.add_node("route_capabilities", route_capabilities_node)
    graph.add_node("plan_tasks", partial(planner_node, planner=planner))
    graph.add_node("execute_tools", partial(executor_node, registry=registry, settings=settings))
    graph.add_node("reflect", reflect_node)
    graph.add_node("generate_answer", partial(generate_node, llm=llm))
    graph.add_node("refuse_answer", refuse_node)
    graph.add_node("check_faithfulness", partial(faithfulness_node, checker=checker, llm=llm))
    graph.add_node("compact_memory", partial(memory_node, settings=settings, summarizer=summarizer))

    graph.add_edge(START, "apply_guardrail")
    graph.add_conditional_edges(
        "apply_guardrail",
        _after_guardrail,
        {"refuse_answer": "refuse_answer", "classify_intent": "classify_intent"},
    )
    graph.add_edge("classify_intent", "route_capabilities")
    graph.add_conditional_edges(
        "route_capabilities",
        _after_route,
        {
            "plan_tasks": "plan_tasks",
            "generate_answer": "generate_answer",
            "refuse_answer": "refuse_answer",
        },
    )
    graph.add_edge("plan_tasks", "execute_tools")
    graph.add_edge("execute_tools", "reflect")
    graph.add_conditional_edges(
        "reflect",
        _after_reflect,
        {
            "generate_answer": "generate_answer",
            "execute_tools": "execute_tools",
            "plan_tasks": "plan_tasks",
            "refuse_answer": "refuse_answer",
        },
    )
    graph.add_edge("generate_answer", "check_faithfulness")
    graph.add_edge("refuse_answer", "compact_memory")
    graph.add_edge("check_faithfulness", "compact_memory")
    graph.add_edge("compact_memory", END)
    return graph.compile()

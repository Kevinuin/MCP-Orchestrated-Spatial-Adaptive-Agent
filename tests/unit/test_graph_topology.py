"""Graph topology tests (F4 T4): the loop and its guard nodes must exist."""

from __future__ import annotations

from app.agents.graph import build_graph
from app.config.settings import Settings
from app.providers.fake import OfflineLLMProvider
from app.tools.registry import ToolRegistry

EXPECTED_NODES = {
    "apply_guardrail",
    "classify_intent",
    "route_capabilities",
    "plan_tasks",
    "execute_tools",
    "reflect",
    "generate_answer",
    "refuse_answer",
    "check_faithfulness",
    "compact_memory",
}


def test_graph_contains_f4_nodes() -> None:
    graph = build_graph(llm=OfflineLLMProvider(), settings=Settings(), registry=ToolRegistry())
    nodes = set(graph.get_graph().nodes)
    assert EXPECTED_NODES <= nodes
    # the pre-F4 retrieval node is no longer wired into the space path
    assert "retrieve_docs" not in nodes


def test_graph_compiles() -> None:
    graph = build_graph(llm=OfflineLLMProvider(), settings=Settings(), registry=ToolRegistry())
    assert graph is not None

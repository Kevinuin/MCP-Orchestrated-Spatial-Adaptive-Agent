"""Answer generation and refusal nodes."""

from __future__ import annotations

import json
import time

from pydantic import BaseModel, Field

from app.agents.state import AgentState
from app.core.enums import RetrievalStrategy
from app.core.exceptions import LLMOutputError, LLMProviderError
from app.prompts.answer import ANSWER_SYSTEM, ANSWER_USER
from app.providers.base import LLMProvider
from app.providers.fake import OfflineLLMProvider
from app.providers.json_parser import parse_model
from app.schemas.common import LatencyBreakdown, TokenUsage
from app.schemas.retrieval import Citation

GREETING_ANSWER = "你好，我是空间政策助手。可以询问政策条文，或查询地块的绿地率、容积率等指标。"


def _extractive_fallback(query: str, evidence: str, tool_results_text: str) -> str:
    """Deterministic answer when the model cannot be trusted: quote, do not invent."""
    parts: list[str] = []
    if tool_results_text and tool_results_text != "(无)":
        parts.append(f"工具结果：{tool_results_text[:400]}")
    if evidence and evidence != "(无检索结果)":
        parts.append(f"证据摘录：{evidence[:400]}")
    return "\n\n".join(parts) or "现有资料不足，无法给出可靠回答。"


class AnswerPayload(BaseModel):
    answer: str
    citation_chunk_ids: list[str] = Field(default_factory=list)
    refused: bool = False


async def generate_node(state: AgentState, llm: LLMProvider) -> dict:
    started = time.perf_counter()
    chunks = state.get("retrieved_chunks") or []
    tools = state.get("tool_results") or []
    if tools and all(not tool.success for tool in tools):
        return {
            "final_answer": "相关工具暂时不可用，请稍后重试。",
            "citations": [],
            "refused": True,
            "error": (tools[0].error or "MCP_UNAVAILABLE").split(":", 1)[0],
        }
    pending = state.get("pending_action")
    if pending:
        latency = state.get("latency") or LatencyBreakdown()
        latency.llm_ms = (time.perf_counter() - started) * 1000
        return {
            "final_answer": pending.summary,
            "citations": [],
            "refused": False,
            "latency": latency,
        }

    if isinstance(llm, OfflineLLMProvider):
        if state.get("required_capabilities"):
            answer, citations = _offline_space_answer(state)
            return {"final_answer": answer, "citations": citations, "refused": False}
        return {"final_answer": GREETING_ANSWER, "citations": [], "refused": False}

    evidence = (
        "\n\n".join(f"[{c.chunk_id}] {c.title}\n{c.content}" for c in chunks[:6]) or "(无检索结果)"
    )
    tool_text = json.dumps([t.model_dump() for t in tools], ensure_ascii=False) if tools else "(无)"
    intent = state.get("intent")
    strategy = state.get("strategy") or RetrievalStrategy.DIRECT
    messages = [
        {"role": "system", "content": ANSWER_SYSTEM},
        {
            "role": "user",
            "content": ANSWER_USER.format(
                query=state["user_query"],
                intent=intent.label.value if intent else "unknown",
                strategy=strategy.value,
                evidence=evidence,
                tool_results=tool_text,
            ),
        },
    ]
    try:
        response = await llm.generate(
            messages,
            temperature=0.2,
            max_tokens=700,
            response_format={"type": "json_object"},
        )
        payload = parse_model(response.content, AnswerPayload)
        usage = response.usage
    except (LLMProviderError, LLMOutputError):
        answer, citations = _offline_space_answer(state)
        return {"final_answer": answer, "citations": citations, "refused": False}

    citations = [
        Citation(
            document_id=chunk.document_id,
            title=chunk.title,
            chunk_id=chunk.chunk_id,
            section=chunk.section,
        )
        for chunk in chunks
        if chunk.chunk_id in set(payload.citation_chunk_ids)
    ]
    latency = state.get("latency") or LatencyBreakdown()
    latency.llm_ms = (time.perf_counter() - started) * 1000
    prev_usage = state.get("token_usage") or TokenUsage()
    merged = TokenUsage(
        prompt_tokens=prev_usage.prompt_tokens + usage.prompt_tokens,
        completion_tokens=prev_usage.completion_tokens + usage.completion_tokens,
        total_tokens=prev_usage.total_tokens + usage.total_tokens,
    )
    return {
        "final_answer": payload.answer,
        "citations": citations,
        "refused": payload.refused,
        "latency": latency,
        "token_usage": merged,
    }


async def refuse_node(state: AgentState) -> dict:
    reason = state.get("refusal_reason") or state.get("error")
    if reason in {"EVIDENCE_INSUFFICIENT"}:
        answer = "按现有资料没有找到足够信息（已尝试放宽条件）。请补充具体主题、区县或地块编号。"
    elif reason in {"EVIDENCE_UNSUPPORTED"}:
        citations = state.get("citations") or []
        found = f"已找到 {len(citations)} 条相关资料，但" if citations else ""
        answer = f"{found}不足以支持对该问题的结论。请补充更具体的条款或指标口径。"
    elif reason in {"QUERY_OUT_OF_SCOPE"}:
        answer = "该主题不在当前政策库覆盖范围内。本系统只处理城市信息学与空间政策相关的问题。"
    elif reason in {
        "POLICY_INDEX_UNAVAILABLE",
        "SPATIAL_DATA_UNAVAILABLE",
        "MCP_TIMEOUT",
        "MCP_UNAVAILABLE",
        "MCP_SCHEMA_MISMATCH",
    }:
        capability = "政策检索" if reason == "POLICY_INDEX_UNAVAILABLE" else "空间指标查询"
        answer = f"{capability}当前不可用（{reason}）。请稍后重试或转人工。"
        answer += _partial_evidence_note(state)
    elif reason in {"HALLUCINATION_DETECTED"}:
        answer = "现有证据不足以支持可靠答复，已停止生成。"
    else:
        answer = "这个问题超出当前服务范围，我无法协助。"
    return {
        "final_answer": answer,
        "refused": True,
        "citations": state.get("citations") or [],
        "error": reason,
    }


def _partial_evidence_note(state: AgentState) -> str:
    """When one capability failed, say what *was* found instead of hiding it."""
    for result in state.get("tool_results") or []:
        if result.name != "query_spatial_metrics" or not result.success:
            continue
        output = result.output or {}
        rows = output.get("rows") or []
        if rows:
            shown = "、".join(str(row.get("plot_id")) for row in rows[:3])
            version = output.get("dataset_version", "未知")
            return f"\n\n另：已查询到 {len(rows)} 个地块（{shown}…，数据版本 {version}），但缺少政策条文无法给出完整结论。"
    return ""


def _offline_space_answer(state: AgentState) -> tuple[str, list[Citation]]:
    """Deterministic answer for offline runs: numbers from tools, text from policy."""
    parts: list[str] = []
    citations: list[Citation] = []

    for result in state.get("tool_results") or []:
        if not result.success:
            continue
        data = result.output or {}
        if result.name == "query_spatial_metrics":
            rows = data.get("rows") or []
            if rows:
                shown = "；".join(
                    f"{row['plot_id']}（绿地率 {float(row['green_ratio']):.2f}，容积率 {float(row['far']):.2f}）"
                    for row in rows[:3]
                )
                parts.append(
                    f"按条件命中 {int(data.get('matched_count', len(rows)))} 个地块，例如：{shown}。"
                    f"数据版本 {data.get('dataset_version')}。"
                )
            else:
                parts.append("按条件没有命中地块。")
        elif result.name == "search_urban_policy":
            evidences = data.get("evidences") or []
            if evidences:
                # Two snippets: the top hit may be a sibling topic.
                for item in evidences[:2]:
                    section = f" {item.get('section')}" if item.get("section") else ""
                    parts.append(
                        f"依据《{item.get('doc_title')}》{section}："
                        f"{str(item.get('excerpt', ''))[:200]}"
                    )
                citations = [
                    Citation(
                        document_id=item.get("policy_id", ""),
                        title=item.get("doc_title", ""),
                        chunk_id=item.get("chunk_id", ""),
                        section=item.get("section"),
                    )
                    for item in evidences[:3]
                ]

    if not parts:
        return ("没有找到可用证据。", [])
    return ("\n\n".join(parts), citations)

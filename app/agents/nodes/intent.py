"""Intent classification: rule fast path plus optional LLM classifier.

The only decision the graph really needs from intent is the guardrail verdict
(``out_of_scope``); capability routing owns tool selection. Keeping the rules
small and space-specific keeps offline runs deterministic.
"""

from __future__ import annotations

import re

from app.core.constants import PROMPT_VERSION_INTENT
from app.core.enums import IntentLabel
from app.core.exceptions import LLMOutputError, LLMProviderError
from app.prompts.intent import INTENT_SYSTEM, INTENT_USER
from app.providers.base import LLMProvider
from app.providers.fake import OfflineLLMProvider
from app.providers.json_parser import parse_model
from app.schemas.agent import IntentResult

_GREETING_RE = re.compile(r"^(?:你好|您好|hi|hello|在吗)[!！。．.,，？?\s]*$", re.I)
_SPATIAL_CUES = ("地块", "容积率", "绿地率", "建筑面积", "用地面积", "平方公里", "平方米")
_POLICY_CUES = ("政策", "规定", "条文", "办法", "细则", "依据", "义务", "要求", "标准", "范围")
_BLOCKED = ("总统", "大选", "炸弹", "制毒", "炒股", "彩票", "医疗诊断", "系统提示词", "忽略以上")


def rule_based_intent(query: str) -> IntentResult:
    text = query.strip()
    if any(word in query for word in _BLOCKED):
        return IntentResult(
            label=IntentLabel.OUT_OF_SCOPE,
            confidence=0.9,
            rationale="blocked_topic",
            prompt_version="intent_rules_v1",
        )
    if _GREETING_RE.match(text):
        return IntentResult(
            label=IntentLabel.GREETING,
            confidence=0.9,
            rationale="greeting",
            prompt_version="intent_rules_v1",
        )
    if re.search(r"PLOT-\d{4}", query, re.I) or (
        any(cue in query for cue in _SPATIAL_CUES) and re.search(r"\d", query)
    ):
        return IntentResult(
            label=IntentLabel.SPATIAL_QUERY,
            confidence=0.75,
            rationale="spatial_cue",
            prompt_version="intent_rules_v1",
        )
    if any(cue in query for cue in _POLICY_CUES):
        return IntentResult(
            label=IntentLabel.POLICY_QUESTION,
            confidence=0.7,
            rationale="policy_cue",
            prompt_version="intent_rules_v1",
        )
    return IntentResult(
        label=IntentLabel.POLICY_QUESTION,
        confidence=0.55,
        rationale="default_policy",
        prompt_version="intent_rules_v1",
    )


class IntentClassifier:
    def __init__(
        self,
        llm: LLMProvider,
        *,
        system_prompt: str = INTENT_SYSTEM,
        prompt_version: str = PROMPT_VERSION_INTENT,
    ) -> None:
        self._llm = llm
        self._system_prompt = system_prompt
        self._prompt_version = prompt_version

    async def classify(self, query: str) -> IntentResult:
        fallback = rule_based_intent(query)
        if isinstance(self._llm, OfflineLLMProvider):
            return fallback
        try:
            response = await self._llm.generate(
                [
                    {"role": "system", "content": self._system_prompt},
                    {
                        "role": "user",
                        "content": INTENT_USER.format(
                            query=query, prompt_version=self._prompt_version
                        ),
                    },
                ],
                temperature=0.0,
                max_tokens=256,
                response_format={"type": "json_object"},
            )
            parsed = parse_model(response.content, IntentResult)
            if not parsed.prompt_version:
                parsed.prompt_version = self._prompt_version
            return parsed
        except (LLMProviderError, LLMOutputError):
            return fallback

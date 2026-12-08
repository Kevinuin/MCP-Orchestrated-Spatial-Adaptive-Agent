"""Capability detection for the orchestrator (F4).

Deterministic, rule-based and testable: the planner needs to know whether a
question wants policy text, structured metrics, or both. No model is involved,
so offline runs stay reproducible (spec AC-10).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

PLOT_RE = re.compile(r"PLOT-\d{4}", re.IGNORECASE)
DISTRICT_RE = re.compile(r"([\u4e00-\u9fff]{2,3}(?:新区|区|县))")
_DISTRICT_EXCLUDE_PREFIX = ("本", "该", "各", "全", "此", "市", "县", "跨", "地")
_DISTRICT_LEADING_CONNECTORS = ("在", "至", "于", "和", "与", "及", "到", "从", "对", "的")

_CLAUSE_SPLIT = re.compile(r"[，,。；;：:\n]")

# Longest tokens first so "不低于" is not read as "低于".
_COMPARATORS: tuple[tuple[str, str], ...] = (
    ("不低于", "gte"),
    ("不小于", "gte"),
    ("不超过", "lte"),
    ("不高于", "lte"),
    ("至少", "gte"),
    ("最多", "lte"),
    ("高于", "gt"),
    ("大于", "gt"),
    ("超过", "gt"),
    ("低于", "lt"),
    ("小于", "lt"),
    ("不足", "lt"),
    (">", "gt"),
    ("<", "lt"),
)

_FIELD_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("green_ratio", ("绿地率", "绿化率")),
    ("far", ("容积率", "far")),
    ("area_m2", ("面积", "平方米", "㎡")),
)

LAND_USE_ALIASES: dict[str, tuple[str, ...]] = {
    "公共绿地": ("G1",),
    "公共设施": ("C2",),
    "绿地用地": ("G1",),
    "居住": ("R1", "R2"),
    "住宅": ("R1", "R2"),
    "商业": ("B1",),
    "工业": ("M0",),
}

POLICY_CUES = (
    "政策",
    "规定",
    "条文",
    "办法",
    "细则",
    "依据",
    "义务",
    "要求",
    "允许",
    "禁止",
    "应当",
    "不得",
    "适用范围",
    "时限",
    "达标",
    "下限",
    "上限",
    "标准",
    "处理",
)
_ARTICLE_RE = re.compile(r"第[一二三四五六七八九十0-9]+条")
DUTY_CUES = (
    "义务",
    "承担",
    "依据",
    "怎么规定",
    "应该",
    "是否需要",
    "要负",
    "约束",
    "处理",
    "要求",
)

METRIC_CUES = ("面积", "绿地率", "绿化率", "容积率", "far", "地块", "平方公里", "平方米", "㎡")

_GREETING_RE = re.compile(
    r"^(你好|您好|hi|hello|在吗|谢谢|多谢)[!！。.,，？?；;\s]*$", re.IGNORECASE
)


class Capability(StrEnum):
    POLICY_SEARCH = "policy_search"
    SPATIAL_METRICS = "spatial_metrics"


@dataclass(frozen=True, slots=True)
class Signals:
    """What the question appears to contain; every field is observable/testable."""

    plot_ids: tuple[str, ...] = ()
    districts: tuple[str, ...] = ()
    land_use: tuple[str, ...] = ()
    thresholds: dict[str, dict[str, float]] = field(default_factory=dict)
    policy_cues: tuple[str, ...] = ()
    metric_cues: tuple[str, ...] = ()
    duty_cues: tuple[str, ...] = ()
    has_number: bool = False


def extract_signals(text: str) -> Signals:
    lowered = text.lower()
    plot_ids = tuple(dict.fromkeys(match.upper() for match in PLOT_RE.findall(text)))

    districts: list[str] = []
    for match in DISTRICT_RE.findall(text):
        cleaned = _strip_connectors(match)
        if cleaned.startswith(_DISTRICT_EXCLUDE_PREFIX):
            continue
        if cleaned not in districts:
            districts.append(cleaned)

    land_use: list[str] = []
    for alias in sorted(LAND_USE_ALIASES, key=len, reverse=True):
        if alias in text:
            for code in LAND_USE_ALIASES[alias]:
                if code not in land_use:
                    land_use.append(code)

    policy_cues = tuple(cue for cue in POLICY_CUES if cue in text)
    article = _ARTICLE_RE.search(text)
    if article is not None and article.group(0) not in policy_cues:
        policy_cues = (*policy_cues, article.group(0))
    metric_cues = tuple(cue for cue in METRIC_CUES if cue in lowered or cue in text)
    duty_cues = tuple(cue for cue in DUTY_CUES if cue in text)

    return Signals(
        plot_ids=plot_ids,
        districts=tuple(districts),
        land_use=tuple(land_use),
        thresholds=_parse_thresholds(text),
        policy_cues=policy_cues,
        metric_cues=metric_cues,
        duty_cues=duty_cues,
        has_number=bool(re.search(r"\d", text)),
    )


def _strip_connectors(match: str) -> str:
    """`在杨浦区` -> `杨浦区`: the regex may swallow a leading preposition."""
    cleaned = match
    for connector in _DISTRICT_LEADING_CONNECTORS:
        while cleaned.startswith(connector) and len(cleaned) > len(connector) + 1:
            cleaned = cleaned[len(connector) :]
    return cleaned


def _parse_thresholds(text: str) -> dict[str, dict[str, float]]:
    """Find "field + comparator + number" inside one clause.

    A clause may carry several conditions ("绿地率低于 30% 且容积率大于 2"), so we
    look after each field keyword instead of taking the clause's first comparator.
    """
    found: dict[str, dict[str, float]] = {}
    for clause in _CLAUSE_SPLIT.split(text):
        if not clause.strip():
            continue
        for name, words in _FIELD_WORDS:
            if name in found:
                continue
            parsed = _threshold_after_keyword(clause, words)
            if parsed is None:
                continue
            operator, value = parsed
            if name == "green_ratio" and value > 1:
                value = round(value / 100.0, 6)
            found.setdefault(name, {})[operator] = value
    return found


def _threshold_after_keyword(clause: str, words: tuple[str, ...]) -> tuple[str, float] | None:
    for word in words:
        position = clause.find(word)
        if position < 0:
            continue
        segment = clause[position + len(word) : position + len(word) + 16]
        comparator = _first_comparator(segment)
        if comparator is None:
            continue
        token, operator = comparator
        tail = segment[segment.index(token) + len(token) :]
        match = re.match(r"\s*(\d+(?:\.\d+)?)\s*(%|％)?", tail)
        if match is None:
            continue
        return operator, float(match.group(1))
    return None


def _first_comparator(clause: str) -> tuple[str, str] | None:
    best: tuple[int, str, str] | None = None
    for token, operator in _COMPARATORS:
        index = clause.find(token)
        if index < 0:
            continue
        if best is None or index < best[0] or (index == best[0] and len(token) > len(best[1])):
            best = (index, token, operator)
    return (best[1], best[2]) if best else None


def decide_capabilities(
    text: str, intent_label: str | None = None
) -> tuple[tuple[Capability, ...], str]:
    """Return (capabilities, rationale). Rationale strings are asserted in tests."""
    if intent_label == "out_of_scope":
        return (), "intent_out_of_scope"

    signals = extract_signals(text)
    if not any(
        (
            signals.plot_ids,
            signals.districts,
            signals.land_use,
            signals.thresholds,
            signals.policy_cues,
            signals.metric_cues,
        )
    ):
        if _GREETING_RE.match(text.strip()):
            return (), "greeting"
        return (Capability.POLICY_SEARCH,), "fallback_policy"

    wants_metrics = bool(
        signals.plot_ids
        or signals.thresholds
        or (signals.metric_cues and (signals.has_number or signals.districts))
        or (signals.metric_cues and "地块" in signals.metric_cues)
        or (
            signals.land_use
            and any(word in text for word in ("哪些", "多少", "清单", "数量", "合计"))
        )
    )
    wants_policy = bool(signals.policy_cues)

    if wants_metrics and not wants_policy:
        return (Capability.SPATIAL_METRICS,), "metrics_only"
    if wants_policy and not wants_metrics:
        return (Capability.POLICY_SEARCH,), "policy_only"
    if wants_policy and wants_metrics:
        if signals.duty_cues or signals.plot_ids:
            return (
                Capability.SPATIAL_METRICS,
                Capability.POLICY_SEARCH,
            ), "both_metrics_then_policy"
        return (Capability.POLICY_SEARCH,), "policy_with_numeric_context"
    return (Capability.POLICY_SEARCH,), "fallback_policy"

"""Offline evaluation runner (F5): routing, retrieval, spatial and e2e.

All numbers come from running the real code paths:

* routing  - ``app.agents.capabilities.decide_capabilities``
* retrieval- ``mosaa_core`` index + searcher (BM25-only in this environment)
* spatial  - contract planner + read-only repository over a freshly built SQLite
* e2e      - the real graph, real MCP servers and the offline LLM

Usage::

    python -m eval.runner --task all
    python -m eval.runner --task retrieval
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.agents.capabilities import decide_capabilities  # noqa: E402
from app.agents.graph import build_graph  # noqa: E402
from app.config.settings import Settings  # noqa: E402
from app.core.request_scope import request_session  # noqa: E402
from app.mcp.client import MCPClient, MCPServerConfig  # noqa: E402
from app.mcp.tools import build_adapters  # noqa: E402
from app.providers.fake import OfflineLLMProvider  # noqa: E402
from app.repositories.db import create_session_factory, init_schema  # noqa: E402
from app.schemas.common import LatencyBreakdown, TokenUsage  # noqa: E402
from app.tools.registry import ToolRegistry  # noqa: E402
from eval.metrics import (  # noqa: E402
    refusal_accuracy,
    routing_accuracy,
    set_equality,
)
from mcp_servers.spatial_metrics.query import build_plan  # noqa: E402
from mcp_servers.spatial_metrics.repository import SpatialRepository  # noqa: E402
from mosaa_contracts.spatial import SpatialQuery  # noqa: E402
from mosaa_contracts.tool import PolicySearchQuery  # noqa: E402
from mosaa_core.index import PolicyIndex  # noqa: E402
from mosaa_core.search import PolicySearcher  # noqa: E402

DATASET_DIR = REPO_ROOT / "eval" / "dataset"
REPORT_DIR = REPO_ROOT / "eval" / "reports"
FIXTURE_CORPUS = REPO_ROOT / "data" / "fixtures" / "urban_policy"


def load_rows(filename: str) -> list[dict[str, Any]]:
    path = DATASET_DIR / filename
    if not path.exists():
        raise SystemExit(f"dataset missing: {path}")
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def task_routing() -> dict[str, Any]:
    rows = load_rows("routing_60.jsonl")
    pairs: list[tuple[set[str], set[str]]] = []
    failures: list[dict[str, Any]] = []
    for row in rows:
        predicted, rationale = decide_capabilities(row["query"])
        gold = set(row["expected_capabilities"])
        actual = {capability.value for capability in predicted}
        pairs.append((gold, actual))
        if gold != actual:
            failures.append(
                {
                    "id": row["id"],
                    "query": row["query"],
                    "gold": sorted(gold),
                    "predicted": sorted(actual),
                    "rationale": rationale,
                }
            )
    return {
        "task": "routing",
        "n": len(rows),
        "accuracy": routing_accuracy(pairs),
        "failures": failures,
    }


def task_retrieval() -> dict[str, Any]:
    rows = load_rows("retrieval_40.jsonl")
    index = PolicyIndex.build(FIXTURE_CORPUS)
    searcher = PolicySearcher(index)
    p1 = r3 = section_hits = 0
    failures: list[dict[str, Any]] = []
    for row in rows:
        result = searcher.search(PolicySearchQuery(query=row["query"], top_k=3))
        policies = [evidence.policy_id for evidence in result.evidences]
        top = policies[0] if policies else None
        hit = row["expected_policy_id"] in policies
        section_ok = any(
            evidence.policy_id == row["expected_policy_id"]
            and (row.get("expected_section_contains") or "") in (evidence.section or "")
            for evidence in result.evidences
        )
        p1 += int(top == row["expected_policy_id"])
        r3 += int(hit)
        section_hits += int(section_ok)
        if top != row["expected_policy_id"]:
            failures.append(
                {
                    "id": row["id"],
                    "query": row["query"],
                    "expected": row["expected_policy_id"],
                    "got": policies,
                }
            )
    n = len(rows)
    return {
        "task": "retrieval",
        "n": n,
        "p_at_1": p1 / n,
        "r_at_3": r3 / n,
        "section_hit": section_hits / n,
        "failures": failures[:10],
    }


def _build_spatial_db(target: Path) -> None:
    import contextlib
    import io

    spec = importlib.util.spec_from_file_location(
        "build_spatial_db_eval", REPO_ROOT / "scripts" / "build_spatial_db.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with contextlib.redirect_stdout(io.StringIO()):
        assert module.main(["--out", str(target)]) == 0


def task_spatial() -> dict[str, Any]:
    rows = load_rows("spatial_30.jsonl")
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "spatial_metrics.db"
        _build_spatial_db(db_path)
        repo = SpatialRepository(db_path)
        repo.validate()
        matched = 0
        counts = 0
        failures: list[dict[str, Any]] = []
        for row in rows:
            query = SpatialQuery.model_validate(row["query"])
            plan = build_plan(query)
            total = repo.count(plan)
            ids = [item["plot_id"] for item in repo.fetch(plan)]
            exact = set_equality(row["expected_plot_ids"], ids)
            matched += int(exact == 1.0)
            counts += int(total == row["expected_matched_count"])
            if exact != 1.0 or total != row["expected_matched_count"]:
                failures.append(
                    {
                        "id": row["id"],
                        "query": row["query"],
                        "expected_ids": row["expected_plot_ids"],
                        "got_ids": ids,
                        "expected_count": row["expected_matched_count"],
                        "got_count": total,
                    }
                )
    return {
        "task": "spatial",
        "n": len(rows),
        "set_match": matched / len(rows),
        "count_match": counts / len(rows),
        "failures": failures[:10],
    }


def _policy_config() -> MCPServerConfig:
    return MCPServerConfig(
        name="urban_policy",
        command=sys.executable,
        args=("-m", "mcp_servers.urban_policy"),
        cwd=REPO_ROOT,
        timeout_s=30.0,
        tool_allowlist=frozenset({"search_urban_policy"}),
        env={**os.environ, "MOSAA_POLICY_DIR": str(FIXTURE_CORPUS)},
    )


def _spatial_config(db_path: Path) -> MCPServerConfig:
    return MCPServerConfig(
        name="spatial_metrics",
        command=sys.executable,
        args=("-m", "mcp_servers.spatial_metrics"),
        cwd=REPO_ROOT,
        timeout_s=20.0,
        tool_allowlist=frozenset({"query_spatial_metrics"}),
        env={**os.environ, "MOSAA_SPATIAL_DB": str(db_path)},
    )


def _initial_state(question: str) -> dict[str, Any]:
    return {
        "trace_id": "trace-eval",
        "session_id": "sess-eval",
        "user_id": "u_eval",
        "user_query": question,
        "messages": [],
        "summary": "",
        "retrieved_chunks": [],
        "tool_results": [],
        "citations": [],
        "refused": False,
        "step_count": 0,
        "reflection_rounds": 0,
        "token_usage": TokenUsage(),
        "latency": LatencyBreakdown(),
    }


@asynccontextmanager
async def _graph_env(db_path: Path) -> AsyncIterator[Any]:
    registry = ToolRegistry()
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    await init_schema(engine)
    factory = create_session_factory(engine)
    async with AsyncExitStack() as stack:
        for config in (_policy_config(), _spatial_config(db_path)):
            client = await stack.enter_async_context(MCPClient(config))
            for adapter in build_adapters(client):
                registry.register(adapter)
        graph = build_graph(llm=OfflineLLMProvider(), settings=Settings(), registry=registry)
        try:
            yield graph, factory
        finally:
            await engine.dispose()


async def task_e2e() -> dict[str, Any]:
    rows = load_rows("e2e_15.jsonl")
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "spatial_metrics.db"
        _build_spatial_db(db_path)
        passed = 0
        refusal_pairs: list[tuple[bool, bool]] = []
        failures: list[dict[str, Any]] = []
        async with _graph_env(db_path) as (graph, factory):
            for row in rows:
                async with request_session(factory) as session:
                    result = await graph.ainvoke(
                        _initial_state(row["query"]), config={"recursion_limit": 40}
                    )
                    await session.commit()
                tools = [item.name for item in result.get("tool_results") or []]
                answer = str(result.get("final_answer") or "")
                evidence_count = 0
                for item in result.get("tool_results") or []:
                    evidence_count += len((item.output or {}).get("evidences") or [])
                refusal_pairs.append((bool(row["expect_refused"]), bool(result.get("refused"))))
                ok = (
                    bool(result.get("refused")) == bool(row["expect_refused"])
                    and set(row["expect_tools"]) <= set(tools)
                    and all(text in answer for text in row["must_contain"])
                    and evidence_count >= int(row["min_evidence"])
                )
                if row.get("expect_error_code"):
                    ok = ok and result.get("error") == row["expect_error_code"]
                passed += int(ok)
                if not ok:
                    failures.append(
                        {
                            "id": row["id"],
                            "query": row["query"],
                            "refused": result.get("refused"),
                            "error": result.get("error"),
                            "tools": tools,
                            "answer": answer[:120],
                            "checks": {
                                "refused_ok": bool(result.get("refused"))
                                == bool(row["expect_refused"]),
                                "error_ok": row.get("expect_error_code") is None
                                or result.get("error") == row["expect_error_code"],
                                "tools_ok": set(row["expect_tools"]) <= set(tools),
                                "contained": {text: text in answer for text in row["must_contain"]},
                                "evidence_count": evidence_count,
                            },
                        }
                    )
    return {
        "task": "e2e",
        "n": len(rows),
        "pass_rate": passed / len(rows),
        "refusal_accuracy": refusal_accuracy(refusal_pairs),
        "failures": failures,
    }


TASKS = {
    "routing": task_routing,
    "retrieval": task_retrieval,
    "spatial": task_spatial,
}


def _write_report(results: list[dict[str, Any]]) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"run-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run MOSAA offline evaluations.")
    parser.add_argument(
        "--task", choices=["routing", "retrieval", "spatial", "e2e", "all"], default="all"
    )
    args = parser.parse_args(argv)

    results: list[dict[str, Any]] = []
    if args.task in ("routing", "all"):
        results.append(task_routing())
    if args.task in ("retrieval", "all"):
        results.append(task_retrieval())
    if args.task in ("spatial", "all"):
        results.append(task_spatial())
    if args.task in ("e2e", "all"):
        results.append(asyncio.run(task_e2e()))

    for result in results:
        metrics = {key: value for key, value in result.items() if key not in {"task", "failures"}}
        print(
            f"[{result['task']}] "
            + ", ".join(
                f"{key}={value:.3f}" if isinstance(value, float) else f"{key}={value}"
                for key, value in metrics.items()
            )
        )
        for failure in result.get("failures", [])[:3]:
            print(f"  - fail: {failure}")

    path = _write_report(results)
    print(f"report: {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

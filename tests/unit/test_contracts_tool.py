"""Contract tests for the MCP tool envelope and exports (specs/shared/tool-contract.md)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from mosaa_contracts.errors import ERROR_SPECS, ToolErrorCode, spec_for
from mosaa_contracts.schema_export import SCHEMAS, render_files
from mosaa_contracts.tool import (
    CONTRACT_VERSION,
    ENABLED_SCORE_KINDS,
    PolicyEvidence,
    PolicyFilters,
    PolicySearchQuery,
    PolicySearchResult,
    Risk,
    ToolDescriptor,
    ToolError,
    ToolInvocation,
    ToolOutcome,
    ToolOutcomeMeta,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ERROR_CODES = REPO_ROOT / "app" / "core" / "error_codes.py"
SCHEMA_DIR = REPO_ROOT / "mosaa_contracts" / "schema"


def _descriptor(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "search_urban_policy",
        "title": "Policy search",
        "description": "Search urban governance policy text and return citable evidence snippets.",
        "input_schema": {"type": "object", "properties": {}},
        "output_schema": {"type": "object", "properties": {}},
        "risk": "read",
        "idempotent": True,
        "timeout_s": 15,
        "schema_version": CONTRACT_VERSION,
    }
    payload.update(overrides)
    return payload


def _meta(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "latency_ms": 12.5,
        "source": "urban_policy",
        "schema_version": CONTRACT_VERSION,
        "truncated": False,
    }
    payload.update(overrides)
    return payload


def _error(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "code": ToolErrorCode.MCP_UNAVAILABLE.value,
        "message": "policy server is not running",
        "retryable": True,
    }
    payload.update(overrides)
    return payload


def _evidence(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "policy_id": "urban_green_space_2026",
        "chunk_id": "urban_green_space_2026#3",
        "doc_title": "城市绿地率控制与补建义务办法（示例）",
        "section": "第三条 绿地率不足的补建义务",
        "page": None,
        "excerpt": "补建面积 = (规定下限 - 实际绿地率) × 用地面积。",
        "effective_date": "2026-01-01",
        "jurisdiction": "上海市",
        "score": 0.87,
        "score_kind": "rerank",
    }
    payload.update(overrides)
    return payload


def test_descriptor_validation() -> None:
    descriptor = ToolDescriptor.model_validate(_descriptor())
    assert descriptor.risk is Risk.READ
    with pytest.raises(ValidationError):
        ToolDescriptor.model_validate(_descriptor(name="Search-Policy"))
    with pytest.raises(ValidationError):
        ToolDescriptor.model_validate(_descriptor(input_schema={"type": "array"}))
    with pytest.raises(ValidationError):
        # a read tool must be idempotent, otherwise clients cannot retry it
        ToolDescriptor.model_validate(_descriptor(idempotent=False))
    with pytest.raises(ValidationError):
        ToolDescriptor.model_validate(_descriptor(description="too short"))


def test_descriptor_allows_non_idempotent_write() -> None:
    descriptor = ToolDescriptor.model_validate(
        _descriptor(risk="write", idempotent=False, name="update_plot_note")
    )
    assert descriptor.risk is Risk.WRITE


def test_outcome_is_strictly_one_of_two_shapes() -> None:
    ok = ToolOutcome(ok=True, data={"rows": []}, meta=ToolOutcomeMeta.model_validate(_meta()))
    assert ok.error is None

    failure = ToolOutcome(
        ok=False,
        error=ToolError.model_validate(_error()),
        meta=ToolOutcomeMeta.model_validate(_meta()),
    )
    assert failure.data is None

    with pytest.raises(ValidationError):
        ToolOutcome(
            ok=True, data={"rows": []}, error=ToolError.model_validate(_error()), meta=_meta()
        )
    with pytest.raises(ValidationError):
        ToolOutcome(ok=True, meta=_meta())
    with pytest.raises(ValidationError):
        ToolOutcome(ok=False, meta=_meta())
    with pytest.raises(ValidationError):
        ToolOutcome(ok=False, data={}, error=ToolError.model_validate(_error()), meta=_meta())


def test_error_retryability_must_match_the_table() -> None:
    ToolError.model_validate(_error())
    with pytest.raises(ValidationError):
        # MCP_UNAVAILABLE is retryable; claiming otherwise is a contract violation
        ToolError.model_validate(_error(retryable=False))
    with pytest.raises(ValidationError):
        ToolError.model_validate(
            _error(code=ToolErrorCode.INVALID_TOOL_ARGUMENTS.value, retryable=True)
        )


def test_every_code_has_a_mapping() -> None:
    assert set(ERROR_SPECS) == set(ToolErrorCode)
    assert spec_for(ToolErrorCode.INVALID_TOOL_ARGUMENTS).http_status == 400
    assert spec_for(ToolErrorCode.MCP_SCHEMA_MISMATCH).http_status == 502
    assert spec_for(ToolErrorCode.MCP_SCHEMA_MISMATCH).retryable is False
    assert spec_for(ToolErrorCode.SPATIAL_DATA_UNAVAILABLE).http_status == 503


def test_app_error_codes_contain_mapped_targets() -> None:
    """Mapped app codes must exist, except the ones still pending in M1.

    ``specs/shared/tool-contract.md`` §7.2 marks five codes as "new". Until the
    orchestrator actually adds them, they are listed here explicitly so that:

    * mapping to a code that neither exists nor is pending fails immediately;
    * once the codes are added, this test fails until the pending list is
      emptied — the tripwire cannot be forgotten.
    """
    # F4 added the five MCP/domain codes that tool-contract §7.2 promised, so the
    # pending list is now empty: every mapped target must exist in the app enum.
    pending_app_codes: set[str] = set()
    tree = ast.parse(APP_ERROR_CODES.read_text(encoding="utf-8"))
    values: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                values.add(value.value)
    missing = {spec.app_code for spec in ERROR_SPECS.values()} - values
    assert missing == pending_app_codes, (
        "mapped codes missing from app/core/error_codes.py changed. "
        f"expected exactly the documented pending set, got {sorted(missing)}. "
        "If you added them, clear pending_app_codes; if you added a new target, map it to an existing code."
    )


def test_invocation_meta_requires_trace_id() -> None:
    ToolInvocation.model_validate(
        {
            "tool": "search_urban_policy",
            "arguments": {"query": "补建义务"},
            "meta": {"trace_id": "trace-123456", "schema_version": "0.1.0"},
        }
    )
    with pytest.raises(ValidationError):
        ToolInvocation.model_validate(
            {
                "tool": "search_urban_policy",
                "arguments": {},
                "meta": {"trace_id": "short", "schema_version": "0.1.0"},
            }
        )


def test_policy_query_window() -> None:
    PolicySearchQuery.model_validate({"query": "绿地率", "top_k": 5})
    with pytest.raises(ValidationError):
        PolicySearchQuery.model_validate(
            {
                "query": "绿地率",
                "filters": {"effective_after": "2026-06-01", "effective_before": "2026-01-01"},
            }
        )
    with pytest.raises(ValidationError):
        PolicySearchQuery.model_validate({"query": "绿地率", "min_score": -0.1})


def test_policy_result_rules() -> None:
    PolicySearchResult.model_validate(
        {
            "evidences": [_evidence()],
            "returned_count": 1,
            "total": 1,
            "truncated": False,
            "index_version": "2026.12.1",
            "elapsed_ms": 18.0,
        }
    )
    with pytest.raises(ValidationError):
        PolicySearchResult.model_validate(
            {
                "evidences": [_evidence()],
                "returned_count": 2,
                "total": 2,
                "truncated": True,
                "index_version": "2026.12.1",
                "elapsed_ms": 18.0,
            }
        )
    with pytest.raises(ValidationError):
        # results must be sorted by score descending
        PolicySearchResult.model_validate(
            {
                "evidences": [
                    _evidence(chunk_id="c1", score=0.2),
                    _evidence(chunk_id="c2", score=0.9),
                ],
                "returned_count": 2,
                "total": 2,
                "truncated": False,
                "index_version": "2026.12.1",
                "elapsed_ms": 18.0,
            }
        )


def test_evidence_excerpt_is_bounded() -> None:
    PolicyEvidence.model_validate(_evidence())
    with pytest.raises(ValidationError):
        PolicyEvidence.model_validate(_evidence(excerpt="x" * 801))


def test_m1_only_enables_rerank_scores() -> None:
    """Owner decision tool-Q1: the other kinds stay declared but must not be emitted yet."""
    assert ENABLED_SCORE_KINDS == frozenset({"rerank"})
    PolicyEvidence.model_validate(_evidence(score_kind="rerank"))


def test_degraded_flag_defaults_false_and_round_trips() -> None:
    """C3: reduced capability must be expressible without breaking old payloads."""
    meta = ToolOutcomeMeta.model_validate(_meta())
    assert meta.degraded is False

    degraded = ToolOutcomeMeta.model_validate(_meta(degraded=True))
    assert degraded.degraded is True

    envelope = ToolOutcome(ok=True, data={"evidences": []}, meta=degraded).model_dump(mode="json")
    assert envelope["meta"]["degraded"] is True
    assert ToolOutcome.model_validate(envelope).meta.degraded is True


def test_policy_filters_doc_type() -> None:
    PolicyFilters.model_validate({"doc_type": ["plan", "regulation"]})
    with pytest.raises(ValidationError):
        PolicyFilters.model_validate({"doc_type": ["policy"]})


def test_exported_schemas_are_committed_and_in_sync() -> None:
    expected = render_files()
    assert len(SCHEMAS) == len(expected) - 1  # minus manifest.json
    for filename, text in expected.items():
        path = SCHEMA_DIR / filename
        assert path.is_file(), f"{filename} is not committed; run schema_export --out"
        assert path.read_text(encoding="utf-8") == text, f"{filename} drifted from the models"


def test_exported_schemas_are_json() -> None:
    for name in SCHEMAS:
        payload = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
        assert payload["type"] == "object"


def test_contracts_package_does_not_import_upper_layers() -> None:
    """Boundary rule: contracts must stay independent of app/ and mcp_servers/."""
    offenders: list[str] = []
    for path in sorted((REPO_ROOT / "mosaa_contracts").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                if name.split(".")[0] in {"app", "mcp_servers"}:
                    offenders.append(f"{path.name}: {name}")
    assert offenders == [], f"contracts must not import upper layers: {offenders}"


def test_contract_sources_have_no_cjk_or_replacement_chars() -> None:
    """Contracts stay free of CJK so encoding accidents cannot hide.

    A PowerShell round-trip once turned the Chinese district example in
    ``spatial.py`` into mojibake that no test noticed. Chinese belongs in the
    servers, fixtures and docs; the contract package stays ASCII.
    """
    pattern = re.compile(r"[\u4e00-\u9fff\ufffd]")
    package = REPO_ROOT / "mosaa_contracts"
    paths = [*package.rglob("*.py"), *(package / "schema").rglob("*.json")]
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in paths
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"CJK or replacement chars found in contracts: {offenders}"

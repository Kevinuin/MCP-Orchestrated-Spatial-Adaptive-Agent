"""Error code table invariants (F4 T0)."""

from __future__ import annotations

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError

ORCHESTRATION_CODES = {"EVIDENCE_INSUFFICIENT", "EVIDENCE_UNSUPPORTED"}


def test_new_orchestration_codes_exist() -> None:
    values = {code.value for code in ErrorCode}
    assert ORCHESTRATION_CODES <= values


def test_codes_are_unique_and_upper_snake() -> None:
    values = [code.value for code in ErrorCode]
    assert len(values) == len(set(values))
    for value in values:
        assert value == value.upper()
        assert all(char.isalnum() or char == "_" for char in value)


def test_legacy_codes_are_preserved() -> None:
    """Renaming an existing code would break clients and logs."""
    legacy = {
        "INVALID_REQUEST",
        "QUERY_OUT_OF_SCOPE",
        "HALLUCINATION_DETECTED",
        "TOOL_EXECUTION_FAILED",
        "RETRIEVAL_TIMEOUT",
        "MCP_TIMEOUT",
    }
    assert legacy - {code.value for code in ErrorCode} == set()


def test_app_error_accepts_new_codes() -> None:
    error = AppError("insufficient", error_code=ErrorCode.EVIDENCE_INSUFFICIENT, http_status=200)
    assert error.error_code is ErrorCode.EVIDENCE_INSUFFICIENT
    assert error.message == "insufficient"

"""Tests for decoding server payloads into ``ToolOutcome`` (no process involved)."""

from __future__ import annotations

import pytest

from app.mcp.client import PayloadError, decode_tool_payload
from mosaa_contracts.tool import ToolErrorCode


def _meta(source: str = "spatial_metrics") -> dict[str, object]:
    return {
        "latency_ms": 1.5,
        "source": source,
        "schema_version": "1.1.0",
        "truncated": False,
    }


def test_envelope_is_passed_through_and_validated() -> None:
    payload = {
        "ok": True,
        "data": {"rows": [], "matched_count": 0},
        "error": None,
        "meta": _meta(),
    }
    outcome = decode_tool_payload(payload, source="spatial_metrics", latency_ms=9.0)
    assert outcome.ok is True
    assert outcome.data == {"rows": [], "matched_count": 0}
    assert outcome.meta.latency_ms == 1.5  # server-measured latency wins


def test_error_envelope_is_preserved() -> None:
    payload = {
        "ok": False,
        "data": None,
        "error": {
            "code": ToolErrorCode.SPATIAL_DATA_UNAVAILABLE.value,
            "message": "database not found",
            "retryable": True,
        },
        "meta": _meta(),
    }
    outcome = decode_tool_payload(payload, source="spatial_metrics", latency_ms=9.0)
    assert outcome.ok is False
    assert outcome.error is not None
    assert outcome.error.code is ToolErrorCode.SPATIAL_DATA_UNAVAILABLE
    assert outcome.error.retryable is True


def test_source_mismatch_is_a_payload_error() -> None:
    payload = {"ok": True, "data": {}, "meta": _meta(source="urban_policy")}
    with pytest.raises(PayloadError):
        decode_tool_payload(payload, source="spatial_metrics", latency_ms=1.0)


def test_broken_envelope_is_a_payload_error() -> None:
    # ok=true with an error, and missing required meta fields
    with pytest.raises(PayloadError):
        decode_tool_payload(
            {"ok": True, "data": {}, "meta": {"source": "spatial_metrics"}},
            source="spatial_metrics",
            latency_ms=1.0,
        )
    with pytest.raises(PayloadError):
        decode_tool_payload(
            {
                "ok": True,
                "error": {"code": "MCP_TIMEOUT", "message": "x", "retryable": True},
                "meta": _meta(),
            },
            source="spatial_metrics",
            latency_ms=1.0,
        )


def test_legacy_bare_data_is_wrapped() -> None:
    outcome = decode_tool_payload(
        {"rows": [], "truncated": True}, source="spatial_metrics", latency_ms=4.2
    )
    assert outcome.ok is True
    assert outcome.meta.latency_ms == 4.2
    assert outcome.meta.truncated is True

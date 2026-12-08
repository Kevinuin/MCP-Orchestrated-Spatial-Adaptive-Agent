"""Chat schema backward-compatibility tests (F5 T1)."""

from __future__ import annotations

from app.schemas.chat import ChatResponse


def _legacy_payload() -> dict:
    """Exactly what an older client (pre-F5) sends/expects."""
    return {
        "answer": "按第三条规定应承担补建义务。",
        "session_id": "sess_1",
        "trace_id": "trace_1",
        "intent": "policy_question",
        "complexity": "single_hop",
        "strategy": "agent",
        "citations": [],
        "pending_action": None,
        "refused": False,
        "error_code": None,
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "latency": {"total_ms": 12.0},
    }


def test_legacy_payload_still_validates_with_defaults() -> None:
    response = ChatResponse.model_validate(_legacy_payload())
    assert response.answer.startswith("按第三条")
    assert response.evidences == []
    assert response.spatial is None
    assert response.reflection is None
    assert response.tools == []
    assert response.degraded is False
    assert response.capabilities == []


def test_new_payload_round_trips() -> None:
    payload = _legacy_payload()
    payload.update(
        {
            "capabilities": ["policy_search"],
            "capability_rationale": "policy_only",
            "evidences": [
                {
                    "policy_id": "green",
                    "doc_title": "绿地政策",
                    "section": "第三条",
                    "excerpt": "应承担补建义务",
                    "score": 3.2,
                    "score_kind": "bm25",
                }
            ],
            "degraded": True,
            "index_version": "policy-abc",
        }
    )
    response = ChatResponse.model_validate(payload)
    dumped = response.model_dump(mode="json")
    assert dumped["evidences"][0]["score"] == 3.2
    assert dumped["degraded"] is True
    assert dumped["index_version"] == "policy-abc"


def test_old_keys_keep_their_types() -> None:
    response = ChatResponse.model_validate(_legacy_payload())
    assert isinstance(response.answer, str)
    assert isinstance(response.refused, bool)
    assert response.citations == []

"""HTTP layer tests with a stub chat service (F5 T2): wiring + SSE framing."""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_container
from app.api.routes import chat as chat_routes
from app.schemas.chat import ChatResponse


class _StubService:
    def __init__(self) -> None:
        self.response = ChatResponse(
            answer="按第三条规定应承担补建义务。",
            session_id="sess_1",
            trace_id="trace_1",
            refused=False,
            capabilities=["policy_search"],
            evidences=[
                {
                    "policy_id": "urban_green_space_2026",
                    "doc_title": "绿地政策",
                    "section": "第三条 补建义务",
                    "excerpt": "应承担补建义务",
                    "score": 5.0,
                    "score_kind": "bm25",
                }
            ],
            degraded=True,
            index_version="policy-abc",
        )

    async def chat(self, request, *, trace_id: str):  # noqa: ANN001
        return self.response.model_copy(update={"trace_id": trace_id})

    async def stream(self, request, *, trace_id: str):  # noqa: ANN001
        yield {"event": "started", "trace_id": trace_id}
        yield {
            "event": "node",
            "node": "route_capabilities",
            "reflection": {"status": "sufficient", "action": "continue", "attempt": 0},
        }
        yield {
            "event": "tool",
            "name": "search_urban_policy",
            "success": True,
            "summary": "1 条证据",
            "degraded": True,
        }
        yield {"event": "answer", "data": self.response.model_dump(mode="json")}
        yield {"event": "done", "trace_id": trace_id}


def _client() -> TestClient:
    app = FastAPI()

    @app.middleware("http")
    async def trace(request, call_next):
        request.state.trace_id = "trace-api-test"
        return await call_next(request)

    app.include_router(chat_routes.router, prefix="/api/v1")
    app.dependency_overrides[get_container] = lambda: SimpleNamespace(chat_service=_StubService())
    return TestClient(app)


def test_chat_returns_structured_fields() -> None:
    with _client() as client:
        response = client.post("/api/v1/chat", json={"message": "补建义务", "user_id": "u_demo"})

    assert response.status_code == 200
    body = response.json()
    assert body["evidences"][0]["section"] == "第三条 补建义务"
    assert body["capabilities"] == ["policy_search"]
    assert body["degraded"] is True
    assert body["index_version"] == "policy-abc"
    assert body["trace_id"] == "trace-api-test"


def test_stream_event_order_and_payload() -> None:
    with _client() as client:
        with client.stream(
            "POST", "/api/v1/chat/stream", json={"message": "补建义务", "user_id": "u_demo"}
        ) as response:
            assert response.status_code == 200
            lines = [line for line in response.iter_lines() if line]

    events = []
    for line in lines:
        text = line[5:].strip() if line.startswith("data:") else line
        if text.startswith("{"):
            events.append(json.loads(text))
    kinds = [event["event"] for event in events]
    assert kinds[0] == "started"
    assert "tool" in kinds and "answer" in kinds and kinds[-1] == "done"
    assert kinds.index("node") < kinds.index("tool") < kinds.index("answer")

    answer = next(event for event in events if event["event"] == "answer")
    assert answer["data"]["evidences"]
    tool = next(event for event in events if event["event"] == "tool")
    assert tool["name"] == "search_urban_policy" and tool["degraded"] is True

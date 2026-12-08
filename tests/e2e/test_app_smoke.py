"""Smoke test: the real app factory boots without MCP subprocesses.

Tool-backed flows are covered by ``tests/integration`` against live MCP servers;
this file only guards the HTTP shell (middleware, error envelope, greetings) so
the suite does not depend on stdin/stdout process teardown.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config.settings import clear_settings_cache
from app.main import create_app


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MCP_ENABLED", "false")
    clear_settings_cache()
    with TestClient(create_app()) as test_client:
        yield test_client
    clear_settings_cache()


def test_health_and_ready(client: TestClient) -> None:
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/ready").status_code == 200


def test_greeting_does_not_need_tools(client: TestClient) -> None:
    response = client.post("/api/v1/chat", json={"message": "你好", "user_id": "u_demo"})
    assert response.status_code == 200
    body = response.json()
    assert body["refused"] is False
    assert "空间政策助手" in body["answer"]
    assert "x-trace-id" in response.headers


def test_empty_message_is_invalid_request(client: TestClient) -> None:
    response = client.post("/api/v1/chat", json={"message": "", "user_id": "u_demo"})
    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "INVALID_REQUEST"
    assert body["trace_id"]


def test_admin_tools_empty_without_mcp(client: TestClient) -> None:
    response = client.get("/api/v1/admin/tools")
    assert response.status_code == 200
    assert response.json() == {"tools": [], "count": 0}

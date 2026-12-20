"""阶段 1 基础测试：健康检查与 Mock LLM。"""

import json

from fastapi.testclient import TestClient

from app.core.llm import LLMMessage, MockLLMClient
from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "finance-audit"
    assert body["llm_provider"] == "mock"
    assert body["database"] == "ok"


def test_mock_llm_returns_structured_response() -> None:
    response = MockLLMClient().chat([LLMMessage(role="user", content="测试")])
    payload = json.loads(response.content)
    assert payload["mock"] is True
    assert payload["prompt_chars"] == 2
    assert response.is_mock is True


def test_mock_llm_supports_json_extraction_mode() -> None:
    response = MockLLMClient().chat(
        [LLMMessage(role="user", content="请抽取字段")],
        response_format={"type": "json_object"},
    )
    payload = json.loads(response.content)
    assert payload["fields"] == {}
    assert payload["confidence"] == 0.0
    assert payload["missing_fields"] == []
    assert "Mock" in payload["notes"][0]
    assert response.is_mock is True

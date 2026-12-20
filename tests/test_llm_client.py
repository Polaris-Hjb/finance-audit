"""OpenAI 兼容 LLM 客户端测试：请求格式、响应解析、重试与错误处理。"""

import json

import httpx
import pytest

import app.core.llm as llm_module
from app.core.llm import LLMError, LLMMessage, OpenAICompatibleLLMClient


def make_client(handler, **overrides) -> OpenAICompatibleLLMClient:
    params = {
        "base_url": "https://api.example.com/",
        "api_key": "test-key",
        "model": "test-model",
        "timeout_seconds": 5.0,
        "max_retries": 0,
        "transport": httpx.MockTransport(handler),
    }
    params.update(overrides)
    return OpenAICompatibleLLMClient(**params)


def test_chat_sends_openai_compatible_payload_and_parses_response() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["method"] = request.method
        captured["authorization"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "test-model-2026",
                "choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            },
        )

    client = make_client(handler)
    response = client.chat(
        [LLMMessage(role="system", content="系统提示"), LLMMessage(role="user", content="抽取字段")],
        temperature=0.0,
        response_format={"type": "json_object"},
    )

    assert captured["url"] == "https://api.example.com/chat/completions"
    assert captured["method"] == "POST"
    assert captured["authorization"] == "Bearer test-key"
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["temperature"] == 0.0
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert captured["payload"]["messages"][0] == {"role": "system", "content": "系统提示"}
    assert response.content == '{"ok": true}'
    assert response.model == "test-model-2026"
    assert response.prompt_tokens == 12
    assert response.completion_tokens == 5
    assert response.is_mock is False
    assert response.latency_ms >= 0


def test_chat_retries_retryable_status_and_then_succeeds(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="service unavailable")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    client = make_client(handler, max_retries=2)
    response = client.chat([LLMMessage(role="user", content="测试")])

    assert calls == 2
    assert sleeps == [1.0]
    assert response.content == '{"ok": true}'


def test_chat_does_not_retry_non_retryable_status(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, text="bad request")

    client = make_client(handler, max_retries=2)
    with pytest.raises(LLMError, match="HTTP 400"):
        client.chat([LLMMessage(role="user", content="测试")])

    assert calls == 1
    assert sleeps == []


def test_chat_raises_after_retries_exhausted(monkeypatch) -> None:
    monkeypatch.setattr(llm_module.time, "sleep", lambda seconds: None)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("连接失败", request=request)

    client = make_client(handler, max_retries=1)
    with pytest.raises(LLMError, match="网络请求失败"):
        client.chat([LLMMessage(role="user", content="测试")])

    assert calls == 2


def test_chat_rejects_malformed_response_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    client = make_client(handler)
    with pytest.raises(LLMError, match="响应格式异常"):
        client.chat([LLMMessage(role="user", content="测试")])


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"base_url": " "}, "LLM_BASE_URL"),
        ({"api_key": " "}, "LLM_API_KEY"),
        ({"model": " "}, "LLM_MODEL"),
    ],
)
def test_client_requires_complete_configuration(overrides, message) -> None:
    with pytest.raises(LLMError, match=message):
        make_client(lambda request: httpx.Response(200), **overrides)

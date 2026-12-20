"""LLM 客户端统一封装：业务代码只依赖 LLMClient 接口，不直接绑定供应商。"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

_RETRYABLE_STATUS_CODES = {408, 409, 429, 500, 502, 503, 504}
_RETRY_BACKOFF_SECONDS = 1.0


class LLMError(RuntimeError):
    """LLM 调用相关错误。"""


@dataclass
class LLMMessage:
    """统一的对话消息结构。"""

    role: str
    content: str


@dataclass
class LLMResponse:
    """统一的响应结构，便于记录耗时与 Token。"""

    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    is_mock: bool = False


class LLMClient(Protocol):
    """LLM 客户端协议：真实供应商实现与 Mock 实现遵循同一接口。"""

    def chat(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.0,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """发送对话请求并返回统一响应。"""
        ...


class MockLLMClient:
    """Mock 客户端：无需密钥即可跑通链路，返回确定性 JSON。"""

    model = "mock-llm"

    def chat(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.0,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        started = time.perf_counter()
        prompt_chars = sum(len(message.content) for message in messages)
        if response_format is not None:
            # 结构化抽取模式：返回可通过字段校验的空结果，便于无密钥时离线跑通链路
            payload = {
                "fields": {},
                "confidence": 0.0,
                "field_confidence": {},
                "missing_fields": [],
                "notes": ["Mock LLM 响应，未执行真实模型抽取"],
                "answer": "Mock 模式未接入真实模型，无法生成制度问答回答。",
                "cited_chunk_ids": [],
                "insufficient_evidence": True,
            }
        else:
            payload = {
                "mock": True,
                "message": "Mock LLM 响应",
                "prompt_chars": prompt_chars,
            }
        content = json.dumps(payload, ensure_ascii=False)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return LLMResponse(
            content=content,
            model=self.model,
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=latency_ms,
            is_mock=True,
        )


class OpenAICompatibleLLMClient:
    """OpenAI 兼容协议的聊天补全客户端，DeepSeek 等服务均可直接使用。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not base_url.strip():
            raise LLMError("LLM_BASE_URL 未配置")
        if not api_key.strip():
            raise LLMError("LLM_API_KEY 未配置")
        if not model.strip():
            raise LLMError("LLM_MODEL 未配置")
        self.base_url = base_url.strip().rstrip("/")
        self._api_key = api_key.strip()
        self.model = model.strip()
        self.max_retries = max(0, max_retries)
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def chat(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.0,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """发送聊天补全请求；网络异常、限流与 5xx 会按配置自动重试。"""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": message.role, "content": message.content} for message in messages],
            "temperature": temperature,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        attempts = self.max_retries + 1
        last_error = ""
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            try:
                response = self._client.post(self.endpoint, headers=headers, json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"网络请求失败：{exc}"
                if attempt < attempts:
                    time.sleep(_RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1)))
                    continue
                raise LLMError(f"LLM 请求失败：{last_error}") from exc

            latency_ms = int((time.perf_counter() - started) * 1000)
            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = f"HTTP {response.status_code}：{response.text[:300]}"
                if attempt < attempts:
                    time.sleep(_RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1)))
                    continue
                raise LLMError(f"LLM 请求失败（已重试 {self.max_retries} 次）：{last_error}")
            if response.status_code >= 400:
                raise LLMError(f"LLM 请求失败（HTTP {response.status_code}）：{response.text[:300]}")

            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMError(f"LLM 响应格式异常：{response.text[:300]}") from exc
            if not isinstance(content, str):
                content = ""
            usage = data.get("usage") or {}
            return LLMResponse(
                content=content,
                model=str(data.get("model") or self.model),
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                latency_ms=latency_ms,
                is_mock=False,
            )

        raise LLMError(f"LLM 请求失败：{last_error or '未知错误'}")


def create_llm_client() -> LLMClient:
    """按配置创建 LLM 客户端，支持 mock 与 openai_compatible。"""
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMClient()
    if provider in {"openai", "openai_compatible"}:
        return OpenAICompatibleLLMClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    raise LLMError(f"不支持的 LLM_PROVIDER: {settings.llm_provider}")


@lru_cache
def get_llm_client() -> LLMClient:
    """FastAPI 依赖：缓存客户端实例，测试可通过 dependency_overrides 替换。"""
    return create_llm_client()

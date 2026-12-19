"""LLM 客户端统一封装：业务代码只依赖 LLMClient 接口，不直接绑定供应商。"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import get_settings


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


def create_llm_client() -> LLMClient:
    """按配置创建 LLM 客户端；真实 OpenAI 兼容实现将在阶段 3 接入。"""
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMClient()
    if provider in {"openai", "openai_compatible"}:
        raise LLMError("真实 LLM 客户端将在阶段 3 接入，当前请将 LLM_PROVIDER 设为 mock")
    raise LLMError(f"不支持的 LLM_PROVIDER: {settings.llm_provider}")

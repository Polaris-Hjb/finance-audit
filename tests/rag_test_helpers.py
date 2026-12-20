"""RAG 测试公共辅助：确定性嵌入、假 LLM 与测试制度文档。"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.llm import LLMResponse


class KeywordEmbedder:
    """按关键词命中构造向量的测试嵌入器，不加载真实模型，结果完全确定。"""

    KEYWORDS = ["住宿", "差旅", "招待", "合同", "发票", "报销", "黑名单", "审批", "时限", "付款", "预算"]

    def __init__(self) -> None:
        self.dim = len(self.KEYWORDS) + 1

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        matched = False
        for index, keyword in enumerate(self.KEYWORDS):
            if keyword in text:
                vector[index] = 1.0
                matched = True
        if not matched:
            vector[-1] = 1.0
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FakeRagLLM:
    """按预设顺序返回问答 JSON 或抛出异常的测试模型客户端。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "temperature": temperature,
                "response_format": response_format,
            }
        )
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        content = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return LLMResponse(
            content=content,
            model="fake-rag-model",
            prompt_tokens=50,
            completion_tokens=20,
            latency_ms=120,
        )


def write_test_policies(policy_dir: Path) -> int:
    """写入 3 个迷你制度文档，返回文档数量。"""
    policy_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "差旅费管理办法.md": """# 差旅费管理办法

## 住宿费标准

北京、上海等一线城市住宿费每人每晚不超过 500 元，其他城市每人每晚不超过 350 元。住宿费超标部分由个人承担。

## 报销时限

员工应在出差结束后 15 个工作日内提交差旅费报销单，逾期需附书面说明。
""",
        "业务招待费管理办法.md": """# 业务招待费管理办法

## 开支标准

业务招待费单次总额不得超过 500 元，陪同及招待对象人均消费不得超过 150 元，且需要事前申请审批。
""",
        "采购合同与付款管理办法.md": """# 采购合同与付款管理办法

## 付款控制

合同累计付款金额不得超过合同金额，超过合同金额的应签订补充协议并重新履行审批。
""",
    }
    for name, content in files.items():
        (policy_dir / name).write_text(content, encoding="utf-8")
    return len(files)

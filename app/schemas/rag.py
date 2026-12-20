"""RAG 问答接口与 LLM 输出校验模型。"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RagAskRequest(BaseModel):
    """制度问答请求。"""

    question: str = Field(min_length=1, max_length=500)
    top_k: int | None = Field(default=None, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def _strip_question(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("问题不能为空")
        return stripped


class RagCitationRead(BaseModel):
    """回答引用的制度片段。"""

    index: int
    chunk_id: str
    policy_title: str
    section: str
    source_file: str
    chunk_index: int
    score: float
    excerpt: str


class RagAnswerRead(BaseModel):
    """制度问答响应。"""

    model_config = ConfigDict(from_attributes=True)

    question: str
    answer: str
    refused: bool
    citations: list[RagCitationRead] = Field(default_factory=list)
    retrieved_count: int = 0
    top_score: float | None = None
    model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 0


class RagReindexRead(BaseModel):
    """重建制度索引结果。"""

    model_config = ConfigDict(from_attributes=True)

    document_count: int
    chunk_count: int
    embedding_model: str = ""


class RagModelResponse(BaseModel):
    """LLM 返回的问答 JSON 外层结构，做必要的容错归一化。"""

    model_config = ConfigDict(extra="ignore")

    answer: str = ""
    cited_chunk_ids: list[int] = Field(default_factory=list)
    insufficient_evidence: bool = False

    @field_validator("answer", mode="before")
    @classmethod
    def _normalize_answer(cls, value: object) -> str:
        return "" if value is None else str(value)

    @field_validator("cited_chunk_ids", mode="before")
    @classmethod
    def _normalize_citations(cls, value: object) -> list[int]:
        if value is None:
            return []
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return [int(value)]
        if isinstance(value, str):
            return [int(item) for item in re.findall(r"\d+", value)]
        if isinstance(value, list):
            result: list[int] = []
            for item in value:
                try:
                    result.append(int(item))
                except (TypeError, ValueError):
                    continue
            return result
        return []

    @field_validator("insufficient_evidence", mode="before")
    @classmethod
    def _normalize_flag(cls, value: object) -> bool:
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "是"}:
                return True
            if lowered in {"false", "0", "no", "否"}:
                return False
        return bool(value)

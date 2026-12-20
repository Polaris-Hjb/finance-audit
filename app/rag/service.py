"""制度 RAG 问答服务：索引构建、向量检索、引用回答与无依据拒答。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.config import get_settings, resolve_project_path
from app.core.json_utils import parse_json_object
from app.core.llm import LLMClient, LLMError, LLMMessage, get_llm_client
from app.prompts.rag import build_rag_messages, build_rag_repair_message
from app.rag.chunking import DEFAULT_MAX_CHARS, build_policy_chunks
from app.rag.embeddings import Embedder, FastEmbedder
from app.rag.vector_store import PolicyVectorStore, RetrievedChunk
from app.schemas.rag import RagModelResponse

logger = logging.getLogger(__name__)

REFUSAL_MESSAGE = "根据现有财务制度无法回答该问题。"
MAX_RAG_ATTEMPTS = 2


class RagError(RuntimeError):
    """RAG 问答相关错误。"""


class RagNotReadyError(RagError):
    """制度目录为空或向量索引尚未建立。"""


class RagIndexError(RagError):
    """制度向量索引构建失败。"""


class RagAnswerError(RagError):
    """LLM 问答调用或输出校验失败。"""


@dataclass
class ReindexResult:
    """重建索引结果。"""

    document_count: int
    chunk_count: int
    embedding_model: str = ""


@dataclass
class RagAnswer:
    """制度问答结果与调用元数据。"""

    question: str
    answer: str
    refused: bool
    citations: list[dict[str, Any]] = field(default_factory=list)
    retrieved_count: int = 0
    top_score: float | None = None
    model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 0


class RagService:
    """制度 RAG 问答核心流程。"""

    def __init__(
        self,
        *,
        embedder: Embedder,
        store: PolicyVectorStore,
        llm: LLMClient,
        policy_dir: str | Path,
        embedding_model: str = "",
        top_k: int = 4,
        min_score: float = 0.35,
        max_chunk_chars: int = DEFAULT_MAX_CHARS,
    ) -> None:
        self.embedder = embedder
        self.store = store
        self.llm = llm
        self.policy_dir = Path(policy_dir)
        self.embedding_model = embedding_model
        self.top_k = top_k
        self.min_score = min_score
        self.max_chunk_chars = max_chunk_chars

    def reindex(self) -> ReindexResult:
        """读取制度文档、向量化并重建 Chroma 集合。"""
        chunks, document_count = build_policy_chunks(self.policy_dir, self.max_chunk_chars)
        if document_count == 0 or not chunks:
            raise RagNotReadyError("制度目录中未找到可用的制度文档，请检查 data/policies")
        try:
            embeddings = self.embedder.embed_documents([chunk.text for chunk in chunks])
            chunk_count = self.store.rebuild(chunks, embeddings)
        except Exception as exc:
            raise RagIndexError(f"制度向量索引构建失败：{exc}") from exc
        return ReindexResult(
            document_count=document_count,
            chunk_count=chunk_count,
            embedding_model=self.embedding_model,
        )

    def _ensure_index(self) -> None:
        if self.store.count() == 0:
            self.reindex()

    def ask(
        self,
        question: str,
        *,
        top_k: int | None = None,
        min_score: float | None = None,
    ) -> RagAnswer:
        """回答问题：检索无命中或证据不足时拒答，有依据时返回带引用的答案。"""
        cleaned_question = question.strip()
        if not cleaned_question:
            raise ValueError("问题不能为空")
        self._ensure_index()

        effective_top_k = top_k if top_k is not None else self.top_k
        threshold = self.min_score if min_score is None else min_score
        try:
            query_vector = self.embedder.embed_query(cleaned_question)
        except Exception as exc:
            raise RagAnswerError(f"问题向量化失败：{exc}") from exc
        hits = self.store.search(query_vector, effective_top_k)
        top_score = round(hits[0].score, 4) if hits else None
        relevant = [hit for hit in hits if hit.score >= threshold]
        if not relevant:
            return RagAnswer(
                question=cleaned_question,
                answer=REFUSAL_MESSAGE,
                refused=True,
                citations=[],
                retrieved_count=len(hits),
                top_score=top_score,
            )

        contexts = [(index, hit.text) for index, hit in enumerate(relevant, start=1)]
        messages = build_rag_messages(cleaned_question, contexts)
        prompt_tokens = 0
        completion_tokens = 0
        latency_ms = 0
        model_name: str | None = None
        attempts = 0
        last_error = ""
        parsed: RagModelResponse | None = None

        for attempt in range(1, MAX_RAG_ATTEMPTS + 1):
            attempts = attempt
            try:
                response = self.llm.chat(
                    messages,
                    temperature=0.0,
                    response_format={"type": "json_object"},
                )
            except LLMError as exc:
                raise RagAnswerError(str(exc)) from exc
            prompt_tokens += response.prompt_tokens
            completion_tokens += response.completion_tokens
            latency_ms += response.latency_ms
            model_name = response.model
            try:
                payload = parse_json_object(response.content)
                parsed = RagModelResponse.model_validate(payload)
                break
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)
                if attempt < MAX_RAG_ATTEMPTS:
                    repair_messages: list[LLMMessage] = []
                    if response.content.strip():
                        repair_messages.append(LLMMessage(role="assistant", content=response.content))
                    repair_messages.append(build_rag_repair_message(last_error))
                    messages = [*messages, *repair_messages]

        if parsed is None:
            raise RagAnswerError(f"LLM 回答结果校验失败：{last_error[:500]}")

        answer_text = (parsed.answer or "").strip()
        valid_ids = sorted({index for index in parsed.cited_chunk_ids if 1 <= index <= len(relevant)})
        base_meta = {
            "question": cleaned_question,
            "retrieved_count": len(hits),
            "top_score": top_score,
            "model": model_name,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": latency_ms,
            "attempts": attempts,
        }
        if parsed.insufficient_evidence or not answer_text or not valid_ids:
            return RagAnswer(answer=REFUSAL_MESSAGE, refused=True, citations=[], **base_meta)

        citations = [self._build_citation(index, relevant[index - 1]) for index in valid_ids]
        return RagAnswer(answer=answer_text, refused=False, citations=citations, **base_meta)

    @staticmethod
    def _build_citation(index: int, hit: RetrievedChunk) -> dict[str, Any]:
        metadata = hit.metadata or {}
        lines = hit.text.split("\n", 1)
        excerpt = lines[1] if len(lines) > 1 else hit.text
        excerpt = excerpt.strip().replace("\n", " ")
        if len(excerpt) > 160:
            excerpt = excerpt[:160] + "…"
        return {
            "index": index,
            "chunk_id": hit.chunk_id,
            "policy_title": str(metadata.get("policy_title") or ""),
            "section": str(metadata.get("section") or ""),
            "source_file": str(metadata.get("source_file") or ""),
            "chunk_index": int(metadata.get("chunk_index") or 0),
            "score": round(hit.score, 4),
            "excerpt": excerpt,
        }


def build_rag_service(*, llm: LLMClient | None = None) -> RagService:
    """按应用配置组装真实 RAG 服务（加载本地嵌入模型与 Chroma）。"""
    settings = get_settings()
    embedder = FastEmbedder(
        settings.embedding_model,
        resolve_project_path(settings.embedding_cache_dir),
    )
    store = PolicyVectorStore(resolve_project_path(settings.chroma_persist_dir))
    return RagService(
        embedder=embedder,
        store=store,
        llm=llm if llm is not None else get_llm_client(),
        policy_dir=resolve_project_path(settings.policies_dir),
        embedding_model=settings.embedding_model,
        top_k=settings.rag_top_k,
        min_score=settings.rag_min_score,
    )


@lru_cache
def get_rag_service() -> RagService:
    """FastAPI 依赖：缓存嵌入模型、Chroma 客户端与 LLM 客户端，测试可覆盖。"""
    return build_rag_service()

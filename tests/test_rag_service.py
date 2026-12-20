"""制度 RAG 服务测试：真实 Chroma 检索 + 测试嵌入器 + 假 LLM。"""

import pytest

from app.core.llm import LLMError
from app.rag.service import (
    REFUSAL_MESSAGE,
    RagAnswerError,
    RagNotReadyError,
    RagService,
    ReindexResult,
)
from app.rag.vector_store import PolicyVectorStore
from tests.rag_test_helpers import FakeRagLLM, KeywordEmbedder, write_test_policies


def build_service(tmp_path, llm, *, min_score: float = 0.3, top_k: int = 3) -> RagService:
    policy_dir = tmp_path / "policies"
    write_test_policies(policy_dir)
    store = PolicyVectorStore(tmp_path / "chroma")
    return RagService(
        embedder=KeywordEmbedder(),
        store=store,
        llm=llm,
        policy_dir=policy_dir,
        embedding_model="fake-embedder",
        top_k=top_k,
        min_score=min_score,
    )


def valid_answer_payload(**overrides) -> dict:
    payload = {
        "answer": "北京、上海等一线城市住宿费每人每晚不超过 500 元。",
        "cited_chunk_ids": [1],
        "insufficient_evidence": False,
    }
    payload.update(overrides)
    return payload


def test_reindex_builds_chroma_collection(tmp_path) -> None:
    service = build_service(tmp_path, FakeRagLLM([valid_answer_payload()]))

    result = service.reindex()

    assert isinstance(result, ReindexResult)
    assert result.document_count == 3
    assert result.chunk_count == 4
    assert result.embedding_model == "fake-embedder"
    assert service.store.count() == 4


def test_reindex_is_idempotent_and_applies_policy_changes(tmp_path) -> None:
    service = build_service(tmp_path, FakeRagLLM([valid_answer_payload()]))
    first = service.reindex()
    second = service.reindex()
    assert first.chunk_count == second.chunk_count == service.store.count()

    (tmp_path / "policies" / "预算管理办法.md").write_text(
        "# 预算管理办法\n\n## 预算控制\n\n各部门预算支出不得超过年度预算。\n",
        encoding="utf-8",
    )
    third = service.reindex()
    assert third.document_count == 4
    assert third.chunk_count > second.chunk_count


def test_ask_returns_answer_with_citations_and_metadata(tmp_path) -> None:
    llm = FakeRagLLM([valid_answer_payload()])
    service = build_service(tmp_path, llm)

    answer = service.ask("上海出差住宿费标准是多少？")

    assert answer.refused is False
    assert "500" in answer.answer
    assert answer.retrieved_count >= 1
    assert answer.top_score is not None and answer.top_score >= 0.3
    assert answer.model == "fake-rag-model"
    assert answer.prompt_tokens == 50
    assert answer.completion_tokens == 20
    assert answer.latency_ms == 120
    assert answer.attempts == 1
    assert len(answer.citations) == 1
    citation = answer.citations[0]
    assert citation["index"] == 1
    assert citation["policy_title"] == "差旅费管理办法"
    assert citation["section"] == "住宿费标准"
    assert citation["source_file"] == "差旅费管理办法.md"
    assert citation["chunk_index"] == 0
    assert citation["score"] >= 0.3
    assert "500 元" in citation["excerpt"]
    assert len(llm.calls) == 1
    assert llm.calls[0]["response_format"] == {"type": "json_object"}
    user_message = llm.calls[0]["messages"][1].content
    assert "[1]" in user_message and "500 元" in user_message and "上海出差住宿费标准是多少？" in user_message


def test_ask_refuses_without_retrieval_evidence_and_skips_llm(tmp_path) -> None:
    llm = FakeRagLLM([valid_answer_payload()])
    service = build_service(tmp_path, llm)

    answer = service.ask("公司年会抽奖奖品如何处理？")

    assert answer.refused is True
    assert answer.answer == REFUSAL_MESSAGE
    assert answer.citations == []
    assert answer.attempts == 0
    assert answer.model is None
    assert llm.calls == []


def test_ask_refuses_when_llm_reports_insufficient_evidence(tmp_path) -> None:
    llm = FakeRagLLM(
        [
            {
                "answer": "制度片段没有相关规定。",
                "cited_chunk_ids": [],
                "insufficient_evidence": True,
            }
        ]
    )
    service = build_service(tmp_path, llm)

    answer = service.ask("上海出差住宿费标准是多少？")

    assert answer.refused is True
    assert answer.answer == REFUSAL_MESSAGE
    assert answer.citations == []
    assert answer.attempts == 1
    assert answer.model == "fake-rag-model"
    assert len(llm.calls) == 1


def test_ask_refuses_when_citations_are_invalid(tmp_path) -> None:
    llm = FakeRagLLM([valid_answer_payload(cited_chunk_ids=[99])])
    service = build_service(tmp_path, llm)

    answer = service.ask("上海出差住宿费标准是多少？")

    assert answer.refused is True
    assert answer.citations == []
    assert answer.answer == REFUSAL_MESSAGE


def test_ask_repairs_invalid_json_with_second_attempt(tmp_path) -> None:
    llm = FakeRagLLM(["这不是 JSON", valid_answer_payload()])
    service = build_service(tmp_path, llm)

    answer = service.ask("上海出差住宿费标准是多少？")

    assert answer.refused is False
    assert answer.attempts == 2
    assert answer.prompt_tokens == 100
    assert answer.completion_tokens == 40
    assert len(llm.calls) == 2
    repair_messages = llm.calls[1]["messages"]
    assert repair_messages[-1].role == "user"
    assert "无法通过校验" in repair_messages[-1].content
    assert repair_messages[-2].role == "assistant"
    assert repair_messages[-2].content == "这不是 JSON"


def test_ask_raises_after_validation_retries_exhausted(tmp_path) -> None:
    llm = FakeRagLLM(["bad one", "bad two"])
    service = build_service(tmp_path, llm)

    with pytest.raises(RagAnswerError, match="校验失败"):
        service.ask("上海出差住宿费标准是多少？")
    assert len(llm.calls) == 2


def test_ask_raises_when_llm_fails(tmp_path) -> None:
    llm = FakeRagLLM([LLMError("上游服务不可用")])
    service = build_service(tmp_path, llm)

    with pytest.raises(RagAnswerError, match="上游服务不可用"):
        service.ask("上海出差住宿费标准是多少？")


def test_empty_policy_directory_raises_not_ready(tmp_path) -> None:
    empty_dir = tmp_path / "empty_policies"
    empty_dir.mkdir()
    service = RagService(
        embedder=KeywordEmbedder(),
        store=PolicyVectorStore(tmp_path / "chroma"),
        llm=FakeRagLLM([valid_answer_payload()]),
        policy_dir=empty_dir,
    )

    with pytest.raises(RagNotReadyError, match="未找到可用的制度文档"):
        service.reindex()
    with pytest.raises(RagNotReadyError, match="未找到可用的制度文档"):
        service.ask("上海出差住宿费标准是多少？")

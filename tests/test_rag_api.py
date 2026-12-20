"""制度 RAG 接口测试。"""

from pathlib import Path

from app.core.llm import LLMError
from app.main import app
from app.rag.service import REFUSAL_MESSAGE, RagService, get_rag_service
from app.rag.vector_store import PolicyVectorStore
from tests.rag_test_helpers import FakeRagLLM, KeywordEmbedder, write_test_policies


def build_test_service(tmp_path: Path, llm, *, min_score: float = 0.3) -> RagService:
    policy_dir = tmp_path / "policies"
    write_test_policies(policy_dir)
    return RagService(
        embedder=KeywordEmbedder(),
        store=PolicyVectorStore(tmp_path / "chroma"),
        llm=llm,
        policy_dir=policy_dir,
        embedding_model="fake-embedder",
        top_k=3,
        min_score=min_score,
    )


def install_service(service: RagService) -> None:
    app.dependency_overrides[get_rag_service] = lambda: service


def valid_answer() -> dict:
    return {
        "answer": "北京、上海等一线城市住宿费每人每晚不超过 500 元。",
        "cited_chunk_ids": [1],
        "insufficient_evidence": False,
    }


def test_rag_reindex_and_ask_api(api_client, tmp_path) -> None:
    llm = FakeRagLLM([valid_answer()])
    install_service(build_test_service(tmp_path, llm))

    reindex_response = api_client.post("/api/v1/rag/reindex")
    assert reindex_response.status_code == 200
    reindex_body = reindex_response.json()
    assert reindex_body == {
        "document_count": 3,
        "chunk_count": 4,
        "embedding_model": "fake-embedder",
    }

    ask_response = api_client.post(
        "/api/v1/rag/ask",
        json={"question": "上海出差住宿费标准是多少？"},
    )
    assert ask_response.status_code == 200
    body = ask_response.json()
    assert body["refused"] is False
    assert "500" in body["answer"]
    assert body["retrieved_count"] >= 1
    assert body["top_score"] is not None
    assert body["model"] == "fake-rag-model"
    assert body["prompt_tokens"] == 50
    assert body["completion_tokens"] == 20
    assert body["latency_ms"] == 120
    assert body["attempts"] == 1
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert citation["index"] == 1
    assert citation["policy_title"] == "差旅费管理办法"
    assert citation["section"] == "住宿费标准"
    assert citation["source_file"] == "差旅费管理办法.md"
    assert citation["chunk_index"] == 0
    assert citation["score"] >= 0.3
    assert "500 元" in citation["excerpt"]
    assert "question" in body and body["question"] == "上海出差住宿费标准是多少？"


def test_rag_ask_auto_builds_index_when_empty(api_client, tmp_path) -> None:
    llm = FakeRagLLM([valid_answer()])
    install_service(build_test_service(tmp_path, llm))

    response = api_client.post("/api/v1/rag/ask", json={"question": "上海出差住宿费标准是多少？"})

    assert response.status_code == 200
    assert response.json()["refused"] is False
    assert len(response.json()["citations"]) == 1


def test_rag_ask_refuses_out_of_scope_question(api_client, tmp_path) -> None:
    llm = FakeRagLLM([valid_answer()])
    install_service(build_test_service(tmp_path, llm))

    response = api_client.post("/api/v1/rag/ask", json={"question": "公司年会抽奖奖品如何处理？"})

    assert response.status_code == 200
    body = response.json()
    assert body["refused"] is True
    assert body["answer"] == REFUSAL_MESSAGE
    assert body["citations"] == []
    assert body["attempts"] == 0
    assert llm.calls == []


def test_rag_ask_validates_request(api_client, tmp_path) -> None:
    install_service(build_test_service(tmp_path, FakeRagLLM([valid_answer()])))

    blank = api_client.post("/api/v1/rag/ask", json={"question": "   "})
    assert blank.status_code == 422

    empty = api_client.post("/api/v1/rag/ask", json={"question": ""})
    assert empty.status_code == 422

    too_many = api_client.post("/api/v1/rag/ask", json={"question": "住宿标准", "top_k": 20})
    assert too_many.status_code == 422


def test_rag_empty_policy_directory_returns_409(api_client, tmp_path) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    service = RagService(
        embedder=KeywordEmbedder(),
        store=PolicyVectorStore(tmp_path / "chroma"),
        llm=FakeRagLLM([valid_answer()]),
        policy_dir=empty_dir,
    )
    install_service(service)

    ask_response = api_client.post("/api/v1/rag/ask", json={"question": "上海出差住宿费标准是多少？"})
    assert ask_response.status_code == 409
    assert "未找到可用的制度文档" in ask_response.json()["detail"]

    reindex_response = api_client.post("/api/v1/rag/reindex")
    assert reindex_response.status_code == 409
    assert "未找到可用的制度文档" in reindex_response.json()["detail"]


def test_rag_llm_failure_returns_502(api_client, tmp_path) -> None:
    install_service(build_test_service(tmp_path, FakeRagLLM([LLMError("上游服务不可用")])))

    response = api_client.post("/api/v1/rag/ask", json={"question": "上海出差住宿费标准是多少？"})

    assert response.status_code == 502
    assert "上游服务不可用" in response.json()["detail"]

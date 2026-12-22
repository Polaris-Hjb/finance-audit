"""数据看板统计接口与问答日志测试。"""

import io
import json
from pathlib import Path

import fitz
from openpyxl import Workbook

from app.core.llm import LLMResponse, get_llm_client
from app.main import app
from app.rag.service import RagService, get_rag_service
from app.rag.vector_store import PolicyVectorStore
from tests.rag_test_helpers import FakeRagLLM, KeywordEmbedder, write_test_policies
from tests.test_rules import expense_anomaly_fields, invoice_normal_fields


def make_pdf_bytes() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 72), "增值税发票 发票号码 25880001 价税合计 1130.00", fontname="china-s", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def make_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["费用类型", "发生日期", "金额"])
    sheet.append(["差旅住宿", "2026-11-12", 820])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


class FakeExtractionLLM:
    def __init__(self, fields: dict):
        self.content = json.dumps(
            {
                "fields": fields,
                "confidence": 0.98,
                "field_confidence": {"total_amount": 0.99},
                "missing_fields": [],
                "notes": [],
            },
            ensure_ascii=False,
        )
        self.calls = 0

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls += 1
        return LLMResponse(
            content=self.content,
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=100,
        )


def build_fake_rag_service(tmp_path: Path) -> RagService:
    policy_dir = tmp_path / "policies"
    write_test_policies(policy_dir)
    llm = FakeRagLLM(
        [
            {
                "answer": "北京、上海等一线城市住宿费每人每晚不超过 500 元。",
                "cited_chunk_ids": [1],
                "insufficient_evidence": False,
            }
        ]
    )
    return RagService(
        embedder=KeywordEmbedder(),
        store=PolicyVectorStore(tmp_path / "chroma"),
        llm=llm,
        policy_dir=policy_dir,
        embedding_model="fake-embedder",
        top_k=3,
        min_score=0.3,
    )


def test_dashboard_summary_when_empty(api_client) -> None:
    response = api_client.get("/api/v1/dashboard/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["documents"]["total"] == 0
    assert body["documents"]["by_workflow_status"]["archived"] == 0
    assert body["reviews"]["total"] == 0
    assert body["audit"]["total"] == 0
    assert body["extraction"]["succeeded"] == 0
    assert body["rag"]["total_questions"] == 0
    assert body["rag"]["refusal_rate"] == 0.0
    assert body["rules"] == {"total": 10, "enabled": 10, "disabled": 0}


def test_dashboard_summary_aggregates_documents_workflow_and_rag(api_client, tmp_path) -> None:
    fake_llm = FakeExtractionLLM(invoice_normal_fields())
    app.dependency_overrides[get_llm_client] = lambda: fake_llm

    invoice = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_normal.pdf", make_pdf_bytes(), "application/pdf")},
    ).json()
    assert api_client.post(f"/api/v1/documents/{invoice['id']}/workflow/run").status_code == 200

    fake_llm.content = json.dumps(
        {
            "fields": expense_anomaly_fields(),
            "confidence": 0.98,
            "field_confidence": {"total_amount": 0.99},
            "missing_fields": [],
            "notes": [],
        },
        ensure_ascii=False,
    )
    expense = api_client.post(
        "/api/v1/documents/upload",
        files={
            "file": (
                "报销单_异常.xlsx",
                make_xlsx_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    ).json()
    run = api_client.post(f"/api/v1/documents/{expense['id']}/workflow/run")
    assert run.status_code == 200 and run.json()["workflow_status"] == "pending_review"

    service = build_fake_rag_service(tmp_path)
    app.dependency_overrides[get_rag_service] = lambda: service
    answered = api_client.post("/api/v1/rag/ask", json={"question": "上海出差住宿费标准是多少？"})
    assert answered.status_code == 200
    assert answered.json()["refused"] is False
    refused = api_client.post("/api/v1/rag/ask", json={"question": "公司年会抽奖奖品如何处理？"})
    assert refused.status_code == 200
    assert refused.json()["refused"] is True

    response = api_client.get("/api/v1/dashboard/summary")
    assert response.status_code == 200
    body = response.json()

    assert body["documents"]["total"] == 2
    assert body["documents"]["by_workflow_status"]["archived"] == 1
    assert body["documents"]["by_workflow_status"]["pending_review"] == 1
    assert body["documents"]["by_workflow_status"]["parsed"] == 0
    assert body["documents"]["by_doc_type"]["invoice"] == 1
    assert body["documents"]["by_doc_type"]["expense_report"] == 1

    assert body["reviews"]["total"] == 1
    assert body["reviews"]["pending"] == 1
    assert body["reviews"]["approved"] == 0
    assert body["reviews"]["rejected"] == 0
    assert body["reviews"]["cancelled"] == 0

    assert body["extraction"]["succeeded"] == 2
    assert body["extraction"]["failed"] == 0
    assert body["extraction"]["avg_confidence"] == 0.98
    assert body["extraction"]["total_prompt_tokens"] == 20
    assert body["extraction"]["total_completion_tokens"] == 10
    assert body["extraction"]["avg_latency_ms"] == 100.0

    assert body["audit"]["total"] == 2
    assert body["audit"]["auto_approved"] == 1
    assert body["audit"]["needs_manual_review"] == 1
    assert body["audit"]["rejected"] == 0

    assert body["rag"]["total_questions"] == 2
    assert body["rag"]["refused_count"] == 1
    assert body["rag"]["refusal_rate"] == 0.5
    assert body["rag"]["total_prompt_tokens"] == 50
    assert body["rag"]["total_completion_tokens"] == 20
    assert body["rag"]["avg_latency_ms"] == 120.0
    assert body["rag"]["avg_top_score"] is not None

    assert body["rules"] == {"total": 10, "enabled": 10, "disabled": 0}


def test_dashboard_audit_distribution_uses_latest_result_per_document(api_client) -> None:
    fake_llm = FakeExtractionLLM(invoice_normal_fields())
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    upload = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_normal.pdf", make_pdf_bytes(), "application/pdf")},
    )
    assert upload.status_code == 201
    document_id = upload.json()["id"]
    assert api_client.post(f"/api/v1/documents/{document_id}/workflow/run").status_code == 200

    # 同一张单据再次审核会产生新的 audit_results 记录，但看板审核分布只应统计最新一次
    second_audit = api_client.post(f"/api/v1/documents/{document_id}/audit")
    assert second_audit.status_code == 200
    assert second_audit.json()["decision"] == "auto_approved"

    summary = api_client.get("/api/v1/dashboard/summary").json()
    assert summary["documents"]["total"] == 1
    assert summary["audit"]["total"] == 1
    assert summary["audit"]["auto_approved"] == 1
    assert summary["audit"]["needs_manual_review"] == 0
    assert summary["audit"]["rejected"] == 0

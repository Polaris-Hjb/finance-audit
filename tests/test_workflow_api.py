"""工作流执行、工作流详情与人工复核接口测试。"""

import io
import json

import fitz
from openpyxl import Workbook

from app.core.llm import LLMError, LLMResponse, get_llm_client
from app.main import app
from tests.test_rules import (
    expense_anomaly_fields,
    invoice_anomaly_fields,
    invoice_normal_fields,
)


def make_pdf_bytes(text: str = "增值税发票 发票号码 25880001 价税合计 1130.00") -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 72), text, fontname="china-s", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def make_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    sheet.append(["费用类型", "发生日期", "金额"])
    sheet.append(["差旅住宿", "2026-11-12", 820])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


class FakeWorkflowLLM:
    def __init__(self, fields: dict | None = None, error: Exception | None = None):
        self.content = (
            json.dumps(
                {
                    "fields": fields or {},
                    "confidence": 0.98,
                    "field_confidence": {"total_amount": 0.99},
                    "missing_fields": [],
                    "notes": [],
                },
                ensure_ascii=False,
            )
            if error is None
            else ""
        )
        self.error = error
        self.calls = 0

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.content,
            model="fake-workflow-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=100,
        )


def use_llm(fake: FakeWorkflowLLM) -> None:
    app.dependency_overrides[get_llm_client] = lambda: fake


def upload(api_client, filename: str, content: bytes, mime: str):
    response = api_client.post("/api/v1/documents/upload", files={"file": (filename, content, mime)})
    assert response.status_code == 201, response.text
    return response.json()


def test_workflow_run_auto_archives_and_records_logs(api_client) -> None:
    use_llm(FakeWorkflowLLM(fields=invoice_normal_fields()))
    document = upload(api_client, "发票_normal.pdf", make_pdf_bytes(), "application/pdf")
    assert document["workflow_status"] == "parsed"

    response = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")

    assert response.status_code == 200
    body = response.json()
    assert body["workflow_status"] == "archived"
    assert body["audit_decision"] == "auto_approved"
    assert body["review_task_id"] is None
    assert "归档" in body["message"]

    detail = api_client.get(f"/api/v1/documents/{document['id']}")
    assert detail.status_code == 200
    assert detail.json()["workflow_status"] == "archived"
    assert detail.json()["archived_at"] is not None

    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow")
    assert workflow.status_code == 200
    workflow_body = workflow.json()
    assert workflow_body["workflow_status"] == "archived"
    assert workflow_body["archived_at"] is not None
    assert workflow_body["latest_review_task"] is None
    logs = workflow_body["logs"]
    assert [item["action"] for item in logs] == [
        "upload",
        "parse_succeeded",
        "extract_succeeded",
        "auto_approved",
    ]
    assert [item["from_status"] for item in logs] == [None, "uploaded", "parsed", "extracted"]
    assert [item["to_status"] for item in logs] == ["uploaded", "parsed", "extracted", "archived"]

    audit = api_client.get(f"/api/v1/documents/{document['id']}/audit")
    assert audit.status_code == 200
    assert audit.json()["decision"] == "auto_approved"

    repeat = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert repeat.status_code == 409
    assert "不能重复执行工作流" in repeat.json()["detail"]


def test_workflow_manual_review_approve_flow(api_client) -> None:
    use_llm(FakeWorkflowLLM(fields=expense_anomaly_fields()))
    document = upload(
        api_client,
        "报销单_异常.xlsx",
        make_xlsx_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    run_response = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert run_response.status_code == 200
    run_body = run_response.json()
    assert run_body["workflow_status"] == "pending_review"
    assert run_body["audit_decision"] == "needs_manual_review"
    task_id = run_body["review_task_id"]
    assert task_id is not None

    repeat_run = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert repeat_run.status_code == 409

    list_response = api_client.get("/api/v1/reviews/tasks")
    assert list_response.status_code == 200
    tasks = list_response.json()
    assert len(tasks) == 1
    assert tasks[0]["id"] == task_id
    assert tasks[0]["status"] == "pending"
    assert tasks[0]["document"]["original_filename"] == "报销单_异常.xlsx"
    assert tasks[0]["document"]["workflow_status"] == "pending_review"

    detail_response = api_client.get(f"/api/v1/reviews/tasks/{task_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["audit_result"]["decision"] == "needs_manual_review"
    failed_rules = [
        item["rule_code"] for item in detail["audit_result"]["rule_results"] if item["status"] == "failed"
    ]
    assert failed_rules == ["R08"]

    decision_response = api_client.post(
        f"/api/v1/reviews/tasks/{task_id}/decision",
        json={"action": "approve", "reviewer": "复核员A", "comment": "同意报销"},
    )
    assert decision_response.status_code == 200
    decided = decision_response.json()
    assert decided["status"] == "approved"
    assert decided["reviewer"] == "复核员A"
    assert decided["comment"] == "同意报销"
    assert decided["completed_at"] is not None
    assert decided["document"]["workflow_status"] == "archived"
    assert decided["document"]["archived_at"] is not None

    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow").json()
    assert workflow["workflow_status"] == "archived"
    assert workflow["latest_review_task"]["id"] == task_id
    assert workflow["latest_review_task"]["status"] == "approved"
    last_log = workflow["logs"][-1]
    assert last_log["action"] == "manual_approved"
    assert last_log["operator"] == "复核员A"
    assert last_log["from_status"] == "pending_review"
    assert last_log["to_status"] == "archived"

    repeat_decision = api_client.post(
        f"/api/v1/reviews/tasks/{task_id}/decision",
        json={"action": "approve"},
    )
    assert repeat_decision.status_code == 409
    assert "不能重复操作" in repeat_decision.json()["detail"]

    pending_list = api_client.get("/api/v1/reviews/tasks", params={"status": "pending"})
    assert pending_list.status_code == 200 and pending_list.json() == []
    approved_list = api_client.get("/api/v1/reviews/tasks", params={"status": "approved"})
    assert approved_list.status_code == 200
    assert [item["id"] for item in approved_list.json()] == [task_id]


def test_workflow_manual_review_reject_requires_comment(api_client) -> None:
    use_llm(FakeWorkflowLLM(fields=expense_anomaly_fields()))
    document = upload(
        api_client,
        "报销单_异常.xlsx",
        make_xlsx_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    run_body = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run").json()
    task_id = run_body["review_task_id"]
    assert task_id is not None

    missing_comment = api_client.post(
        f"/api/v1/reviews/tasks/{task_id}/decision",
        json={"action": "reject"},
    )
    assert missing_comment.status_code == 422

    reject_response = api_client.post(
        f"/api/v1/reviews/tasks/{task_id}/decision",
        json={"action": "reject", "comment": "超标且无审批说明"},
    )
    assert reject_response.status_code == 200
    rejected = reject_response.json()
    assert rejected["status"] == "rejected"
    assert rejected["reviewer"] == "人工复核员"
    assert rejected["document"]["workflow_status"] == "rejected"

    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow").json()
    assert workflow["workflow_status"] == "rejected"
    last_log = workflow["logs"][-1]
    assert last_log["action"] == "manual_rejected"
    assert last_log["operator"] == "人工复核员"
    assert last_log["comment"] == "超标且无审批说明"
    assert last_log["from_status"] == "pending_review"
    assert last_log["to_status"] == "rejected"


def test_workflow_run_rejected_branch_has_no_review_task(api_client) -> None:
    use_llm(FakeWorkflowLLM(fields=invoice_anomaly_fields()))
    document = upload(api_client, "发票_异常.pdf", make_pdf_bytes(), "application/pdf")

    run_response = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")

    assert run_response.status_code == 200
    body = run_response.json()
    assert body["workflow_status"] == "rejected"
    assert body["audit_decision"] == "rejected"
    assert body["review_task_id"] is None

    tasks_response = api_client.get("/api/v1/reviews/tasks")
    assert tasks_response.status_code == 200
    assert not [item for item in tasks_response.json() if item["document_id"] == document["id"]]
    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow").json()
    assert workflow["latest_review_task"] is None
    assert workflow["logs"][-1]["action"] == "rejected"


def test_workflow_extraction_failure_and_retry(api_client) -> None:
    use_llm(FakeWorkflowLLM(error=LLMError("模拟 LLM 故障")))
    document = upload(api_client, "发票_normal.pdf", make_pdf_bytes(), "application/pdf")

    first = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["workflow_status"] == "extraction_failed"
    assert first_body["audit_decision"] is None
    assert first_body["review_task_id"] is None
    assert "模拟 LLM 故障" in first_body["message"]
    assert api_client.get(f"/api/v1/documents/{document['id']}").json()["workflow_status"] == "extraction_failed"

    use_llm(FakeWorkflowLLM(fields=invoice_normal_fields()))
    second = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert second.status_code == 200
    assert second.json()["workflow_status"] == "archived"
    assert second.json()["audit_decision"] == "auto_approved"

    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow").json()
    assert [item["action"] for item in workflow["logs"]] == [
        "upload",
        "parse_succeeded",
        "extract_failed",
        "extract_succeeded",
        "auto_approved",
    ]


def test_workflow_skips_extraction_when_document_already_extracted(api_client) -> None:
    fake = FakeWorkflowLLM(fields=invoice_normal_fields())
    use_llm(fake)
    document = upload(api_client, "发票_normal.pdf", make_pdf_bytes(), "application/pdf")

    extract_response = api_client.post(f"/api/v1/documents/{document['id']}/extract")
    assert extract_response.status_code == 200
    assert extract_response.json()["workflow_status"] == "extracted"
    assert fake.calls == 1

    run_response = api_client.post(f"/api/v1/documents/{document['id']}/workflow/run")
    assert run_response.status_code == 200
    assert run_response.json()["workflow_status"] == "archived"
    assert fake.calls == 1


def test_single_step_audit_updates_workflow_and_logs(api_client) -> None:
    fake = FakeWorkflowLLM(fields=invoice_normal_fields())
    use_llm(fake)
    document = upload(api_client, "发票_normal.pdf", make_pdf_bytes(), "application/pdf")
    assert api_client.post(f"/api/v1/documents/{document['id']}/extract").status_code == 200

    audit_response = api_client.post(f"/api/v1/documents/{document['id']}/audit")
    assert audit_response.status_code == 200
    detail = api_client.get(f"/api/v1/documents/{document['id']}").json()
    assert detail["workflow_status"] == "archived"
    assert detail["archived_at"] is not None
    workflow = api_client.get(f"/api/v1/documents/{document['id']}/workflow").json()
    assert workflow["logs"][-1]["action"] == "auto_approved"


def test_workflow_and_review_error_branches(api_client) -> None:
    missing_run = api_client.post("/api/v1/documents/not-exists/workflow/run")
    assert missing_run.status_code == 404
    missing_workflow = api_client.get("/api/v1/documents/not-exists/workflow")
    assert missing_workflow.status_code == 404
    missing_task = api_client.get("/api/v1/reviews/tasks/not-exists")
    assert missing_task.status_code == 404
    missing_decision = api_client.post(
        "/api/v1/reviews/tasks/not-exists/decision",
        json={"action": "approve"},
    )
    assert missing_decision.status_code == 404
    invalid_status = api_client.get("/api/v1/reviews/tasks", params={"status": "invalid"})
    assert invalid_status.status_code == 422

    unknown_doc = upload(api_client, "未命名.pdf", make_pdf_bytes(), "application/pdf")
    unsupported_run = api_client.post(f"/api/v1/documents/{unknown_doc['id']}/workflow/run")
    assert unsupported_run.status_code == 400
    assert "不支持执行工作流" in unsupported_run.json()["detail"]

    scanned_doc = upload(api_client, "发票_扫描件.pdf", make_pdf_bytes(None), "application/pdf")
    assert scanned_doc["workflow_status"] == "parse_failed"
    parse_failed_run = api_client.post(f"/api/v1/documents/{scanned_doc['id']}/workflow/run")
    assert parse_failed_run.status_code == 409
    assert "解析失败" in parse_failed_run.json()["detail"]

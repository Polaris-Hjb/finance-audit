"""审核接口与规则配置接口测试。"""

import io
import json

import fitz
from openpyxl import Workbook

from app.core.llm import LLMResponse, get_llm_client
from app.main import app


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
    sheet.append(["报销单", "金额"])
    sheet.append(["差旅住宿", 480])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


class FakeLLMClient:
    def __init__(self, payload: dict):
        self.content = json.dumps(payload, ensure_ascii=False)

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        return LLMResponse(
            content=self.content,
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=50,
        )


def invoice_extraction_payload() -> dict:
    return {
        "fields": {
            "invoice_code": "031002400111",
            "invoice_number": "25880001",
            "invoice_date": "2026-11-18",
            "buyer_name": "星河科技有限公司",
            "buyer_tax_id": "91310000MA1TEST01X",
            "seller_name": "沪上办公用品有限公司",
            "seller_tax_id": "91310000MA1TEST02Y",
            "items": [
                {
                    "name": "办公耗材",
                    "quantity": 10,
                    "unit_price": 100.0,
                    "amount": 1000.0,
                    "tax_rate": "13%",
                    "tax_amount": 130.0,
                }
            ],
            "amount_excluding_tax": 1000.0,
            "tax_amount": 130.0,
            "total_amount": 1130.0,
            "total_amount_cn": "壹仟壹佰叁拾元整",
            "remark": "合成样例",
        },
        "confidence": 0.98,
        "field_confidence": {"total_amount": 0.99, "invoice_number": 0.99},
        "missing_fields": [],
        "notes": [],
    }


def expense_anomaly_payload() -> dict:
    return {
        "fields": {
            "report_number": "BX-2026-0002",
            "applicant": "李娜",
            "department": "销售部",
            "submit_date": "2026-11-20",
            "items": [
                {
                    "expense_type": "差旅住宿",
                    "occurred_date": "2026-11-12",
                    "amount": 820.0,
                    "description": "上海出差 1 晚，超过住宿标准",
                    "invoice_number": "031002400121",
                },
                {
                    "expense_type": "市内交通",
                    "occurred_date": "2026-11-12",
                    "amount": 95.0,
                    "description": "高铁站到酒店",
                    "invoice_number": "031002400122",
                },
            ],
            "total_amount": 915.0,
            "remark": "",
        },
        "confidence": 0.97,
        "field_confidence": {"total_amount": 0.99},
        "missing_fields": ["remark"],
        "notes": [],
    }


def use_fake_llm(payload: dict) -> None:
    fake = FakeLLMClient(payload)
    app.dependency_overrides[get_llm_client] = lambda: fake


def upload_and_extract(api_client, filename: str, content: bytes, mime: str, payload: dict) -> str:
    use_fake_llm(payload)
    upload_response = api_client.post("/api/v1/documents/upload", files={"file": (filename, content, mime)})
    assert upload_response.status_code == 201
    document_id = upload_response.json()["id"]
    extract_response = api_client.post(f"/api/v1/documents/{document_id}/extract")
    assert extract_response.status_code == 200, extract_response.text
    return document_id


def test_audit_api_normal_invoice_auto_approved(api_client) -> None:
    document_id = upload_and_extract(
        api_client,
        "发票_normal.pdf",
        make_pdf_bytes(),
        "application/pdf",
        invoice_extraction_payload(),
    )

    response = api_client.post(f"/api/v1/documents/{document_id}/audit")

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "auto_approved"
    assert body["failed_count"] == 0
    assert len(body["rule_results"]) == 10
    assert len(body["rules_snapshot"]) == 10
    assert [item["rule_code"] for item in body["rule_results"]] == [f"R{i:02d}" for i in range(1, 11)]

    get_response = api_client.get(f"/api/v1/documents/{document_id}/audit")
    assert get_response.status_code == 200
    assert get_response.json()["id"] == body["id"]


def test_audit_api_rule_toggle_changes_decision(api_client) -> None:
    document_id = upload_and_extract(
        api_client,
        "报销单_异常.xlsx",
        make_xlsx_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        expense_anomaly_payload(),
    )

    first = api_client.post(f"/api/v1/documents/{document_id}/audit")
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["decision"] == "needs_manual_review"
    failed = [item for item in first_body["rule_results"] if item["status"] == "failed"]
    assert [item["rule_code"] for item in failed] == ["R08"]

    rules_response = api_client.get("/api/v1/rules")
    assert rules_response.status_code == 200
    assert len(rules_response.json()) == 10

    patch_response = api_client.patch("/api/v1/rules/R08", json={"enabled": False})
    assert patch_response.status_code == 200
    assert patch_response.json()["enabled"] is False

    second = api_client.post(f"/api/v1/documents/{document_id}/audit")
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["decision"] == "auto_approved"
    assert second_body["id"] != first_body["id"]
    r08 = next(item for item in second_body["rule_results"] if item["rule_code"] == "R08")
    assert r08["status"] == "skipped"
    assert "停用" in r08["message"]
    snapshot_r08 = next(item for item in second_body["rules_snapshot"] if item["rule_code"] == "R08")
    assert snapshot_r08["enabled"] is False


def test_rules_api_validation_and_updates(api_client) -> None:
    response = api_client.get("/api/v1/rules")
    assert response.status_code == 200
    rules = response.json()
    assert len(rules) == 10
    assert rules[0]["rule_code"] == "R01"

    patch_response = api_client.patch("/api/v1/rules/R02", json={"params": {"min_confidence": 0.9}})
    assert patch_response.status_code == 200
    assert patch_response.json()["params"] == {"min_confidence": 0.9}

    invalid_response = api_client.patch("/api/v1/rules/R02", json={"severity": "fatal"})
    assert invalid_response.status_code == 422

    missing_response = api_client.patch("/api/v1/rules/R99", json={"enabled": False})
    assert missing_response.status_code == 404


def test_audit_api_error_branches(api_client) -> None:
    missing_post = api_client.post("/api/v1/documents/not-exists/audit")
    assert missing_post.status_code == 404
    missing_get = api_client.get("/api/v1/documents/not-exists/audit")
    assert missing_get.status_code == 404

    upload_response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_normal.pdf", make_pdf_bytes(), "application/pdf")},
    )
    document_id = upload_response.json()["id"]
    not_extracted = api_client.post(f"/api/v1/documents/{document_id}/audit")
    assert not_extracted.status_code == 409
    assert "尚未成功抽取" in not_extracted.json()["detail"]
    no_result = api_client.get(f"/api/v1/documents/{document_id}/audit")
    assert no_result.status_code == 404
    assert "尚无审核结果" in no_result.json()["detail"]

    unknown_upload = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("未命名.pdf", make_pdf_bytes(), "application/pdf")},
    )
    unknown_id = unknown_upload.json()["id"]
    unsupported = api_client.post(f"/api/v1/documents/{unknown_id}/audit")
    assert unsupported.status_code == 400
    assert "不支持审核的单据类型" in unsupported.json()["detail"]

"""单据结构化抽取接口测试。"""

import json

import fitz

from app.core.llm import LLMError, LLMResponse, get_llm_client
from app.main import app


def make_pdf_bytes(text: str | None = "增值税发票 发票号码 25880001 价税合计 1130.00") -> bytes:
    document = fitz.open()
    page = document.new_page()
    if text:
        page.insert_text((50, 72), text, fontname="china-s", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def invoice_extraction_json() -> str:
    return json.dumps(
        {
            "fields": {
                "invoice_code": "031002400111",
                "invoice_number": "25880001",
                "invoice_date": "2026-11-18",
                "buyer_name": "星河科技有限公司",
                "seller_name": "沪上办公用品有限公司",
                "items": [{"name": "办公耗材", "amount": 1000.0, "tax_rate": "13%", "tax_amount": 130.0}],
                "amount_excluding_tax": 1000.0,
                "tax_amount": 130.0,
                "total_amount": 1130.0,
                "total_amount_cn": "壹仟壹佰叁拾元整",
            },
            "confidence": 0.96,
            "field_confidence": {"invoice_number": 0.99, "total_amount": 0.98},
            "missing_fields": [],
            "notes": [],
        },
        ensure_ascii=False,
    )


class FakeLLMClient:
    """测试用固定响应客户端，支持一次异常响应。"""

    def __init__(self, content: str | None = None, error: Exception | None = None):
        self.content = content or invoice_extraction_json()
        self.error = error
        self.calls = 0

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.content,
            model="fake-model",
            prompt_tokens=120,
            completion_tokens=60,
            latency_ms=350,
        )


def use_fake_llm(fake: FakeLLMClient) -> None:
    app.dependency_overrides[get_llm_client] = lambda: fake


def upload_document(api_client, filename: str, content: bytes, **data):
    return api_client.post(
        "/api/v1/documents/upload",
        files={"file": (filename, content, "application/pdf")},
        data=data or None,
    )


def test_extract_api_returns_structured_fields(api_client) -> None:
    fake = FakeLLMClient()
    use_fake_llm(fake)
    upload_response = upload_document(api_client, "发票_normal.pdf", make_pdf_bytes())
    document_id = upload_response.json()["id"]

    response = api_client.post(f"/api/v1/documents/{document_id}/extract")

    assert response.status_code == 200
    body = response.json()
    assert body["extraction_status"] == "succeeded"
    assert body["extracted_fields"]["invoice_number"] == "25880001"
    assert body["extracted_fields"]["total_amount"] == "1130.0"
    assert body["extraction_confidence"] == 0.96
    assert body["extraction_error"] is None
    assert body["extraction_meta"]["model"] == "fake-model"
    assert body["extraction_meta"]["prompt_tokens"] == 120
    assert body["extraction_meta"]["completion_tokens"] == 60
    assert fake.calls == 1

    get_response = api_client.get(f"/api/v1/documents/{document_id}")
    assert get_response.status_code == 200
    assert get_response.json()["extracted_fields"]["invoice_number"] == "25880001"


def test_extract_api_returns_404_for_missing_document(api_client) -> None:
    use_fake_llm(FakeLLMClient())

    response = api_client.post("/api/v1/documents/not-exists/extract")

    assert response.status_code == 404
    assert response.json()["detail"] == "单据不存在"


def test_extract_api_returns_409_for_parse_failed_document(api_client) -> None:
    use_fake_llm(FakeLLMClient())
    upload_response = upload_document(api_client, "发票_扫描件.pdf", make_pdf_bytes(None))
    document_id = upload_response.json()["id"]

    response = api_client.post(f"/api/v1/documents/{document_id}/extract")

    assert response.status_code == 409
    assert "尚未成功解析" in response.json()["detail"]


def test_extract_api_returns_400_for_unknown_doc_type(api_client) -> None:
    use_fake_llm(FakeLLMClient())
    upload_response = upload_document(api_client, "未命名.pdf", make_pdf_bytes())
    document_id = upload_response.json()["id"]

    response = api_client.post(f"/api/v1/documents/{document_id}/extract")

    assert response.status_code == 400
    assert "不支持抽取的单据类型" in response.json()["detail"]


def test_extract_api_marks_failed_and_returns_502_on_llm_error(api_client) -> None:
    use_fake_llm(FakeLLMClient(error=LLMError("模拟上游服务失败")))
    upload_response = upload_document(api_client, "发票_normal.pdf", make_pdf_bytes())
    document_id = upload_response.json()["id"]

    response = api_client.post(f"/api/v1/documents/{document_id}/extract")

    assert response.status_code == 502
    assert "模拟上游服务失败" in response.json()["detail"]
    get_response = api_client.get(f"/api/v1/documents/{document_id}")
    assert get_response.json()["extraction_status"] == "failed"
    assert "模拟上游服务失败" in get_response.json()["extraction_error"]

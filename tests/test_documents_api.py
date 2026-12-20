"""单据上传与查询接口测试。"""

import io
from pathlib import Path

import fitz
import pytest
from openpyxl import Workbook

from app.services.document_service import infer_doc_type


def make_pdf_bytes(text: str | None = "增值税发票 发票号码 25880001 价税合计 1130.00") -> bytes:
    document = fitz.open()
    page = document.new_page()
    if text:
        page.insert_text((50, 72), text, fontname="china-s", fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def make_xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    sheet.append(["费用类型", "发生日期", "金额"])
    sheet.append(["差旅住宿", "2026-11-05", 480])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("invoice_normal_001.pdf", "invoice"),
        ("报销单_2026.xlsx", "expense_report"),
        ("contract_normal_001.docx", "contract_payment"),
        ("扫描件.pdf", "unknown"),
    ],
)
def test_infer_doc_type(filename: str, expected: str) -> None:
    assert infer_doc_type(filename) == expected


def test_upload_pdf_parses_text_and_infers_doc_type(api_client, test_settings) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_normal.pdf", make_pdf_bytes(), "application/pdf")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["doc_type"] == "invoice"
    assert body["status"] == "parsed"
    assert body["parse_error"] is None
    assert body["parse_result"]["parser"] == "pdf"
    assert "25880001" in body["parse_result"]["text"]
    assert len(list(Path(test_settings.upload_dir).iterdir())) == 1


def test_upload_xlsx_infers_expense_report(api_client) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("报销单_2026.xlsx", make_xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["doc_type"] == "expense_report"
    assert body["status"] == "parsed"
    assert body["parse_result"]["parser"] == "xlsx"
    assert "差旅住宿" in body["parse_result"]["text"]


def test_upload_scanned_pdf_is_saved_as_parse_failed(api_client) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_扫描件.pdf", make_pdf_bytes(None), "application/pdf")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "parse_failed"
    assert "扫描件" in body["parse_error"]
    assert body["parse_result"] is None


def test_upload_explicit_doc_type_overrides_inference(api_client) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("未命名.pdf", make_pdf_bytes(), "application/pdf")},
        data={"doc_type": "contract_payment"},
    )

    assert response.status_code == 201
    assert response.json()["doc_type"] == "contract_payment"


def test_upload_rejects_invalid_doc_type(api_client) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票.pdf", make_pdf_bytes(), "application/pdf")},
        data={"doc_type": "not_a_type"},
    )

    assert response.status_code == 400
    assert "不支持的单据类型" in response.json()["detail"]


def test_upload_rejects_unsupported_extension(api_client) -> None:
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("note.txt", b"plain text", "text/plain")},
    )

    assert response.status_code == 415
    assert "不支持的文件类型" in response.json()["detail"]


def test_upload_rejects_oversized_file(api_client) -> None:
    oversized = b"%PDF-1.4 " + b"0" * (1024 * 1024)
    response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_big.pdf", oversized, "application/pdf")},
    )

    assert response.status_code == 413
    assert "超过限制" in response.json()["detail"]


def test_get_document_returns_record_and_handles_missing_id(api_client) -> None:
    upload_response = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("发票_normal.pdf", make_pdf_bytes(), "application/pdf")},
    )
    document_id = upload_response.json()["id"]

    get_response = api_client.get(f"/api/v1/documents/{document_id}")
    assert get_response.status_code == 200
    assert get_response.json()["id"] == document_id
    assert get_response.json()["status"] == "parsed"

    missing_response = api_client.get("/api/v1/documents/not-exists")
    assert missing_response.status_code == 404

"""单据列表接口测试。"""

import io

import fitz
from openpyxl import Workbook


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
    sheet.append(["报销单", "金额"])
    sheet.append(["差旅住宿", 480])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def upload(api_client, filename: str, content: bytes, mime: str) -> dict:
    response = api_client.post("/api/v1/documents/upload", files={"file": (filename, content, mime)})
    assert response.status_code == 201, response.text
    return response.json()


def test_document_list_filters_and_pagination(api_client) -> None:
    invoice = upload(api_client, "发票_normal.pdf", make_pdf_bytes(), "application/pdf")
    expense = upload(
        api_client,
        "报销单_normal.xlsx",
        make_xlsx_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    scanned = upload(api_client, "发票_扫描件.pdf", make_pdf_bytes(None), "application/pdf")

    response = api_client.get("/api/v1/documents")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 20
    assert body["offset"] == 0
    assert len(body["items"]) == 3
    assert {item["id"] for item in body["items"]} == {invoice["id"], expense["id"], scanned["id"]}
    assert all("parse_result" not in item for item in body["items"])
    assert all("workflow_status" in item for item in body["items"])

    parse_failed = api_client.get("/api/v1/documents", params={"workflow_status": "parse_failed"}).json()
    assert parse_failed["total"] == 1
    assert parse_failed["items"][0]["id"] == scanned["id"]
    assert parse_failed["items"][0]["workflow_status"] == "parse_failed"

    parsed = api_client.get("/api/v1/documents", params={"workflow_status": "parsed"}).json()
    assert parsed["total"] == 2
    assert {item["id"] for item in parsed["items"]} == {invoice["id"], expense["id"]}

    expense_only = api_client.get("/api/v1/documents", params={"doc_type": "expense_report"}).json()
    assert expense_only["total"] == 1
    assert expense_only["items"][0]["id"] == expense["id"]

    invoice_only = api_client.get("/api/v1/documents", params={"doc_type": "invoice"}).json()
    assert invoice_only["total"] == 2

    page = api_client.get("/api/v1/documents", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1

    empty = api_client.get("/api/v1/documents", params={"workflow_status": "archived"}).json()
    assert empty["total"] == 0
    assert empty["items"] == []


def test_document_list_validates_query_params(api_client) -> None:
    assert api_client.get("/api/v1/documents", params={"limit": 0}).status_code == 422
    assert api_client.get("/api/v1/documents", params={"limit": 101}).status_code == 422
    assert api_client.get("/api/v1/documents", params={"offset": -1}).status_code == 422

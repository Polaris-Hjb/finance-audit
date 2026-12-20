"""文档解析器测试：覆盖 PDF、DOCX、XLSX 与扫描件识别。"""

from pathlib import Path

import fitz
import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.services.parsing import ParseError, parse_document


def write_pdf(path: Path, text: str | None) -> None:
    document = fitz.open()
    page = document.new_page()
    if text:
        page.insert_text((50, 72), text, fontname="china-s", fontsize=12)
    document.save(str(path))
    document.close()


def test_parse_pdf_extracts_chinese_text(tmp_path) -> None:
    path = tmp_path / "invoice.pdf"
    write_pdf(path, "增值税发票 发票号码 25880001 价税合计 1130.00")

    parsed = parse_document(path)

    assert parsed.parser == "pdf"
    assert parsed.page_count == 1
    assert "25880001" in parsed.text
    assert "增值税" in parsed.text
    assert parsed.pages[0]["page"] == 1


def test_parse_pdf_rejects_scanned_file(tmp_path) -> None:
    path = tmp_path / "scanned.pdf"
    write_pdf(path, None)

    with pytest.raises(ParseError, match="扫描件"):
        parse_document(path)


def test_parse_docx_extracts_paragraphs_and_tables(tmp_path) -> None:
    path = tmp_path / "contract.docx"
    document = DocxDocument()
    document.add_paragraph("合同编号：HT-2026-0012")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "费用类型"
    table.cell(0, 1).text = "金额"
    table.cell(1, 0).text = "办公用品"
    table.cell(1, 1).text = "1130.00"
    document.save(str(path))

    parsed = parse_document(path)

    assert parsed.parser == "docx"
    assert parsed.page_count == 1
    assert "HT-2026-0012" in parsed.text
    assert "办公用品" in parsed.text
    assert len(parsed.pages[0]["tables"]) == 1
    assert parsed.metadata["table_count"] == 1


def test_parse_xlsx_extracts_sheets_and_rows(tmp_path) -> None:
    path = tmp_path / "expense.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    sheet.append(["费用类型", "发生日期", "金额"])
    sheet.append(["差旅住宿", "2026-11-05", 480])
    workbook.save(str(path))
    workbook.close()

    parsed = parse_document(path)

    assert parsed.parser == "xlsx"
    assert parsed.page_count == 1
    assert parsed.pages[0]["sheet"] == "报销明细"
    assert "差旅住宿" in parsed.text
    rows = parsed.pages[0]["tables"][0]
    assert rows[1] == ["差旅住宿", "2026-11-05", "480"]
    assert parsed.metadata["sheet_names"] == ["报销明细"]


def test_parse_unknown_extension_raises(tmp_path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("demo", encoding="utf-8")

    with pytest.raises(ParseError, match="不支持的文件类型"):
        parse_document(path)

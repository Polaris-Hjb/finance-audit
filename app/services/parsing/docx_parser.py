"""Word 解析：提取段落文本与表格。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document as DocxDocument

from app.services.parsing.base import ParsedDocument, ParseError


def parse_docx(file_path: Path) -> ParsedDocument:
    """解析 .docx 文件，表格同时保存在 pages[].tables 与全文文本中。"""
    document = DocxDocument(str(file_path))

    paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    tables: list[list[list[str]]] = []
    for table in document.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if any(any(cell for cell in row) for row in rows):
            tables.append(rows)

    table_texts = ["\n".join(" | ".join(row) for row in table) for table in tables]
    full_text = "\n".join(part for part in ["\n".join(paragraphs), *table_texts] if part).strip()
    if not full_text:
        raise ParseError("Word 文档未提取到文本或表格内容")

    warnings: list[str] = []
    if not paragraphs and tables:
        warnings.append("Word 文档仅包含表格，未提取到段落文本")

    page: dict[str, Any] = {
        "page": 1,
        "text": full_text,
        "tables": tables,
    }
    return ParsedDocument(
        parser="docx",
        page_count=1,
        text=full_text,
        pages=[page],
        metadata={
            "paragraph_count": len(paragraphs),
            "table_count": len(tables),
        },
        warnings=warnings,
    )

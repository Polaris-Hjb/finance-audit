"""PDF 解析：提取每页文本与表格；无文本层的扫描件直接报错。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pdfplumber

from app.services.parsing.base import ParsedDocument, ParseError


def _normalize_tables(raw_tables: list[list[list[str | None]]]) -> list[list[list[str]]]:
    """把 pdfplumber 的表格单元格统一为字符串。"""
    return [[[(cell or "").strip() for cell in row] for row in table] for table in raw_tables]


def _normalize_metadata(metadata: dict[str, Any] | None) -> dict[str, str]:
    """将 PDF 元数据统一为可 JSON 序列化的字符串。"""
    if not metadata:
        return {}
    return {str(key): str(value) for key, value in metadata.items() if value is not None}


def parse_pdf(file_path: Path) -> ParsedDocument:
    """解析带文本层的 PDF 文件。"""
    pages: list[dict[str, Any]] = []
    warnings: list[str] = []
    metadata: dict[str, str] = {}

    with pdfplumber.open(str(file_path)) as pdf:
        metadata = _normalize_metadata(pdf.metadata)
        for index, page in enumerate(pdf.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            tables = _normalize_tables(page.extract_tables() or [])
            if not page_text:
                warnings.append(f"第 {index} 页未提取到文本")
            pages.append(
                {
                    "page": index,
                    "text": page_text,
                    "tables": tables,
                }
            )

    full_text = "\n\n".join(page["text"] for page in pages if page["text"]).strip()
    if not full_text:
        raise ParseError("PDF 未提取到文本内容，可能是扫描件；本系统仅支持带文本层的 PDF")

    return ParsedDocument(
        parser="pdf",
        page_count=len(pages),
        text=full_text,
        pages=pages,
        metadata=metadata,
        warnings=warnings,
    )

"""Excel 解析：把每个工作表转换为页，保留二维表格结构。"""

from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.services.parsing.base import ParsedDocument, ParseError


def _cell_to_text(value: Any) -> str:
    """把单元格值转换为适合展示和抽取的字符串。"""
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    return str(value).strip()


def parse_xlsx(file_path: Path) -> ParsedDocument:
    """解析 .xlsx 工作簿，每个工作表对应一个 page。"""
    workbook = load_workbook(filename=str(file_path), data_only=True, read_only=True)
    pages: list[dict[str, Any]] = []
    warnings: list[str] = []
    try:
        for index, sheet in enumerate(workbook.worksheets, start=1):
            rows: list[list[str]] = []
            for raw_row in sheet.iter_rows(values_only=True):
                row = [_cell_to_text(value) for value in raw_row]
                if any(row):
                    rows.append(row)
            while rows and not any(rows[-1]):
                rows.pop()

            sheet_text = "\n".join(" | ".join(row) for row in rows).strip()
            if not sheet_text:
                warnings.append(f"工作表「{sheet.title}」未提取到内容")
            pages.append(
                {
                    "page": index,
                    "sheet": sheet.title,
                    "text": sheet_text,
                    "tables": [rows] if rows else [],
                }
            )
        sheet_names = [sheet.title for sheet in workbook.worksheets]
    finally:
        workbook.close()

    full_text = "\n\n".join(page["text"] for page in pages if page["text"]).strip()
    if not full_text:
        raise ParseError("Excel 工作簿未提取到内容")

    return ParsedDocument(
        parser="xlsx",
        page_count=len(pages),
        text=full_text,
        pages=pages,
        metadata={
            "sheet_names": sheet_names,
            "sheet_count": len(sheet_names),
        },
        warnings=warnings,
    )

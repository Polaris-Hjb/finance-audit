"""文档解析包：按扩展名分派到对应解析器。"""

from __future__ import annotations

from pathlib import Path

from app.services.parsing.base import ParsedDocument, ParseError
from app.services.parsing.docx_parser import parse_docx
from app.services.parsing.pdf_parser import parse_pdf
from app.services.parsing.xlsx_parser import parse_xlsx

_PARSERS = {
    ".pdf": parse_pdf,
    ".docx": parse_docx,
    ".xlsx": parse_xlsx,
}


def parse_document(file_path: str | Path, file_ext: str | None = None) -> ParsedDocument:
    """根据扩展名解析文档，未知格式或解析失败统一抛出 ParseError。"""
    path = Path(file_path)
    ext = (file_ext or path.suffix).lower()
    parser = _PARSERS.get(ext)
    if parser is None:
        raise ParseError(f"不支持的文件类型：{ext or '未知'}")
    try:
        return parser(path)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"{ext} 文件解析失败：{exc}") from exc


__all__ = ["ParseError", "ParsedDocument", "parse_document"]

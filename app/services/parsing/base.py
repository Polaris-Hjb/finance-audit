"""文档解析的统一数据结构与异常。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ParseError(Exception):
    """文档无法解析或未提取到有效内容。"""


@dataclass
class ParsedDocument:
    """PDF、Word、Excel 共用的解析结果。"""

    parser: str
    page_count: int
    text: str
    pages: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """转换为可写入 JSON 字段的字典。"""
        return {
            "parser": self.parser,
            "page_count": self.page_count,
            "text": self.text,
            "pages": self.pages,
            "metadata": self.metadata,
            "warnings": self.warnings,
        }

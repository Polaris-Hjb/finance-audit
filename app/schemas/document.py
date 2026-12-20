"""单据接口的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DocumentRead(BaseModel):
    """单据记录、解析结果与结构化抽取结果。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    doc_type: str
    original_filename: str
    file_ext: str
    file_size: int
    sha256: str
    status: str
    parse_result: dict[str, Any] | None = None
    parse_error: str | None = None
    extraction_status: str | None = None
    extracted_fields: dict[str, Any] | None = None
    extraction_confidence: float | None = None
    extraction_error: str | None = None
    extraction_meta: dict[str, Any] | None = None
    workflow_status: str = "uploaded"
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

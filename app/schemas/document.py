"""单据接口的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DocumentRead(BaseModel):
    """单据记录及解析结果。"""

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
    created_at: datetime
    updated_at: datetime

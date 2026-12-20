"""重建财务制度向量索引：读取 data/policies/*.md 并写入 Chroma。"""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.rag.service import get_rag_service  # noqa: E402


def main() -> int:
    service = get_rag_service()
    result = service.reindex()
    print(
        f"[OK] 制度文档 {result.document_count} 个，切分片段 {result.chunk_count} 个，"
        f"嵌入模型 {result.embedding_model or '-'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

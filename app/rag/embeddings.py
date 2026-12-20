"""本地文本嵌入模型封装。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class Embedder(Protocol):
    """嵌入模型协议：测试可注入轻量实现，无需加载真实模型。"""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """批量向量化制度片段。"""
        ...

    def embed_query(self, text: str) -> list[float]:
        """向量化用户问题。"""
        ...


class FastEmbedder:
    """基于 fastembed 的本地 ONNX 嵌入实现，模型缓存到项目 data/models 目录。"""

    def __init__(self, model_name: str, cache_dir: str | Path) -> None:
        from fastembed import TextEmbedding

        self.model_name = model_name
        cache_path = Path(cache_dir)
        cache_path.mkdir(parents=True, exist_ok=True)
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_path))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return [vector.tolist() for vector in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._model.query_embed([text])))
        return vector.tolist()

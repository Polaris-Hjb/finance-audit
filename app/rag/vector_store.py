"""Chroma 本地向量库封装：负责重建集合与相似度检索。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.rag.chunking import PolicyChunk

DEFAULT_COLLECTION_NAME = "finance_policies"


@dataclass
class RetrievedChunk:
    """检索命中的制度片段及相似度得分。"""

    chunk_id: str
    text: str
    metadata: dict[str, Any]
    score: float


class PolicyVectorStore:
    """嵌入式持久化的 Chroma 集合，使用余弦距离。"""

    def __init__(self, persist_dir: str | Path, collection_name: str = DEFAULT_COLLECTION_NAME) -> None:
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )

    def _create_collection(self):
        return self._client.create_collection(
            name=self.collection_name,
            embedding_function=None,
            metadata={"hnsw:space": "cosine"},
        )

    def _get_or_create_collection(self):
        return self._client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=None,
            metadata={"hnsw:space": "cosine"},
        )

    def _collection_names(self) -> set[str]:
        names: set[str] = set()
        for collection in self._client.list_collections():
            name = collection if isinstance(collection, str) else getattr(collection, "name", None)
            if name:
                names.add(name)
        return names

    def rebuild(self, chunks: list[PolicyChunk], embeddings: list[list[float]]) -> int:
        """清空并重建制度集合，返回写入的片段数量。"""
        if len(chunks) != len(embeddings):
            raise ValueError("片段数量与向量数量不一致")
        if self.collection_name in self._collection_names():
            self._client.delete_collection(self.collection_name)
        collection = self._create_collection()
        if not chunks:
            return 0
        collection.add(
            ids=[chunk.chunk_id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            metadatas=[
                {
                    "policy_id": chunk.policy_id,
                    "policy_title": chunk.policy_title,
                    "section": chunk.section,
                    "source_file": chunk.source_file,
                    "chunk_index": chunk.chunk_index,
                }
                for chunk in chunks
            ],
            embeddings=embeddings,
        )
        return len(chunks)

    def count(self) -> int:
        """返回集合中的片段数量。"""
        return self._get_or_create_collection().count()

    def search(self, query_embedding: list[float], top_k: int) -> list[RetrievedChunk]:
        """按余弦相似度返回最近邻片段，score 归一化为 0~1 的相似度。"""
        if top_k <= 0:
            return []
        collection = self._get_or_create_collection()
        total = collection.count()
        if total == 0:
            return []
        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, total),
            include=["documents", "metadatas", "distances"],
        )
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[RetrievedChunk] = []
        for chunk_id, text, metadata, distance in zip(ids, documents, metadatas, distances):
            similarity = max(0.0, min(1.0, 1.0 - float(distance)))
            hits.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    text=text or "",
                    metadata=dict(metadata or {}),
                    score=similarity,
                )
            )
        return hits

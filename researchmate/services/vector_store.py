"""ChromaDB persistence. One collection per embedding space, so vectors from
different models / dimensions are never mixed. Chroma stores only ids and
provenance needed for filtering; SQLite remains the source of truth for
paper metadata (so metadata edits never leave stale copies in the index)."""

from __future__ import annotations

import re
from pathlib import Path

import chromadb

from ..logging_setup import get_logger

log = get_logger("vectors")


def collection_name(embedding_id: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", embedding_id).strip("-._")
    return f"chunks-{slug}"[:200]


class VectorStore:
    def __init__(self, path: Path, embedding_id: str):
        self.path = Path(path)
        self.embedding_id = embedding_id
        self.client = chromadb.PersistentClient(path=str(self.path), settings=chromadb.Settings(anonymized_telemetry=False, allow_reset=False))
        self.col = self.client.get_or_create_collection(
            collection_name(embedding_id),
            embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"embedding_id": embedding_id},
        )

    def add(self, ids: list[str], embeddings: list[list[float]], metadatas: list[dict]) -> None:
        if not ids:
            return
        for i in range(0, len(ids), 256):
            self.col.upsert(ids=ids[i : i + 256], embeddings=embeddings[i : i + 256], metadatas=metadatas[i : i + 256])

    def delete_paper(self, paper_id: int) -> None:
        self.col.delete(where={"paper_id": int(paper_id)})

    def count(self) -> int:
        return self.col.count()

    def count_paper(self, paper_id: int) -> int:
        return len(self.col.get(where={"paper_id": int(paper_id)}, include=[])["ids"])

    def query(self, embedding: list[float], paper_ids: list[int], n: int, include_references: bool = False) -> list[tuple[int, float]]:
        """Return [(chunk_id, similarity)] restricted to ``paper_ids``."""
        if not paper_ids or n <= 0:
            return []
        where: dict = {"paper_id": {"$in": [int(p) for p in paper_ids]}}
        if not include_references:
            where = {"$and": [where, {"is_references": False}]}
        total = self.col.count()
        if total == 0:
            return []
        res = self.col.query(query_embeddings=[embedding], n_results=min(n, total), where=where, include=["distances", "metadatas"])
        out = []
        for md, dist in zip(res["metadatas"][0], res["distances"][0]):
            out.append((int(md["chunk_id"]), 1.0 - float(dist)))
        return out

    def list_collections(self) -> list[str]:
        return [c.name for c in self.client.list_collections()]

    def drop_collection(self, name: str) -> None:
        self.client.delete_collection(name)

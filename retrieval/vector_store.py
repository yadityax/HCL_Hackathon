"""ChromaDB wrapper for policy chunks.

We use the chromadb client directly (instead of the LangChain Chroma wrapper) because we
embed a context-enriched string (title + section + text) but store the raw chunk text,
which is what citations and the exact-quote grounding check must match against. We also
need raw cosine distances to apply our own confidence threshold.

Every search goes through an access-level `where` filter, so restricted chunks are
excluded inside the database query rather than filtered afterwards (FR-07).
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from backend.core.config import get_settings
from document_processing.models import Chunk


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    score: float                       # ranking score of the step that produced this list
    dense_score: float | None = None   # cosine similarity to the query (1 - cosine distance)
    sparse_score: float | None = None  # BM25 score
    rerank_score: float | None = None  # cross-encoder relevance, 0-1

    @property
    def doc_id(self) -> str:
        return self.metadata["doc_id"]

    @property
    def citation_label(self) -> str:
        return self.metadata.get("citation_label", self.chunk_id)


def build_where(
    access_levels: list[str] | None = None,
    doc_ids: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Combine filters into a Chroma `where` clause (None means no filter)."""
    conditions: list[dict[str, Any]] = []
    if access_levels is not None:
        conditions.append({"access_level": {"$in": list(access_levels)}})
    if doc_ids is not None:
        conditions.append({"doc_id": {"$in": list(doc_ids)}})
    if extra:
        conditions.extend({k: v} for k, v in extra.items())
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


class VectorStore:
    def __init__(self, persist_dir: Path | str | None = None, collection_name: str | None = None):
        settings = get_settings()
        self.persist_dir = Path(persist_dir or settings.chroma_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name or settings.chroma_collection
        self.revision = 0  # bumped on every write so derived indexes (BM25) know to rebuild
        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._get_collection()

    def _get_collection(self):
        return self._client.get_or_create_collection(
            name=self.collection_name,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,  # we always pass our own embeddings
        )

    # ---------- writes ----------

    def add_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        batch = self._client.get_max_batch_size()
        for i in range(0, len(chunks), batch):
            part = chunks[i:i + batch]
            self._collection.add(
                ids=[c.chunk_id for c in part],
                embeddings=embeddings[i:i + batch],
                documents=[c.text for c in part],
                metadatas=[c.to_metadata() for c in part],
            )
        self.revision += 1

    def delete_document(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})
        self.revision += 1

    def update_document_metadata(self, doc_id: str, **fields: str | int | float | bool) -> None:
        """Update metadata (e.g. status) on every chunk of a document."""
        existing = self._collection.get(where={"doc_id": doc_id}, include=["metadatas"])
        if not existing["ids"]:
            return
        metadatas = [{**m, **fields} for m in existing["metadatas"]]
        self._collection.update(ids=existing["ids"], metadatas=metadatas)
        self.revision += 1

    def reset(self) -> None:
        """Delete and recreate the collection. Intended for tests and re-seeding only."""
        self._client.delete_collection(self.collection_name)
        self._collection = self._get_collection()
        self.revision += 1

    # ---------- reads ----------

    def count(self, where: dict[str, Any] | None = None) -> int:
        if where is None:
            return self._collection.count()
        return len(self._collection.get(where=where, include=[])["ids"])

    def search(
        self,
        query_embedding: list[float],
        k: int,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """Top-k chunks by cosine similarity, restricted by `where`."""
        total = self.count(where)
        if total == 0:
            return []
        result = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=min(k, total),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        return [
            RetrievedChunk(chunk_id=cid, text=doc, metadata=meta, score=1.0 - dist, dense_score=1.0 - dist)
            for cid, doc, meta, dist in zip(
                result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
            )
        ]

    def get_chunks(self, where: dict[str, Any] | None = None) -> list[RetrievedChunk]:
        """All chunks matching `where`, in document order (used by BM25 and comparison)."""
        result = self._collection.get(where=where, include=["documents", "metadatas"])
        chunks = [
            RetrievedChunk(chunk_id=cid, text=doc, metadata=meta, score=0.0)
            for cid, doc, meta in zip(result["ids"], result["documents"], result["metadatas"])
        ]
        return sorted(chunks, key=lambda c: (c.metadata.get("doc_id", ""), c.metadata.get("chunk_index", 0)))

    def get_embeddings(self, chunk_ids: list[str]) -> dict[str, list[float]]:
        if not chunk_ids:
            return {}
        result = self._collection.get(ids=chunk_ids, include=["embeddings"])
        return {cid: list(emb) for cid, emb in zip(result["ids"], result["embeddings"])}

    def get_by_ids(self, chunk_ids: list[str]) -> list[RetrievedChunk]:
        if not chunk_ids:
            return []
        result = self._collection.get(ids=chunk_ids, include=["documents", "metadatas"])
        by_id = {
            cid: RetrievedChunk(chunk_id=cid, text=doc, metadata=meta, score=0.0)
            for cid, doc, meta in zip(result["ids"], result["documents"], result["metadatas"])
        }
        return [by_id[cid] for cid in chunk_ids if cid in by_id]

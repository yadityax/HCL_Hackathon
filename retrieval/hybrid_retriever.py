"""Hybrid retrieval: dense + BM25 candidates, fused with RRF, optionally reranked.

    dense top-N  ─┐
                  ├─ RRF fusion ─> candidates ─> cross-encoder rerank ─> top-k
    BM25  top-N  ─┘

Every candidate also gets a dense (cosine) score, including BM25-only hits (computed from
their stored embeddings), so the confidence gate always compares like with like.
"""
from dataclasses import dataclass

from retrieval.bm25_retriever import BM25Retriever
from retrieval.reranker import rerank
from retrieval.rrf import reciprocal_rank_fusion
from retrieval.vector_store import RetrievedChunk, VectorStore, build_where


@dataclass
class HybridConfig:
    candidates: int = 20
    rrf_k: int = 60
    use_reranker: bool = True
    reranker_model: str | None = None


def _dot(a: list[float], b: list[float]) -> float:
    return float(sum(x * y for x, y in zip(a, b)))


class HybridRetriever:
    def __init__(self, vector_store: VectorStore, bm25: BM25Retriever | None = None):
        self.vector_store = vector_store
        self.bm25 = bm25 or BM25Retriever(vector_store)

    def search(
        self,
        question: str,
        query_embedding: list[float],
        access_levels: list[str],
        top_k: int,
        config: HybridConfig,
        doc_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        if not access_levels:
            return []
        where = build_where(access_levels=access_levels, doc_ids=doc_ids)
        dense = self.vector_store.search(query_embedding, k=config.candidates, where=where)
        sparse = self.bm25.search(question, access_levels, k=config.candidates, doc_ids=doc_ids)

        by_id: dict[str, RetrievedChunk] = {c.chunk_id: c for c in dense}
        for c in sparse:
            if c.chunk_id in by_id:
                by_id[c.chunk_id].sparse_score = c.sparse_score
            else:
                by_id[c.chunk_id] = c

        missing = [cid for cid, c in by_id.items() if c.dense_score is None]
        for cid, emb in self.vector_store.get_embeddings(missing).items():
            by_id[cid].dense_score = _dot(query_embedding, emb)  # embeddings are L2-normalised

        fused = reciprocal_rank_fusion(
            [[c.chunk_id for c in dense], [c.chunk_id for c in sparse]], k=config.rrf_k
        )
        candidates = []
        for cid, rrf_score in fused[: config.candidates]:
            chunk = by_id[cid]
            chunk.score = rrf_score
            candidates.append(chunk)

        if config.use_reranker:
            candidates = rerank(question, candidates, config.reranker_model)
            for c in candidates:
                c.score = c.rerank_score
        return candidates[:top_k]

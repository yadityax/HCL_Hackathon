"""Retrieval with pre-retrieval access filtering and a confidence gate (FR-02, FR-06, FR-07).

    role -> allowed access levels
    question -> hybrid retrieval (dense + BM25 -> RRF -> cross-encoder rerank) -> top-k
    gate: abstain unless best cosine >= confidence_threshold
          and (when reranking) best rerank score >= rerank_threshold
"""
from dataclasses import dataclass, field

from backend.core.config import Settings, get_settings
from backend.services.access_service import allowed_access_levels
from retrieval.embeddings import embed_query
from retrieval.hybrid_retriever import HybridConfig, HybridRetriever
from retrieval.vector_store import RetrievedChunk, VectorStore


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk] = field(default_factory=list)
    access_levels: list[str] = field(default_factory=list)
    query_embedding: list[float] = field(default_factory=list)
    best_score: float | None = None         # best cosine similarity
    best_rerank_score: float | None = None  # best cross-encoder relevance (None if reranking is off)
    passed_gate: bool = False
    gate_reason: str | None = None          # "dense" | "rerank" when the gate failed
    threshold: float = 0.0
    rerank_threshold: float = 0.0


class RetrievalService:
    def __init__(
        self,
        settings: Settings | None = None,
        vector_store: VectorStore | None = None,
        hybrid: HybridRetriever | None = None,
    ):
        self.settings = settings or get_settings()
        self.vector_store = vector_store or VectorStore(self.settings.chroma_dir, self.settings.chroma_collection)
        self.hybrid = hybrid or HybridRetriever(self.vector_store)

    def hybrid_config(self) -> HybridConfig:
        return HybridConfig(
            candidates=self.settings.retrieval_candidates,
            rrf_k=self.settings.rrf_k,
            use_reranker=self.settings.use_reranker,
            reranker_model=self.settings.reranker_model,
        )

    def retrieve(
        self,
        question: str,
        role: str,
        top_k: int | None = None,
        doc_ids: list[str] | None = None,
    ) -> RetrievalResult:
        s = self.settings
        result = RetrievalResult(threshold=s.confidence_threshold, rerank_threshold=s.rerank_threshold)
        levels = allowed_access_levels(role)
        if not levels:
            return result

        result.access_levels = levels
        result.query_embedding = embed_query(question, s.embedding_model)
        result.chunks = self.hybrid.search(
            question, result.query_embedding, levels, top_k=top_k or s.top_k, config=self.hybrid_config(), doc_ids=doc_ids,
        )
        if not result.chunks:
            return result

        result.best_score = max(c.dense_score for c in result.chunks if c.dense_score is not None)
        if s.use_reranker:
            result.best_rerank_score = max(c.rerank_score or 0.0 for c in result.chunks)

        if result.best_score < s.confidence_threshold:
            result.gate_reason = "dense"
        elif result.best_rerank_score is not None and result.best_rerank_score < s.rerank_threshold:
            result.gate_reason = "rerank"
        result.passed_gate = result.gate_reason is None
        return result

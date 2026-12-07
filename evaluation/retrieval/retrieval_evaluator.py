"""Retrieval evaluation with an ablation over three configurations (no LLM calls):

    dense          - embedding search only
    hybrid         - dense + BM25 fused with RRF
    hybrid_rerank  - hybrid + cross-encoder reranking (production setting)
"""
from statistics import mean

from backend.services.access_service import allowed_access_levels
from backend.services.retrieval_service import RetrievalService
from evaluation.matching import matched_specs
from evaluation.retrieval.mrr import reciprocal_rank
from evaluation.retrieval.ndcg import ndcg_at_k
from evaluation.retrieval.recall_precision import hit_at_k, precision_at_k, recall_at_k
from retrieval.embeddings import embed_query
from retrieval.hybrid_retriever import HybridConfig
from retrieval.vector_store import RetrievedChunk, build_where

CONFIGS = ("dense", "hybrid", "hybrid_rerank")
DEPTH = 10
KS = (1, 3, 5)


class RetrievalEvaluator:
    def __init__(self, retrieval: RetrievalService):
        self.retrieval = retrieval

    def _search(self, config: str, question: str, role: str) -> list[RetrievedChunk]:
        levels = allowed_access_levels(role)
        embedding = embed_query(question, self.retrieval.settings.embedding_model)
        if config == "dense":
            return self.retrieval.vector_store.search(embedding, k=DEPTH, where=build_where(access_levels=levels))
        base = self.retrieval.hybrid_config()
        cfg = HybridConfig(candidates=base.candidates, rrf_k=base.rrf_k,
                           use_reranker=config == "hybrid_rerank", reranker_model=base.reranker_model)
        return self.retrieval.hybrid.search(question, embedding, levels, top_k=DEPTH, config=cfg)

    def evaluate(self, items: list[dict]) -> dict:
        """items: dicts with id, question, role, relevant (list of specs)."""
        results: dict[str, dict] = {}
        for config in CONFIGS:
            rows = []
            for item in items:
                specs = item["relevant"]
                hits = self._search(config, item["question"], item["role"])
                ranked = [matched_specs(h.metadata, h.text, specs) for h in hits]
                row = {"id": item["id"], "question": item["question"],
                       "mrr": reciprocal_rank(ranked),
                       "top1": hits[0].citation_label if hits else None}
                for k in KS:
                    row[f"hit@{k}"] = hit_at_k(ranked, k)
                    row[f"recall@{k}"] = recall_at_k(ranked, len(specs), k)
                    row[f"precision@{k}"] = precision_at_k(ranked, k)
                    row[f"ndcg@{k}"] = ndcg_at_k(ranked, len(specs), k)
                rows.append(row)
            metric_names = [m for m in rows[0] if m not in ("id", "question", "top1")]
            results[config] = {
                "summary": {m: round(mean(r[m] for r in rows), 4) for m in metric_names},
                "per_question": rows,
            }
        return results

"""Cross-encoder reranking.

A cross-encoder reads the question and a passage together, so it separates "mentions the
same words" from "actually answers the question" better than embedding similarity.
Raw logits are mapped through a sigmoid to a 0-1 relevance score.
"""
import math
from functools import lru_cache

from sentence_transformers import CrossEncoder

from backend.core.config import get_settings
from retrieval.vector_store import RetrievedChunk


@lru_cache(maxsize=2)
def get_cross_encoder(model_name: str | None = None) -> CrossEncoder:
    return CrossEncoder(model_name or get_settings().reranker_model)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def rerank(question: str, chunks: list[RetrievedChunk], model_name: str | None = None) -> list[RetrievedChunk]:
    """Return chunks sorted by cross-encoder relevance, with rerank_score set."""
    if not chunks:
        return []
    pairs = [(question, f"{c.metadata.get('section', '')}\n{c.text}") for c in chunks]
    logits = get_cross_encoder(model_name).predict(pairs, show_progress_bar=False)
    for chunk, logit in zip(chunks, logits):
        chunk.rerank_score = round(_sigmoid(float(logit)), 4)
    return sorted(chunks, key=lambda c: c.rerank_score, reverse=True)

"""Embedding model (sentence-transformers via LangChain), loaded once per process.

Vectors are L2-normalised so cosine similarity in Chroma equals the dot product and
`1 - cosine_distance` is a similarity in [-1, 1] (in practice [0, 1] for text).
"""
import logging
from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings

from backend.core.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=2)
def get_embeddings(model_name: str | None = None) -> HuggingFaceEmbeddings:
    name = model_name or get_settings().embedding_model
    logger.info("Loading embedding model %s", name)
    return HuggingFaceEmbeddings(
        model_name=name,
        encode_kwargs={"normalize_embeddings": True, "batch_size": 32},
    )


def embed_documents(texts: list[str], model_name: str | None = None) -> list[list[float]]:
    if not texts:
        return []
    return get_embeddings(model_name).embed_documents(texts)


def embed_query(text: str, model_name: str | None = None) -> list[float]:
    return get_embeddings(model_name).embed_query(text)

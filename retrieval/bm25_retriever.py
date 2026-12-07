"""Keyword (BM25) retrieval over the indexed chunks.

Dense embeddings match meaning but can miss exact terms ("internet", "INR 1,000",
"Section 8"); BM25 catches those. The index is built from the chunks the caller may see
(access filter applied before indexing, so restricted text never enters an employee's
index) and cached until the vector store changes.
"""
import re
import threading

from rank_bm25 import BM25Okapi

from retrieval.vector_store import RetrievedChunk, VectorStore, build_where

_TOKEN = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")
STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from had has have how i if in into is it its
may me might must my no not of on or our shall should so such than that the their them then there these
they this to was we were what when where which who whom why will with would you your
""".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


class _Index:
    def __init__(self, chunks: list[RetrievedChunk]):
        self.chunks = chunks
        corpus = [tokenize(f"{c.metadata.get('section', '')} {c.text}") for c in chunks]
        self.bm25 = BM25Okapi(corpus) if chunks else None


class BM25Retriever:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store
        self._cache: dict[tuple, _Index] = {}
        self._lock = threading.Lock()

    def _index_for(self, access_levels: list[str]) -> _Index:
        key = (tuple(sorted(access_levels)), self.vector_store.revision)
        with self._lock:
            index = self._cache.get(key)
            if index is None:
                chunks = self.vector_store.get_chunks(build_where(access_levels=access_levels))
                index = _Index(chunks)
                # drop indexes built for older revisions of the store
                self._cache = {k: v for k, v in self._cache.items() if k[1] == key[1]}
                self._cache[key] = index
            return index

    def search(
        self,
        query: str,
        access_levels: list[str],
        k: int,
        doc_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        """Top-k chunks by BM25 score (only chunks with a positive score)."""
        if not access_levels:
            return []
        index = self._index_for(access_levels)
        tokens = tokenize(query)
        if index.bm25 is None or not tokens:
            return []
        scores = index.bm25.get_scores(tokens)
        allowed = set(doc_ids) if doc_ids is not None else None
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        results = []
        for i in ranked:
            if scores[i] <= 0 or len(results) >= k:
                break
            chunk = index.chunks[i]
            if allowed is not None and chunk.doc_id not in allowed:
                continue
            results.append(RetrievedChunk(chunk.chunk_id, chunk.text, chunk.metadata,
                                          score=float(scores[i]), sparse_score=float(scores[i])))
        return results

"""Answer relevance proxy: cosine similarity between the question and the answer embeddings.

A low value flags answers that drift off the question; it is a proxy, not a correctness
measure, and is reported only for answered questions.
"""
from retrieval.embeddings import embed_query


def answer_relevance(question: str, answer: str) -> float:
    q, a = embed_query(question), embed_query(answer)
    return float(sum(x * y for x, y in zip(q, a)))  # embeddings are L2-normalised

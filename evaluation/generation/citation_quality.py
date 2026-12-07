"""Citation correctness: do the citations point at the passages that actually hold the answer?

- citation_precision : share of citations that match an expected passage
- citation_hit       : 1 if at least one citation matches an expected passage
- quote_verified     : share of citations whose quote was found verbatim in the passage
"""
from evaluation.matching import matches_spec


def citation_scores(citations: list[dict], chunk_meta: dict[str, dict], relevant: list[dict]) -> dict[str, float]:
    """citations: API citation dicts; chunk_meta: chunk_id -> (metadata incl. text) for cited chunks."""
    if not citations:
        return {"citation_precision": 0.0, "citation_hit": 0.0, "quote_verified": 0.0}
    correct = [
        any(matches_spec(chunk_meta[c["chunk_id"]], chunk_meta[c["chunk_id"]]["text"], spec) for spec in relevant)
        for c in citations
    ]
    return {
        "citation_precision": sum(correct) / len(citations),
        "citation_hit": float(any(correct)),
        "quote_verified": sum(1 for c in citations if c.get("quote_verified", True)) / len(citations),
    }

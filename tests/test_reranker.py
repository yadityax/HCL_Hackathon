from retrieval.reranker import rerank
from retrieval.vector_store import RetrievedChunk


def chunk(cid: str, text: str, section: str = "") -> RetrievedChunk:
    return RetrievedChunk(chunk_id=cid, text=text, metadata={"section": section, "doc_id": "d"}, score=0.0)


def test_reranker_puts_the_answering_passage_first():
    question = "When must travel expense claims be submitted?"
    chunks = [
        chunk("irs", "Keep records of travel expenses such as receipts for lodging.", "Recordkeeping"),
        chunk("leave", "Planned leave must be requested at least 7 days in advance.", "Requesting Leave"),
        chunk("travel", "Claims must be submitted within 15 days of trip completion.", "Section 4: Expense Claim Submission"),
    ]
    ranked = rerank(question, chunks)
    assert ranked[0].chunk_id == "travel"
    assert all(0.0 <= c.rerank_score <= 1.0 for c in ranked)
    assert ranked == sorted(ranked, key=lambda c: c.rerank_score, reverse=True)


def test_reranker_scores_unrelated_passages_low():
    ranked = rerank("What is the stock option vesting schedule?", [
        chunk("a", "Employees are entitled to 12 days of paid sick leave per calendar year."),
        chunk("b", "Hotel bookings must be made at least 7 days before the travel date."),
    ])
    assert max(c.rerank_score for c in ranked) < 0.05


def test_reranker_handles_empty_input():
    assert rerank("anything", []) == []

from pathlib import Path

import pytest

from backend.core.config import Settings
from backend.services.ingestion_service import IngestionService
from backend.services.retrieval_service import RetrievalService
from retrieval.bm25_retriever import BM25Retriever, tokenize
from retrieval.embeddings import embed_query
from retrieval.hybrid_retriever import HybridConfig, HybridRetriever
from retrieval.rrf import reciprocal_rank_fusion

SYN = Path(__file__).resolve().parents[1] / "data" / "sample_policies" / "synthetic"
DOCS = ("travel_expense_policy_v2.docx", "leave_policy_v3.1.txt",
        "remote_work_guidelines.docx", "disciplinary_investigation_sop.pdf")


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("retrieval")
    settings = Settings(chroma_dir=tmp / "chroma", chroma_collection="retrieval_test",
                        sqlite_path=tmp / "app.db", upload_dir=tmp / "uploads")
    ingestion = IngestionService(settings=settings)
    for name in DOCS:
        ingestion.ingest_path(SYN / name)
    return settings, ingestion


# ---------- tokenizer / RRF ----------

def test_tokenize_keeps_numbers_and_drops_stopwords():
    assert tokenize("Claims must be submitted within 15 days; INR 2,500 per day.") == [
        "claims", "submitted", "within", "15", "days", "inr", "2,500", "per", "day"]


def test_rrf_rewards_items_ranked_well_in_both_lists():
    fused = dict(reciprocal_rank_fusion([["a", "b", "c"], ["b", "d"]], k=60))
    assert max(fused, key=fused.get) == "b"
    assert fused["a"] == pytest.approx(1 / 61)
    assert set(fused) == {"a", "b", "c", "d"}


# ---------- BM25 ----------

def test_bm25_finds_exact_keyword_and_respects_access(indexed):
    _, ingestion = indexed
    bm25 = BM25Retriever(ingestion.vector_store)
    hits = bm25.search("home internet charges", ["public"], k=5)
    sections = {h.metadata["section"] for h in hits}
    assert "Section 3: Reimbursement" in sections
    assert "Section 7: Non-Reimbursable Expenses" in sections
    assert all(h.metadata["access_level"] == "public" for h in hits)

    # "subsistence" only occurs in the restricted SOP
    assert bm25.search("subsistence", ["public"], k=5) == []
    restricted = bm25.search("subsistence", ["public", "restricted"], k=5)
    assert restricted and restricted[0].metadata["access_level"] == "restricted"
    assert bm25.search("anything", [], k=5) == []


def test_bm25_index_is_rebuilt_after_store_changes(indexed):
    settings, ingestion = indexed
    bm25 = BM25Retriever(ingestion.vector_store)
    assert bm25.search("dirigible", ["public"], k=3) == []
    doc = ingestion.ingest_bytes("airship.txt", b"Section 1: Airships\nDirigible travel is not permitted.",
                                 form_metadata={"access_level": "public"}).document
    try:
        assert bm25.search("dirigible", ["public"], k=3)[0].doc_id == doc.doc_id
    finally:
        ingestion.delete_document(doc.doc_id)
    assert bm25.search("dirigible", ["public"], k=3) == []


# ---------- hybrid ----------

def test_hybrid_brings_keyword_match_into_top_k(indexed):
    _, ingestion = indexed
    hybrid = HybridRetriever(ingestion.vector_store)
    q = "Can I claim my home internet bill?"
    hits = hybrid.search(q, embed_query(q), ["public"], top_k=5, config=HybridConfig(use_reranker=False))
    sections = [h.metadata["section"] for h in hits]
    assert "Section 3: Reimbursement" in sections and "Section 7: Non-Reimbursable Expenses" in sections
    assert all(h.dense_score is not None for h in hits)  # BM25-only hits get a cosine score too


def test_hybrid_respects_doc_id_filter(indexed):
    _, ingestion = indexed
    leave = next(d for d in ingestion.doc_repo.list_documents() if d.filename.startswith("leave"))
    q = "home internet charges"
    hits = HybridRetriever(ingestion.vector_store).search(
        q, embed_query(q), ["public"], top_k=5, config=HybridConfig(use_reranker=False), doc_ids=[leave.doc_id])
    assert hits and all(h.doc_id == leave.doc_id for h in hits)


# ---------- retrieval service gate ----------

def test_gate_passes_for_answerable_and_fails_for_unrelated(indexed):
    settings, ingestion = indexed
    service = RetrievalService(settings, ingestion.vector_store)

    good = service.retrieve("How many days of sick leave do I get?", "employee")
    assert good.passed_gate and good.chunks[0].metadata["section"] == "Section 3: Sick Leave"
    assert good.best_rerank_score > 0.5

    bad = service.retrieve("What is the stock option vesting schedule?", "employee")
    assert not bad.passed_gate and bad.gate_reason in ("dense", "rerank")


def test_rerank_gate_catches_topical_but_irrelevant_matches(indexed):
    settings, ingestion = indexed
    strict = settings.model_copy(update={"confidence_threshold": 0.0, "rerank_threshold": 0.5})
    result = RetrievalService(strict, ingestion.vector_store).retrieve("What is the stock option vesting schedule?", "employee")
    assert result.gate_reason == "rerank"

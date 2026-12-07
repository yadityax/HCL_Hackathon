"""FR-04: version awareness."""
from datetime import date
from pathlib import Path

import pytest

from backend.core.config import Settings
from backend.services.ingestion_service import IngestionService
from backend.services.version_service import VersionService
from retrieval.embeddings import embed_query
from retrieval.vector_store import build_where

SYN = Path(__file__).resolve().parents[1] / "data" / "sample_policies" / "synthetic"
TRAVEL = {"policy_family": "travel_expense"}


@pytest.fixture
def env(tmp_path):
    settings = Settings(chroma_dir=tmp_path / "chroma", chroma_collection="version_test",
                        sqlite_path=tmp_path / "app.db", upload_dir=tmp_path / "uploads")
    ingestion = IngestionService(settings=settings)
    service = VersionService(ingestion.doc_repo, ingestion.vector_store)
    return ingestion, service


def search(ingestion, question, doc_ids=None, levels=("public",)):
    emb = embed_query(question)
    hits = ingestion.vector_store.search(emb, k=3, where=build_where(access_levels=list(levels), doc_ids=doc_ids))
    return hits, emb


def test_superseded_version_is_flagged_and_current_version_added(env):
    ingestion, service = env
    v1 = ingestion.ingest_path(SYN / "travel_expense_policy_v1.pdf", form_metadata=TRAVEL).document
    v2 = ingestion.ingest_path(SYN / "travel_expense_policy_v2.docx", form_metadata=TRAVEL).document

    # simulate retrieval that only found the old version
    hits, emb = search(ingestion, "When must travel expense claims be submitted?", doc_ids=[v1.doc_id])
    res = service.resolve(hits, emb, ["public"])

    assert any("v1.0 is superseded by" in w and "v2.0" in w for w in res.doc_warnings[v1.doc_id])
    added = [c for c in res.chunks if c.chunk_id in res.added_chunk_ids]
    assert added and added[0].doc_id == v2.doc_id
    assert "15 days" in added[0].text


def test_no_warning_for_current_approved_version(env):
    ingestion, service = env
    ingestion.ingest_path(SYN / "travel_expense_policy_v1.pdf", form_metadata=TRAVEL)
    v2 = ingestion.ingest_path(SYN / "travel_expense_policy_v2.docx", form_metadata=TRAVEL).document
    hits, emb = search(ingestion, "travel claim deadline", doc_ids=[v2.doc_id])
    res = service.resolve(hits, emb, ["public"])
    assert res.doc_warnings[v2.doc_id] == []
    assert res.added_chunk_ids == []


def test_unknown_status_is_flagged(env):
    ingestion, service = env
    doc = ingestion.ingest_path(SYN / "remote_work_guidelines.docx").document
    hits, emb = search(ingestion, "home internet reimbursement")
    warnings = service.resolve(hits, emb, ["public"]).doc_warnings[doc.doc_id]
    assert any("unknown approval status" in w and "no recorded version" in w for w in warnings)


def test_superseded_without_replacement(env):
    ingestion, service = env
    v1 = ingestion.ingest_path(SYN / "travel_expense_policy_v1.pdf", form_metadata=TRAVEL).document
    hits, emb = search(ingestion, "travel claim deadline")
    res = service.resolve(hits, emb, ["public"])
    assert any("no approved replacement" in w for w in res.doc_warnings[v1.doc_id])


def test_two_approved_versions_is_a_conflict_and_latest_wins(env):
    ingestion, service = env
    v1 = ingestion.ingest_path(SYN / "travel_expense_policy_v1.pdf",
                               form_metadata={**TRAVEL, "status": "approved"}).document
    v2 = ingestion.ingest_path(SYN / "travel_expense_policy_v2.docx", form_metadata=TRAVEL).document
    hits, emb = search(ingestion, "travel claim deadline")
    res = service.resolve(hits, emb, ["public"])

    assert any("Version conflict: 2 approved versions" in w for w in res.family_warnings["travel_expense"])
    assert any("superseded by" in w for w in res.doc_warnings[v1.doc_id])
    assert res.doc_warnings.get(v2.doc_id, []) == []


def test_future_effective_date_is_flagged(env):
    ingestion, service = env
    doc = ingestion.ingest_path(SYN / "leave_policy_v3.1.txt").document
    hits, emb = search(ingestion, "sick leave days")
    res = service.resolve(hits, emb, ["public"], today=date(2024, 1, 1))
    assert any("not effective until 2024-07-01" in w for w in res.doc_warnings[doc.doc_id])


def test_current_version_lookup_respects_access(env):
    ingestion, service = env
    v1 = ingestion.ingest_path(SYN / "travel_expense_policy_v1.pdf", form_metadata=TRAVEL).document
    ingestion.ingest_path(SYN / "travel_expense_policy_v2.docx", form_metadata={**TRAVEL, "access_level": "restricted"})
    hits, emb = search(ingestion, "travel claim deadline", doc_ids=[v1.doc_id])
    res = service.resolve(hits, emb, ["public"])
    assert res.added_chunk_ids == []  # the restricted v2 is never pulled in for an employee
    assert any("no approved replacement" in w for w in res.doc_warnings[v1.doc_id])


def test_warnings_for_cited_documents_only(env):
    ingestion, service = env
    remote = ingestion.ingest_path(SYN / "remote_work_guidelines.docx").document
    leave = ingestion.ingest_path(SYN / "leave_policy_v3.1.txt").document
    hits, emb = search(ingestion, "leave and remote work")
    res = service.resolve(hits, emb, ["public"])
    assert res.warnings_for([leave.doc_id], []) == []
    assert res.warnings_for([remote.doc_id], []) == res.doc_warnings[remote.doc_id]

from pathlib import Path

import pytest

import backend.services.ingestion_service as ingestion_module
from backend.core.config import Settings
from backend.services.ingestion_service import FileTooLargeError, IngestionService
from document_processing.models import UnsupportedFileTypeError
from retrieval.embeddings import embed_query
from retrieval.vector_store import build_where

SYN = Path(__file__).resolve().parents[1] / "data" / "sample_policies" / "synthetic"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        chroma_dir=tmp_path / "chroma",
        chroma_collection="test_chunks",
        sqlite_path=tmp_path / "app.db",
        upload_dir=tmp_path / "uploads",
    )


@pytest.fixture
def service(settings) -> IngestionService:
    return IngestionService(settings=settings)


def test_ingest_writes_registry_vectors_and_file(service, settings):
    result = service.ingest_path(SYN / "travel_expense_policy_v2.docx", form_metadata={"policy_family": "travel_expense"})
    doc = result.document

    assert not result.duplicate
    assert (doc.version, doc.status, doc.access_level) == ("2.0", "approved", "public")
    assert doc.policy_family == "travel_expense"
    assert service.doc_repo.get(doc.doc_id) == doc
    assert service.vector_store.count(build_where(doc_ids=[doc.doc_id])) == result.chunk_count == doc.chunk_count
    assert (settings.upload_dir / f"{doc.doc_id}.docx").exists()


def test_reupload_of_identical_file_is_detected(service):
    first = service.ingest_path(SYN / "leave_policy_v3.1.txt")
    second = service.ingest_path(SYN / "leave_policy_v3.1.txt")
    assert second.duplicate
    assert second.document.doc_id == first.document.doc_id
    assert service.vector_store.count() == first.chunk_count


def test_rejects_unsupported_and_oversized_files(tmp_path):
    service = IngestionService(settings=Settings(
        chroma_dir=tmp_path / "c", sqlite_path=tmp_path / "db", upload_dir=tmp_path / "u", max_upload_mb=0,
    ))
    with pytest.raises(UnsupportedFileTypeError):
        service.ingest_bytes("policy.xlsx", b"data")
    with pytest.raises(FileTooLargeError):
        service.ingest_bytes("policy.txt", b"Section 1: Scope\nSome policy text.")


def test_failed_ingestion_rolls_back_everything(service, settings, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("embedding service down")

    monkeypatch.setattr(ingestion_module, "embed_documents", boom)
    with pytest.raises(RuntimeError):
        service.ingest_path(SYN / "leave_policy_v3.1.txt")

    assert service.doc_repo.list_documents() == []
    assert service.vector_store.count() == 0
    assert not any(settings.upload_dir.iterdir())


def test_access_filter_hides_restricted_chunks(service):
    service.ingest_path(SYN / "disciplinary_investigation_sop.pdf")
    service.ingest_path(SYN / "leave_policy_v3.1.txt")
    query = embed_query("How long does a disciplinary investigation take?")

    employee_hits = service.vector_store.search(query, k=10, where=build_where(access_levels=["public"]))
    auditor_hits = service.vector_store.search(query, k=10, where=build_where(access_levels=["public", "restricted"]))

    assert employee_hits and all(h.metadata["access_level"] == "public" for h in employee_hits)
    assert auditor_hits[0].metadata["access_level"] == "restricted"


def test_search_ranks_the_relevant_clause_first(service):
    service.ingest_path(SYN / "travel_expense_policy_v2.docx")
    service.ingest_path(SYN / "leave_policy_v3.1.txt")
    hits = service.vector_store.search(embed_query("When must travel expense claims be submitted?"), k=3)

    top = hits[0]
    assert top.metadata["section"] == "Section 4: Expense Claim Submission"
    assert "15 days" in top.text
    assert 0 < top.score <= 1
    assert hits == sorted(hits, key=lambda h: h.score, reverse=True)


def test_delete_and_metadata_update(service, settings):
    doc = service.ingest_path(SYN / "travel_expense_policy_v1.pdf").document
    service.vector_store.update_document_metadata(doc.doc_id, status="superseded")
    chunks = service.vector_store.get_chunks(build_where(doc_ids=[doc.doc_id]))
    assert chunks and all(c.metadata["status"] == "superseded" for c in chunks)
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))

    assert service.delete_document(doc.doc_id) is True
    assert service.vector_store.count() == 0
    assert service.doc_repo.get(doc.doc_id) is None
    assert not (settings.upload_dir / f"{doc.doc_id}.pdf").exists()
    assert service.delete_document(doc.doc_id) is False


def test_form_value_unknown_does_not_override_document(service):
    result = service.ingest_path(SYN / "leave_policy_v3.1.txt", form_metadata={"version": "unknown"})
    assert result.document.version == "3.1"

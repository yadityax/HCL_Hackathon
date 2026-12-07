import sqlite3

import pytest

from database.db_manager import init_db
from database.models import (
    AccessLevel,
    AuditLogRecord,
    DocStatus,
    DocumentRecord,
    Endpoint,
    FeedbackRecord,
    Rating,
)
from database.repositories import AuditRepository, DocumentRepository, FeedbackRepository, new_id


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    return path


def make_doc(**overrides) -> DocumentRecord:
    data = dict(
        doc_id=new_id(),
        title="Travel and Expense Policy",
        policy_family="travel_expense",
        version="2.0",
        effective_date="2025-01-01",
        status=DocStatus.APPROVED,
        access_level=AccessLevel.PUBLIC,
        filename="travel_v2.docx",
        file_path="data/uploads/travel_v2.docx",
        file_type="docx",
        file_hash=new_id(),
    )
    data.update(overrides)
    return DocumentRecord(**data)


def test_init_db_is_idempotent(db_path):
    init_db(db_path)
    init_db(db_path)


def test_document_insert_get_and_hash_lookup(db_path):
    repo = DocumentRepository(db_path)
    doc = repo.insert(make_doc())
    assert repo.get(doc.doc_id) == doc
    assert repo.get_by_hash(doc.file_hash).doc_id == doc.doc_id
    assert repo.get("missing") is None


def test_duplicate_file_hash_rejected(db_path):
    repo = DocumentRepository(db_path)
    repo.insert(make_doc(file_hash="same"))
    with pytest.raises(sqlite3.IntegrityError):
        repo.insert(make_doc(file_hash="same"))


def test_list_documents_filters_by_access_level(db_path):
    repo = DocumentRepository(db_path)
    repo.insert(make_doc(title="Public"))
    repo.insert(make_doc(title="Secret", access_level=AccessLevel.RESTRICTED, policy_family="disciplinary"))

    employee_view = repo.list_documents(access_levels=["public"])
    auditor_view = repo.list_documents(access_levels=["public", "restricted"])

    assert [d.title for d in employee_view] == ["Public"]
    assert len(auditor_view) == 2
    assert repo.list_documents(access_levels=[]) == []


def test_list_documents_by_family_and_status(db_path):
    repo = DocumentRepository(db_path)
    v1 = repo.insert(make_doc(version="1.0", status=DocStatus.SUPERSEDED))
    v2 = repo.insert(make_doc(version="2.0"))
    repo.insert(make_doc(policy_family="leave"))

    family = repo.list_documents(policy_family="travel_expense")
    assert {d.doc_id for d in family} == {v1.doc_id, v2.doc_id}
    approved = repo.list_documents(policy_family="travel_expense", status=DocStatus.APPROVED)
    assert [d.doc_id for d in approved] == [v2.doc_id]


def test_update_status_counts_and_delete(db_path):
    repo = DocumentRepository(db_path)
    doc = repo.insert(make_doc())
    repo.update_status(doc.doc_id, DocStatus.SUPERSEDED)
    repo.update_counts(doc.doc_id, page_count=3, chunk_count=12)
    updated = repo.get(doc.doc_id)
    assert updated.status == DocStatus.SUPERSEDED
    assert (updated.page_count, updated.chunk_count) == (3, 12)
    assert repo.delete(doc.doc_id) is True
    assert repo.get(doc.doc_id) is None


def test_audit_log_roundtrip_preserves_json_fields(db_path):
    repo = AuditRepository(db_path)
    log = AuditLogRecord(
        audit_id=new_id(),
        endpoint=Endpoint.ASK,
        user_role="employee",
        question="When must travel expense claims be submitted?",
        answer_status="answered",
        answer="Within 15 days of trip completion.",
        citations_json=[{"chunk_id": "c1", "doc_title": "Travel Policy", "section": "Section 4"}],
        retrieved_chunk_ids=["c1", "c2"],
        retrieval_scores=[0.82, 0.51],
        doc_ids=["d1"],
        version_warnings=["Version 1.0 is superseded"],
        llm_model="gemini-3.5-flash",
        top_k=5,
        confidence_threshold=0.35,
    )
    repo.insert(log)
    assert repo.get(log.audit_id) == log
    assert repo.list_logs()[0].audit_id == log.audit_id
    assert repo.list_logs(endpoint="compare") == []


def test_feedback_requires_existing_audit(db_path):
    audit_repo, fb_repo = AuditRepository(db_path), FeedbackRepository(db_path)
    log = audit_repo.insert(
        AuditLogRecord(audit_id=new_id(), endpoint=Endpoint.ASK, user_role="employee",
                       question="q", answer_status="answered")
    )
    fb_repo.insert(FeedbackRecord(feedback_id=new_id(), audit_id=log.audit_id,
                                  user_role="auditor", rating=Rating.HELPFUL, comment="correct"))
    fb_repo.insert(FeedbackRecord(feedback_id=new_id(), audit_id=log.audit_id,
                                  user_role="auditor", rating=Rating.NOT_HELPFUL))

    assert len(fb_repo.list_for_audit(log.audit_id)) == 2
    assert fb_repo.summary() == {"helpful": 1, "not_helpful": 1}
    with pytest.raises(sqlite3.IntegrityError):
        fb_repo.insert(FeedbackRecord(feedback_id=new_id(), audit_id="missing",
                                      user_role="auditor", rating=Rating.HELPFUL))

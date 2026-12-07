"""Audit trail for every answer (FR-08) with restricted-content sanitisation (FR-07).

What is stored per request: question, status, answer, citations, retrieved chunk IDs and
scores, version warnings, and the exact model / prompt / retrieval settings used, so a
reviewer can re-run the same retrieval and inspect the same passages.

What is NOT stored: chunk text. Citation quotes from restricted documents are replaced
with a redaction marker; the chunk_id is kept so an authorised reviewer can look the
passage up in the index.
"""
from backend.core.config import Settings, get_settings
from backend.schemas.comparison import CompareResponse
from backend.schemas.feedback import AuditLogOut
from backend.schemas.response import AskResponse, Citation
from database.models import AuditLogRecord, Endpoint, FeedbackRecord, Rating
from database.repositories import AuditRepository, FeedbackRepository, new_id
from llm.prompt_manager import COMPARE_PROMPT_VERSION, PROMPT_VERSION

REDACTED = "[REDACTED: restricted passage - look up by chunk_id]"


class AuditNotFoundError(LookupError):
    pass


def _sanitised(citations: list[Citation], **extra) -> list[dict]:
    out = []
    for c in citations:
        item = {**c.model_dump(mode="json"), **extra}
        if c.access_level != "public":
            item["quote"] = REDACTED
        out.append(item)
    return out


class AuditService:
    def __init__(
        self,
        settings: Settings | None = None,
        audit_repo: AuditRepository | None = None,
        feedback_repo: FeedbackRepository | None = None,
    ):
        self.settings = settings or get_settings()
        self.audit_repo = audit_repo or AuditRepository(self.settings.sqlite_path)
        self.feedback_repo = feedback_repo or FeedbackRepository(self.settings.sqlite_path)

    def log_ask(self, response: AskResponse, role: str, top_k: int | None = None, username: str = "") -> str:
        """Persist one /ask result and return its audit_id."""
        citations = _sanitised(response.citations)
        contains_restricted = any(p.access_level != "public" for p in response.retrieved)
        record = AuditLogRecord(
            audit_id=new_id(),
            endpoint=Endpoint.ASK,
            user_role=role,
            username=username,
            question=response.question,
            answer_status=response.status,
            answer=response.answer,
            citations_json=citations,
            retrieved_chunk_ids=[p.chunk_id for p in response.retrieved],
            retrieval_scores=[p.score for p in response.retrieved],
            doc_ids=list(dict.fromkeys(p.doc_id for p in response.retrieved)),
            version_warnings=response.version_warnings,
            contains_restricted=contains_restricted,
            llm_model=response.model,
            embedding_model=self.settings.embedding_model,
            prompt_version=PROMPT_VERSION,
            top_k=top_k or self.settings.top_k,
            confidence_threshold=self.settings.confidence_threshold,
            latency_ms=response.latency_ms,
        )
        self.audit_repo.insert(record)
        return record.audit_id

    def log_compare(self, response: CompareResponse, role: str, username: str = "") -> str:
        """Persist one /compare result and return its audit_id."""
        citations = []
        for d in response.differences:
            citations += _sanitised(d.doc_a_citations, side="A", aspect=d.aspect)
            citations += _sanitised(d.doc_b_citations, side="B", aspect=d.aspect)
        retrieved = response.retrieved_a + response.retrieved_b
        a, b = response.doc_a, response.doc_b
        record = AuditLogRecord(
            audit_id=new_id(),
            endpoint=Endpoint.COMPARE,
            user_role=role,
            username=username,
            question=f"Compare on '{response.topic}': A = {a.title} v{a.version} | B = {b.title} v{b.version}",
            answer_status=response.status,
            answer=response.summary,
            citations_json=citations,
            retrieved_chunk_ids=[p.chunk_id for p in retrieved],
            retrieval_scores=[p.score for p in retrieved],
            doc_ids=[a.doc_id, b.doc_id],
            version_warnings=[response.version_note] if response.version_note else [],
            contains_restricted=any(p.access_level != "public" for p in retrieved),
            llm_model=response.model,
            embedding_model=self.settings.embedding_model,
            prompt_version=COMPARE_PROMPT_VERSION,
            top_k=len(response.retrieved_a),
            confidence_threshold=self.settings.confidence_threshold,
            latency_ms=response.latency_ms,
        )
        self.audit_repo.insert(record)
        return record.audit_id

    def add_feedback(self, audit_id: str, role: str, rating: str, comment: str = "", username: str = "") -> FeedbackRecord:
        log = self.audit_repo.get(audit_id)
        if log is None:
            raise AuditNotFoundError(audit_id)
        # employees may only rate their own answers; auditors may rate any answer
        if role != "auditor" and (log.user_role != role or (log.username and log.username != username)):
            raise AuditNotFoundError(audit_id)
        record = FeedbackRecord(
            feedback_id=new_id(), audit_id=audit_id, user_role=role,
            rating=Rating(rating), comment=comment.strip(),
        )
        return self.feedback_repo.insert(record)

    def get_log(self, audit_id: str) -> AuditLogOut:
        log = self.audit_repo.get(audit_id)
        if log is None:
            raise AuditNotFoundError(audit_id)
        return AuditLogOut(**log.model_dump(), feedback=self.feedback_repo.list_for_audit(audit_id))

    def list_logs(self, limit: int = 50, offset: int = 0, endpoint: str | None = None) -> list[AuditLogOut]:
        return [
            AuditLogOut(**log.model_dump(), feedback=self.feedback_repo.list_for_audit(log.audit_id))
            for log in self.audit_repo.list_logs(limit=limit, offset=offset, endpoint=endpoint)
        ]

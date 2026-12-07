"""Shared fixtures: an isolated API wired to a temporary index and a fake LLM."""
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core import dependencies as deps
from backend.core.config import Settings
from backend.main import app
from backend.schemas.comparison import LLMClauseDiff, LLMComparison
from backend.schemas.response import LLMAnswer, LLMCitation
from backend.services.audit_service import AuditService
from backend.services.auth_service import AuthService
from backend.services.comparison_service import ComparisonService
from backend.services.generation_service import GenerationService
from backend.services.ingestion_service import IngestionService
from backend.services.retrieval_service import RetrievalService
from database.repositories import DocumentRepository

SYN = Path(__file__).resolve().parents[1] / "data" / "sample_policies" / "synthetic"
AUDITOR_CODE = "test-auditor-code"


class QuoteFirstPassageLLM:
    """Fake generator: answers by quoting the first passage; records what it was shown."""

    def __init__(self):
        self.seen_chunks: list = []

    def generate(self, question, chunks, version_notes=None):
        self.seen_chunks.extend(chunks)
        self.version_notes = version_notes
        first = chunks[0]
        quote = first.text.split("\n")[0][:120]
        return LLMAnswer(status="answered", answer=quote,
                         citations=[LLMCitation(chunk_id=first.chunk_id, quote=quote)])

    def compare(self, topic, doc_a_label, chunks_a, doc_b_label, chunks_b, version_note=None):
        self.compare_calls = getattr(self, "compare_calls", []) + [(chunks_a, chunks_b, version_note)]

        def cite(chunks):
            return [LLMCitation(chunk_id=chunks[0].chunk_id, quote=chunks[0].text.split("\n")[0][:100])] if chunks else []

        return LLMComparison(status="compared", summary=f"Compared on {topic}.", differences=[LLMClauseDiff(
            aspect=topic, change_type="changed" if chunks_a and chunks_b else ("only_in_a" if chunks_a else "only_in_b"),
            doc_a_position="A position", doc_b_position="B position",
            doc_a_citations=cite(chunks_a), doc_b_citations=cite(chunks_b),
        )])


@dataclass
class ApiHarness:
    client: TestClient
    settings: Settings
    ingestion: IngestionService
    llm: QuoteFirstPassageLLM
    doc_ids: dict[str, str]
    tokens: dict[str, str]  # role -> bearer token of a logged-in test user

    def headers(self, role):
        return {"Authorization": f"Bearer {self.tokens.get(role, role)}"} if role else {}

    def get(self, url, role="employee", **kw):
        return self.client.get(url, headers=self.headers(role), **kw)

    def post(self, url, role="employee", **kw):
        return self.client.post(url, headers=self.headers(role), **kw)

    def delete(self, url, role="auditor", **kw):
        return self.client.delete(url, headers=self.headers(role), **kw)


@pytest.fixture
def api(tmp_path) -> ApiHarness:
    settings = Settings(
        chroma_dir=tmp_path / "chroma", chroma_collection="api_test",
        sqlite_path=tmp_path / "app.db", upload_dir=tmp_path / "uploads",
        auditor_signup_code=AUDITOR_CODE,
    )
    ingestion = IngestionService(settings=settings)
    auth = AuthService(settings)
    tokens = {}
    for role in ("employee", "auditor"):
        auth.signup(f"Test {role}", f"test_{role}", "passw0rd!", role, AUDITOR_CODE)
        tokens[role] = auth.login(f"test_{role}", "passw0rd!")[0]
    doc_ids = {
        name: ingestion.ingest_path(SYN / name).document.doc_id
        for name in ("travel_expense_policy_v2.docx", "leave_policy_v3.1.txt", "disciplinary_investigation_sop.pdf")
    }
    llm = QuoteFirstPassageLLM()
    generation = GenerationService(
        settings=settings, retrieval=RetrievalService(settings, ingestion.vector_store), generator=llm,
    )

    app.dependency_overrides = {
        deps.get_vector_store: lambda: ingestion.vector_store,
        deps.get_ingestion_service: lambda: ingestion,
        deps.get_generation_service: lambda: generation,
        deps.get_audit_service: lambda: AuditService(settings),
        deps.get_document_repository: lambda: DocumentRepository(settings.sqlite_path),
        deps.get_auth_service: lambda: auth,
        deps.get_comparison_service: lambda: ComparisonService(
            settings, RetrievalService(settings, ingestion.vector_store), llm, DocumentRepository(settings.sqlite_path),
        ),
    }
    with TestClient(app) as client:
        yield ApiHarness(client, settings, ingestion, llm, doc_ids, tokens)
    app.dependency_overrides = {}

"""Clause comparison (FR-05).

    doc A + doc B + topic + role
      -> both documents must exist and be visible to the role (otherwise 404)
      -> hybrid retrieval of the top passages for the topic within each document
      -> a side counts as "found" only if its best passage passes the relevance gate
      -> neither side found => insufficient_evidence without calling the LLM
      -> LLM structured comparison (citations per side)
      -> validation: citations must come from the correct side, quotes are verified,
         differences without any verified citation are dropped
      -> version note when both documents are versions of the same policy
"""
import logging
import time

from backend.core.config import Settings, get_settings
from backend.schemas.comparison import (
    ClauseDiff,
    ComparedDocument,
    CompareResponse,
    LLMComparison,
)
from backend.schemas.response import Citation, LLMCitation
from backend.services.access_service import allowed_access_levels, can_access
from backend.services.generation_service import _passage, _to_citation
from backend.services.grounding import verify_quote
from backend.services.retrieval_service import RetrievalService
from backend.services.version_service import VersionService
from database.models import DocumentRecord
from database.repositories import DocumentRepository
from llm.answer_generator import AnswerGenerator
from llm.prompts.abstention_prompt import ERROR_MESSAGE
from retrieval.embeddings import embed_query
from retrieval.vector_store import RetrievedChunk

logger = logging.getLogger(__name__)

PASSAGES_PER_DOCUMENT = 3
INSUFFICIENT = "Neither document contains passages that address this topic."


class DocumentNotFoundError(LookupError):
    pass


class SameDocumentError(ValueError):
    pass


def _label(doc: DocumentRecord) -> str:
    version = f"v{doc.version}" if doc.version != "unknown" else "version unknown"
    return f"{doc.title} ({version}, status: {doc.status}, effective {doc.effective_date})"


class ComparisonService:
    def __init__(
        self,
        settings: Settings | None = None,
        retrieval: RetrievalService | None = None,
        generator: AnswerGenerator | None = None,
        doc_repo: DocumentRepository | None = None,
    ):
        self.settings = settings or get_settings()
        self.retrieval = retrieval or RetrievalService(self.settings)
        self.generator = generator or AnswerGenerator()
        self.doc_repo = doc_repo or DocumentRepository(self.settings.sqlite_path)

    # ---------- public ----------

    def compare(self, doc_a_id: str, doc_b_id: str, topic: str, role: str) -> CompareResponse:
        started = time.perf_counter()
        if doc_a_id == doc_b_id:
            raise SameDocumentError("Choose two different documents to compare.")
        doc_a, doc_b = self._load(doc_a_id, role), self._load(doc_b_id, role)

        levels = allowed_access_levels(role)
        embedding = embed_query(topic, self.settings.embedding_model)
        chunks_a, found_a = self._passages(topic, embedding, levels, doc_a.doc_id)
        chunks_b, found_b = self._passages(topic, embedding, levels, doc_b.doc_id)

        response = CompareResponse(
            topic=topic,
            status="insufficient_evidence",
            summary=INSUFFICIENT,
            doc_a=self._compared(doc_a, found_a),
            doc_b=self._compared(doc_b, found_b),
            version_note=self.version_note(doc_a, doc_b, levels),
            retrieved_a=[_passage(c) for c in chunks_a],
            retrieved_b=[_passage(c) for c in chunks_b],
            model=self.settings.llm_model,
        )

        if found_a or found_b:
            try:
                llm_result = self.generator.compare(
                    topic,
                    _label(doc_a), chunks_a if found_a else [],
                    _label(doc_b), chunks_b if found_b else [],
                    response.version_note,
                )
                self._apply(response, llm_result, chunks_a if found_a else [], chunks_b if found_b else [])
            except Exception:
                logger.exception("LLM comparison failed")
                response.status, response.summary = "error", ERROR_MESSAGE

        response.latency_ms = int((time.perf_counter() - started) * 1000)
        return response

    def version_note(self, doc_a: DocumentRecord, doc_b: DocumentRecord, access_levels: list[str]) -> str | None:
        if doc_a.policy_family != doc_b.policy_family:
            return None
        family = self.doc_repo.list_documents(access_levels=access_levels, policy_family=doc_a.policy_family)
        current = VersionService.current_version(family)
        names = {doc_a.doc_id: "Document A", doc_b.doc_id: "Document B"}
        if current is None:
            return "Both documents are versions of the same policy, but no approved version is registered."
        if current.doc_id in names:
            other = doc_b if current.doc_id == doc_a.doc_id else doc_a
            return (
                f"Both documents are versions of the same policy. {names[current.doc_id]} (v{current.version}, "
                f"effective {current.effective_date}) is the current approved version; "
                f"{names[other.doc_id]} (v{other.version}) is {other.status}."
            )
        return (
            f"Both documents are versions of the same policy, but neither is current: the approved version is "
            f"v{current.version} (effective {current.effective_date})."
        )

    # ---------- internals ----------

    def _load(self, doc_id: str, role: str) -> DocumentRecord:
        doc = self.doc_repo.get(doc_id)
        # same response for missing and not-permitted documents, so restricted ones are not revealed
        if doc is None or not can_access(role, doc):
            raise DocumentNotFoundError(doc_id)
        return doc

    def _passages(
        self, topic: str, embedding: list[float], levels: list[str], doc_id: str
    ) -> tuple[list[RetrievedChunk], bool]:
        s = self.settings
        chunks = self.retrieval.hybrid.search(
            topic, embedding, levels, top_k=PASSAGES_PER_DOCUMENT, config=self.retrieval.hybrid_config(), doc_ids=[doc_id],
        )
        if not chunks:
            return [], False
        if s.use_reranker:
            found = max(c.rerank_score or 0.0 for c in chunks) >= s.rerank_threshold
        else:
            found = max(c.dense_score or 0.0 for c in chunks) >= s.confidence_threshold
        return chunks, found

    @staticmethod
    def _compared(doc: DocumentRecord, found: bool) -> ComparedDocument:
        return ComparedDocument(
            doc_id=doc.doc_id, title=doc.title, version=doc.version, status=str(doc.status),
            effective_date=doc.effective_date, found_relevant_passages=found,
        )

    @staticmethod
    def _side_citations(
        cits: list[LLMCitation], chunks: list[RetrievedChunk], side: str, warnings: list[str]
    ) -> list[Citation]:
        by_id = {c.chunk_id: c for c in chunks}
        out = []
        for cit in cits:
            chunk = by_id.get(cit.chunk_id.strip())
            if chunk is None:
                warnings.append(f"Dropped a Document {side} citation to a passage not from Document {side} ({cit.chunk_id}).")
                continue
            verified = verify_quote(cit.quote, chunk.text)
            if not verified:
                warnings.append(f"Quote not found verbatim in {chunk.citation_label}; treat with caution.")
            out.append(_to_citation(chunk, cit.quote, verified))
        return out

    def _apply(
        self,
        response: CompareResponse,
        result: LLMComparison,
        chunks_a: list[RetrievedChunk],
        chunks_b: list[RetrievedChunk],
    ) -> None:
        warnings = response.grounding_warnings
        diffs: list[ClauseDiff] = []
        for d in result.differences:
            cits_a = self._side_citations(d.doc_a_citations, chunks_a, "A", warnings)
            cits_b = self._side_citations(d.doc_b_citations, chunks_b, "B", warnings)
            if not any(c.quote_verified for c in cits_a + cits_b):
                warnings.append(f"Dropped the point '{d.aspect}' because no quote could be verified.")
                continue
            diffs.append(ClauseDiff(
                aspect=d.aspect, change_type=d.change_type,
                doc_a_position=d.doc_a_position, doc_b_position=d.doc_b_position,
                doc_a_citations=cits_a, doc_b_citations=cits_b,
            ))

        response.differences = diffs
        if result.status == "compared" and diffs:
            response.status, response.summary = "compared", result.summary.strip()
        else:
            response.status, response.summary = "insufficient_evidence", INSUFFICIENT

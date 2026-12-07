"""Grounded Q&A pipeline (FR-03, FR-04, FR-06).

    question + role
      -> access-filtered hybrid retrieval (dense + BM25 -> RRF -> rerank) -> top-k
      -> confidence gate (cosine and rerank thresholds) => abstain without calling the LLM
      -> version resolution: registry notes, current-version passage added if only an old
         version was retrieved
      -> LLM structured answer (chunk_id + verbatim quote citations)
      -> citation validation: drop citations to chunks that were not given to the model,
         verify each quote against the passage text, fill title/version/section/page from
         chunk metadata
      -> "answered"/"conflict" with no verified citation is downgraded to "abstained"

CLI (run from project root):
    python -m backend.services.generation_service "When must travel claims be submitted?" --role employee
"""
import argparse
import json
import logging
import time

from backend.core.config import Settings, get_settings
from backend.schemas.response import AskResponse, Citation, LLMAnswer, RetrievedPassage
from backend.services.grounding import verify_quote
from backend.services.retrieval_service import RetrievalResult, RetrievalService
from backend.services.version_service import VersionResolution, VersionService
from database.repositories import DocumentRepository
from llm.answer_generator import AnswerGenerator
from llm.prompts.abstention_prompt import (
    ABSTAIN_MESSAGE,
    ERROR_MESSAGE,
    INFERRED_ANSWER,
    LOW_DENSE_SCORE,
    LOW_RERANK_SCORE,
    NO_ACCESSIBLE_DOCUMENTS,
    UNLINKED_ANSWER,
    UNVERIFIED_QUOTES,
)
from retrieval.vector_store import RetrievedChunk

logger = logging.getLogger(__name__)


def _to_citation(chunk: RetrievedChunk, quote: str, verified: bool) -> Citation:
    meta = chunk.metadata
    return Citation(
        chunk_id=chunk.chunk_id,
        doc_id=meta["doc_id"],
        doc_title=meta.get("title", "unknown"),
        version=meta.get("version", "unknown"),
        status=meta.get("status", "unknown"),
        effective_date=meta.get("effective_date", "unknown"),
        access_level=meta.get("access_level", "public"),
        section=meta.get("section") or None,
        page_start=meta.get("page_start") or None,
        page_end=meta.get("page_end") or None,
        citation_label=chunk.citation_label,
        quote=quote.strip(),
        quote_verified=verified,
    )


def _passage(c: RetrievedChunk) -> RetrievedPassage:
    return RetrievedPassage(
        chunk_id=c.chunk_id,
        doc_id=c.doc_id,
        citation_label=c.citation_label,
        access_level=c.metadata.get("access_level", "public"),
        score=round(c.score, 4),
        dense_score=round(c.dense_score, 4) if c.dense_score is not None else None,
        rerank_score=c.rerank_score,
    )


class GenerationService:
    def __init__(
        self,
        settings: Settings | None = None,
        retrieval: RetrievalService | None = None,
        generator: AnswerGenerator | None = None,
        versions: VersionService | None = None,
    ):
        self.settings = settings or get_settings()
        self.retrieval = retrieval or RetrievalService(self.settings)
        self.generator = generator or AnswerGenerator()
        self.versions = versions or VersionService(
            DocumentRepository(self.settings.sqlite_path), self.retrieval.vector_store
        )

    def ask(
        self,
        question: str,
        role: str,
        top_k: int | None = None,
        doc_ids: list[str] | None = None,
    ) -> AskResponse:
        started = time.perf_counter()
        retrieval = self.retrieval.retrieve(question, role, top_k=top_k, doc_ids=doc_ids)
        response = self._answer(question, retrieval)
        response.latency_ms = int((time.perf_counter() - started) * 1000)
        return response

    def _answer(self, question: str, retrieval: RetrievalResult) -> AskResponse:
        base = AskResponse(
            question=question,
            status="abstained",
            answer=ABSTAIN_MESSAGE,
            retrieved=[_passage(c) for c in retrieval.chunks],
            best_score=round(retrieval.best_score, 4) if retrieval.best_score is not None else None,
            best_rerank_score=retrieval.best_rerank_score,
            model=self.settings.llm_model,
        )

        if not retrieval.passed_gate:
            if retrieval.best_score is None:
                base.missing_evidence = NO_ACCESSIBLE_DOCUMENTS
            elif retrieval.gate_reason == "rerank":
                base.missing_evidence = LOW_RERANK_SCORE.format(
                    score=retrieval.best_rerank_score, threshold=retrieval.rerank_threshold)
            else:
                base.missing_evidence = LOW_DENSE_SCORE.format(
                    score=retrieval.best_score, threshold=retrieval.threshold)
            return base

        resolution = self.versions.resolve(retrieval.chunks, retrieval.query_embedding, retrieval.access_levels)
        base.retrieved = [_passage(c) for c in resolution.chunks]

        try:
            llm_answer = self.generator.generate(question, resolution.chunks, resolution.all_warnings())
        except Exception:
            logger.exception("LLM generation failed")
            base.status, base.answer = "error", ERROR_MESSAGE
            return base

        return self._validate(base, llm_answer, resolution)

    @staticmethod
    def _validate(base: AskResponse, llm_answer: LLMAnswer, resolution: VersionResolution) -> AskResponse:
        by_id = {c.chunk_id: c for c in resolution.chunks}
        citations: list[Citation] = []
        for cit in llm_answer.citations:
            chunk = by_id.get(cit.chunk_id.strip())
            if chunk is None:
                base.grounding_warnings.append(f"Dropped a citation to a passage that was not provided ({cit.chunk_id}).")
                continue
            verified = verify_quote(cit.quote, chunk.text)
            if not verified:
                base.grounding_warnings.append(
                    f"Quote not found verbatim in {chunk.citation_label}; treat this citation with caution."
                )
            citations.append(_to_citation(chunk, cit.quote, verified))

        base.status = llm_answer.status
        base.answer = llm_answer.answer.strip()
        base.citations = citations
        base.missing_evidence = llm_answer.missing_evidence
        base.clarifying_question = llm_answer.clarifying_question

        if base.status in ("answered", "conflict"):
            reason = None
            if llm_answer.directly_stated is False:
                reason = INFERRED_ANSWER
            elif not citations:
                reason = UNLINKED_ANSWER
            elif not any(c.quote_verified for c in citations):
                reason = UNVERIFIED_QUOTES
            if reason:
                base.status, base.answer, base.missing_evidence = "abstained", ABSTAIN_MESSAGE, reason
                base.citations = []

        cited_docs = list(dict.fromkeys(c.doc_id for c in base.citations))
        cited_families = list(dict.fromkeys(
            by_id[c.chunk_id].metadata.get("policy_family", "") for c in base.citations
        ))
        base.version_warnings = resolution.warnings_for(cited_docs, cited_families)
        return base


def _main() -> None:
    parser = argparse.ArgumentParser(description="Ask a policy question from the command line")
    parser.add_argument("question")
    parser.add_argument("--role", default="employee")
    parser.add_argument("--top-k", type=int, default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    response = GenerationService().ask(args.question, args.role, top_k=args.top_k)
    print(json.dumps(response.model_dump(exclude={"retrieved"}), indent=2, ensure_ascii=False))
    print("\nretrieved:")
    for p in response.retrieved:
        print(f"  final={p.score:.3f} dense={p.dense_score} rerank={p.rerank_score}  {p.citation_label}")


if __name__ == "__main__":
    _main()

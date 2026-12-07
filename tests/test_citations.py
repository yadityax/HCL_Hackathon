"""Grounding: every displayed quote must be traceable to the cited passage."""
import pytest

from backend.schemas.response import AskResponse, LLMAnswer, LLMCitation
from backend.services.generation_service import GenerationService
from backend.services.grounding import verify_quote
from backend.services.version_service import VersionResolution
from retrieval.vector_store import RetrievedChunk

PASSAGE = (
    "4.1 Claims must be submitted within 15 days of trip completion.\n\n"
    "4.2 Claims must include digital copies of receipts for every expense above INR 300."
)


@pytest.mark.parametrize("quote", [
    "Claims must be submitted within 15 days of trip completion.",
    "claims must be submitted within 15 days of trip completion",      # case / trailing period
    "“Claims must be submitted within 15 days”",              # curly quotes
    "Claims must be submitted ... every expense above INR 300",          # ellipsis, in order
    "submitted within 15 days of trip completion. 4.2 Claims must include",  # across clauses
])
def test_verify_quote_accepts_faithful_quotes(quote):
    assert verify_quote(quote, PASSAGE)


@pytest.mark.parametrize("quote", [
    "Claims must be submitted within 30 days of trip completion.",   # changed number
    "Claims are due two weeks after the trip.",                       # paraphrase
    "every expense above INR 300 ... Claims must be submitted",       # wrong order
    "",
    "...",
])
def test_verify_quote_rejects_unfaithful_quotes(quote):
    assert not verify_quote(quote, PASSAGE)


def _chunk(cid: str) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=cid, text=PASSAGE, score=0.9, metadata={
        "doc_id": "doc1", "title": "Travel Policy", "version": "2.0", "status": "approved",
        "effective_date": "2025-01-01", "access_level": "public", "policy_family": "travel",
        "section": "Section 4", "citation_label": "Travel Policy v2.0, Section 4",
    })


def _validate(llm_answer: LLMAnswer) -> AskResponse:
    base = AskResponse(question="q", status="abstained", answer="")
    return GenerationService._validate(base, llm_answer, VersionResolution(chunks=[_chunk("c1")]))


def test_unverified_quote_is_kept_but_flagged_when_another_is_verified():
    resp = _validate(LLMAnswer(status="answered", answer="15 days", citations=[
        LLMCitation(chunk_id="c1", quote="Claims must be submitted within 15 days of trip completion."),
        LLMCitation(chunk_id="c1", quote="Late claims are always approved."),
    ]))
    assert resp.status == "answered"
    assert [c.quote_verified for c in resp.citations] == [True, False]
    assert any("not found verbatim" in w for w in resp.grounding_warnings)


def test_answer_with_only_unverified_quotes_abstains():
    resp = _validate(LLMAnswer(status="answered", answer="Claims are due in 30 days.", citations=[
        LLMCitation(chunk_id="c1", quote="Claims must be submitted within 30 days of trip completion."),
    ]))
    assert resp.status == "abstained"
    assert resp.citations == []
    assert "could be found" in resp.missing_evidence


def test_conflict_also_requires_verified_quotes():
    resp = _validate(LLMAnswer(status="conflict", answer="Two rules.", citations=[
        LLMCitation(chunk_id="c1", quote="made up text that is not in the passage at all"),
    ]))
    assert resp.status == "abstained"


def test_abstention_passes_through_without_citations():
    resp = _validate(LLMAnswer(status="abstained", answer="Not stated.", missing_evidence="approval process"))
    assert resp.status == "abstained"
    assert resp.missing_evidence == "approval process"


def test_inferred_answer_is_downgraded_to_abstain():
    resp = _validate(LLMAnswer(status="answered", answer="No, they are not automatic.", directly_stated=False,
                               citations=[LLMCitation(chunk_id="c1", quote="Claims must be submitted within 15 days")]))
    assert resp.status == "abstained"
    assert "do not explicitly state" in resp.missing_evidence

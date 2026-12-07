"""Answer schemas.

Two layers on purpose:
- LLMAnswer / LLMCitation: what the model is allowed to produce. A citation is only a
  chunk_id plus a verbatim quote; the model never writes titles, sections or pages.
- AskResponse / Citation: what the API returns. Document title, version, section and page
  are filled in from the vector-store metadata of the cited chunk, so they cannot be invented.
"""
from typing import Literal

from pydantic import BaseModel, Field

LLMStatus = Literal["answered", "abstained", "needs_clarification", "conflict"]
ResponseStatus = Literal["answered", "abstained", "needs_clarification", "conflict", "error"]


class LLMCitation(BaseModel):
    chunk_id: str = Field(description="The chunk_id of the passage that supports the claim, copied exactly.")
    quote: str = Field(description="A short verbatim excerpt (max ~40 words) copied exactly from that passage.")


class LLMAnswer(BaseModel):
    status: LLMStatus = Field(
        description=(
            "answered: the passages directly support an answer. "
            "abstained: the passages do not contain the information. "
            "needs_clarification: the question is ambiguous. "
            "conflict: passages from different documents contradict each other."
        )
    )
    answer: str = Field(description="The answer, or an explanation of why no answer can be given.")
    citations: list[LLMCitation] = Field(
        default_factory=list, description="One entry per supporting passage. Empty only when abstaining."
    )
    missing_evidence: str | None = Field(
        default=None, description="When abstaining: what information is missing and who could provide it."
    )
    clarifying_question: str | None = Field(
        default=None, description="When status is needs_clarification: the question to ask the user."
    )
    directly_stated: bool | None = Field(
        default=None,
        description=(
            "True only if the cited passages explicitly state the answer to the question asked. "
            "False if the answer is inferred from related rules or procedures."
        ),
    )


class Citation(BaseModel):
    chunk_id: str
    doc_id: str
    doc_title: str
    version: str
    status: str
    effective_date: str
    access_level: str = "public"
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    citation_label: str
    quote: str
    quote_verified: bool = True  # quote found verbatim (after normalisation) in the cited passage


class RetrievedPassage(BaseModel):
    chunk_id: str
    doc_id: str
    citation_label: str
    access_level: str = "public"
    score: float
    dense_score: float | None = None
    rerank_score: float | None = None


class AskResponse(BaseModel):
    question: str
    status: ResponseStatus
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    missing_evidence: str | None = None
    clarifying_question: str | None = None
    version_warnings: list[str] = Field(default_factory=list)
    grounding_warnings: list[str] = Field(default_factory=list)
    retrieved: list[RetrievedPassage] = Field(default_factory=list)
    best_score: float | None = None
    best_rerank_score: float | None = None
    audit_id: str | None = None
    model: str = ""
    latency_ms: int = 0

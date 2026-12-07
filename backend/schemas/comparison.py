"""Clause comparison schemas (FR-05).

As with Q&A, the model only returns chunk_ids and verbatim quotes per side; document
titles, versions, sections and pages are filled in from chunk metadata.
"""
from typing import Literal

from pydantic import BaseModel, Field

from backend.schemas.response import Citation, LLMCitation, RetrievedPassage

ChangeType = Literal["changed", "only_in_a", "only_in_b", "same"]


class CompareRequest(BaseModel):
    doc_a_id: str
    doc_b_id: str
    topic: str = Field(min_length=3, max_length=500, description="What to compare, e.g. 'claim submission deadline'")


# ---------- LLM output ----------

class LLMClauseDiff(BaseModel):
    aspect: str = Field(description="Short name of the point being compared, e.g. 'Submission deadline'.")
    change_type: ChangeType = Field(
        description="changed: both documents address it differently. only_in_a / only_in_b: only one document "
                    "addresses it. same: both say the same thing."
    )
    doc_a_position: str = Field(description="What Document A says, or 'Not stated in Document A'.")
    doc_b_position: str = Field(description="What Document B says, or 'Not stated in Document B'.")
    doc_a_citations: list[LLMCitation] = Field(default_factory=list, description="Citations from Document A only.")
    doc_b_citations: list[LLMCitation] = Field(default_factory=list, description="Citations from Document B only.")


class LLMComparison(BaseModel):
    status: Literal["compared", "insufficient_evidence"] = Field(
        description="insufficient_evidence when neither document's passages address the topic."
    )
    summary: str = Field(description="Two or three sentences summarising the supported differences.")
    differences: list[LLMClauseDiff] = Field(default_factory=list)


# ---------- API response ----------

class ComparedDocument(BaseModel):
    doc_id: str
    title: str
    version: str
    status: str
    effective_date: str
    found_relevant_passages: bool


class ClauseDiff(BaseModel):
    aspect: str
    change_type: ChangeType
    doc_a_position: str
    doc_b_position: str
    doc_a_citations: list[Citation] = Field(default_factory=list)
    doc_b_citations: list[Citation] = Field(default_factory=list)


class CompareResponse(BaseModel):
    topic: str
    status: Literal["compared", "insufficient_evidence", "error"]
    summary: str
    doc_a: ComparedDocument
    doc_b: ComparedDocument
    differences: list[ClauseDiff] = Field(default_factory=list)
    version_note: str | None = None
    grounding_warnings: list[str] = Field(default_factory=list)
    retrieved_a: list[RetrievedPassage] = Field(default_factory=list)
    retrieved_b: list[RetrievedPassage] = Field(default_factory=list)
    audit_id: str | None = None
    model: str = ""
    latency_ms: int = 0

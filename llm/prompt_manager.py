"""Builds chat messages from prompt templates.

PROMPT_VERSION is recorded in every audit row; bump it whenever a prompt's wording changes
so answers can be traced to the exact prompt that produced them.
"""
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from llm.prompts.comparison_prompt import COMPARISON_PROMPT, COMPARISON_SYSTEM_PROMPT, NO_PASSAGES
from llm.prompts.conflict_prompt import NO_VERSION_NOTES, VERSION_NOTES_TEMPLATE
from llm.prompts.qa_prompt import PASSAGE_TEMPLATE, QA_PROMPT
from llm.prompts.system_prompt import SYSTEM_PROMPT
from retrieval.vector_store import RetrievedChunk

PROMPT_VERSION = "qa-v3"
COMPARE_PROMPT_VERSION = "compare-v1"


def _pages(meta: dict) -> str:
    start, end = meta.get("page_start") or 0, meta.get("page_end") or 0
    if not start:
        return "n/a"
    return str(start) if start == end else f"{start}-{end}"


def format_passage(chunk: RetrievedChunk) -> str:
    meta = chunk.metadata
    return PASSAGE_TEMPLATE.format(
        chunk_id=chunk.chunk_id,
        title=meta.get("title", "unknown"),
        version=meta.get("version", "unknown"),
        status=meta.get("status", "unknown"),
        effective_date=meta.get("effective_date", "unknown"),
        section=meta.get("section") or "n/a",
        pages=_pages(meta),
        text=chunk.text,
    )


def format_version_notes(notes: list[str] | None) -> str:
    if not notes:
        return NO_VERSION_NOTES
    return VERSION_NOTES_TEMPLATE.format(notes="\n".join(f"- {n}" for n in notes))


def build_qa_messages(
    question: str,
    chunks: list[RetrievedChunk],
    version_notes: list[str] | None = None,
) -> list[BaseMessage]:
    passages = "\n\n".join(format_passage(c) for c in chunks)
    content = QA_PROMPT.format(
        question=question.strip(), passages=passages, version_notes=format_version_notes(version_notes)
    )
    return [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=content)]


def build_comparison_messages(
    topic: str,
    doc_a_label: str,
    chunks_a: list[RetrievedChunk],
    doc_b_label: str,
    chunks_b: list[RetrievedChunk],
    version_note: str | None = None,
) -> list[BaseMessage]:
    content = COMPARISON_PROMPT.format(
        topic=topic.strip(),
        doc_a_label=doc_a_label,
        doc_a_passages="\n\n".join(format_passage(c) for c in chunks_a) or NO_PASSAGES,
        doc_b_label=doc_b_label,
        doc_b_passages="\n\n".join(format_passage(c) for c in chunks_b) or NO_PASSAGES,
        version_note=format_version_notes([version_note] if version_note else None),
    )
    return [SystemMessage(content=COMPARISON_SYSTEM_PROMPT), HumanMessage(content=content)]

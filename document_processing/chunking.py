"""Section-aware chunking.

1. Walk the parsed blocks and group body text under its nearest heading, keeping the
   heading hierarchy as a section path ('Travel Policy > Section 4: Expense Claims').
2. Split each section independently with RecursiveCharacterTextSplitter, so a chunk never
   spans two sections and every chunk can be cited by section.
3. Map each chunk's character offsets back to pages to get page_start / page_end.
"""
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from document_processing.models import Chunk, ParsedDocument

_PARAGRAPH_SEP = "\n\n"
_PATH_DEPTH = 2  # keep the two nearest headings; deeper paths pick up cover-page noise
_SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " ", ""]


@dataclass
class Section:
    heading: str | None
    path: list[str]
    paragraphs: list[tuple[str, int | None, bool]] = field(default_factory=list)  # (text, page, continues)


def build_sections(parsed: ParsedDocument) -> list[Section]:
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []  # (level, heading text)
    current = Section(heading=None, path=[])

    for block in parsed.blocks:
        if block.is_heading:
            if current.paragraphs:
                sections.append(current)
            while stack and stack[-1][0] >= block.heading_level:
                stack.pop()
            stack.append((block.heading_level, block.text))
            current = Section(heading=block.text, path=[h for _, h in stack][-_PATH_DEPTH:])
        else:
            continues = block.continues and bool(current.paragraphs)
            current.paragraphs.append((block.text, block.page, continues))

    if current.paragraphs:
        sections.append(current)
    return sections


def _page_at(offset: int, starts: list[int], pages: list[int | None]) -> int | None:
    return pages[max(bisect_right(starts, offset) - 1, 0)]


def chunk_document(
    parsed: ParsedDocument,
    doc_id: str,
    doc_metadata: dict[str, Any],
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[Chunk]:
    """Split a parsed document into citation-ready chunks carrying full document metadata."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=_SEPARATORS,
        keep_separator="end",
        add_start_index=True,
        strip_whitespace=True,
    )
    metadata = {**doc_metadata, "doc_id": doc_id, "filename": parsed.filename, "file_type": parsed.file_type}

    chunks: list[Chunk] = []
    for section in build_sections(parsed):
        starts: list[int] = []
        pages: list[int | None] = []
        parts: list[str] = []
        offset = 0
        for text, page, continues in section.paragraphs:
            if parts:
                sep = " " if continues else _PARAGRAPH_SEP
                parts.append(sep)
                offset += len(sep)
            starts.append(offset)
            pages.append(page)
            parts.append(text)
            offset += len(text)
        section_text = "".join(parts)

        for piece in splitter.create_documents([section_text]):
            start = piece.metadata["start_index"]
            end = start + max(len(piece.page_content) - 1, 0)
            index = len(chunks)
            chunks.append(Chunk(
                chunk_id=f"{doc_id}:{index:04d}",
                doc_id=doc_id,
                chunk_index=index,
                text=piece.page_content,
                section=section.heading,
                section_path=" > ".join(section.path),
                page_start=_page_at(start, starts, pages),
                page_end=_page_at(end, starts, pages),
                doc_metadata=metadata,
            ))
    return chunks

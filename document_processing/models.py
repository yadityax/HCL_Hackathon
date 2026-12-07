"""Data structures shared by the parsers, metadata extractor and chunker."""
from dataclasses import dataclass, field
from typing import Any


class EmptyDocumentError(ValueError):
    """Raised when a file has no extractable text (e.g. a scanned PDF without OCR)."""


class UnsupportedFileTypeError(ValueError):
    """Raised for file extensions the ingestion pipeline does not handle."""


@dataclass
class TextBlock:
    """One paragraph or heading, in reading order.

    heading_level is None for body text; smaller numbers are higher-level headings.
    page is 1-based, or None when the format has no pages (DOCX, TXT without form feeds).
    continues=True means the paragraph was split by a page break and should be re-joined
    with a space (not a paragraph break) when building chunk text.
    """

    text: str
    page: int | None = None
    heading_level: int | None = None
    continues: bool = False  # body text continuing the previous block across a page break

    @property
    def is_heading(self) -> bool:
        return self.heading_level is not None


@dataclass
class ParsedDocument:
    filename: str
    file_type: str
    blocks: list[TextBlock]
    page_count: int = 0
    title_hint: str | None = None  # from PDF/DOCX properties, if present
    header_text: str = ""          # first page / first paragraphs, used for metadata extraction

    @property
    def full_text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    chunk_index: int
    text: str
    section: str | None
    section_path: str
    page_start: int | None
    page_end: int | None
    doc_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def citation_label(self) -> str:
        """Human-readable reference, e.g. 'Travel and Expense Policy v2.0, Section 4: ..., p. 1'."""
        title = self.doc_metadata.get("title", "Unknown document")
        version = self.doc_metadata.get("version", "unknown")
        parts = [f"{title} v{version}" if version != "unknown" else f"{title} (version unknown)"]
        if self.section:
            parts.append(self.section)
        if self.page_start:
            pages = (f"p. {self.page_start}" if self.page_start == self.page_end
                     else f"pp. {self.page_start}-{self.page_end}")
            parts.append(pages)
        return ", ".join(parts)

    @property
    def embedding_text(self) -> str:
        """Text sent to the embedding model: document/section context + chunk body."""
        title = self.doc_metadata.get("title", "")
        context = " > ".join(p for p in (title, self.section_path) if p)
        return f"{context}\n{self.text}" if context else self.text

    def to_metadata(self) -> dict[str, str | int | float | bool]:
        """Flat metadata for the vector store (Chroma rejects None and nested values)."""
        meta = {
            k: v for k, v in self.doc_metadata.items()
            if isinstance(v, (str, int, float, bool))
        }
        meta.update(
            chunk_id=self.chunk_id,
            doc_id=self.doc_id,
            chunk_index=self.chunk_index,
            section=self.section or "",
            section_path=self.section_path,
            page_start=self.page_start or 0,   # 0 = no page information
            page_end=self.page_end or 0,
            citation_label=self.citation_label,
        )
        return meta

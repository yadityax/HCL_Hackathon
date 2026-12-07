"""PDF parsing with PyMuPDF: text, page numbers and font-based heading detection.

Heading rules (tuned on the sample policies and the DOL / IRS public PDFs):
- a line whose font is clearly larger than the body font is a heading,
- a bold line standing alone in its block, short and without sentence punctuation, is a heading,
- bullets, page numbers, metadata lines ('Version: 2.0') and running headers/footers are not.
"""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from document_processing.models import EmptyDocumentError, ParsedDocument, TextBlock
from document_processing.text_cleaner import (
    METADATA_LINE,
    find_repeated_lines,
    heading_level_from_text,
    is_bullet,
    is_page_number,
    join_wrapped_lines,
    normalize_text,
    repeated_line_key,
)

_SIZE_DELTA = 1.5        # pt above body size to count as a heading font
_TOC_TITLES = {"contents", "table of contents"}
_SENTENCE_END = (".", "!", "?", ":", ";")
_MAX_HEADING_CHARS = 150
_MAX_SIZE_LEVELS = 4


@dataclass
class _Line:
    page: int
    block: int
    text: str
    size: float
    bold: bool


def _extract_lines(doc: pymupdf.Document) -> list[_Line]:
    lines: list[_Line] = []
    for page_index, page in enumerate(doc):
        for block_no, block in enumerate(page.get_text("dict")["blocks"]):
            if block.get("type") != 0:  # skip images
                continue
            for line in block["lines"]:
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                text = normalize_text("".join(s["text"] for s in line["spans"]))
                if not text:
                    continue
                lines.append(_Line(
                    page=page_index + 1,
                    block=block_no,
                    text=text,
                    size=round(max(s["size"] for s in spans) * 2) / 2,
                    bold=all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans),
                ))
    return lines


def _body_font_size(lines: list[_Line]) -> float:
    weights: Counter[float] = Counter()
    for ln in lines:
        weights[ln.size] += len(ln.text)
    return weights.most_common(1)[0][0]


def _could_be_heading(text: str) -> bool:
    return (
        len(text) <= _MAX_HEADING_CHARS
        and any(c.isalpha() for c in text)
        and not is_bullet(text)
        and not METADATA_LINE.match(text)
        and not text.endswith((",", ";"))
    )


def parse_pdf(path: Path | str) -> ParsedDocument:
    path = Path(path)
    with pymupdf.open(path) as doc:
        page_count = doc.page_count
        title_hint = (doc.metadata or {}).get("title") or None
        lines = _extract_lines(doc)

    if sum(len(ln.text) for ln in lines) < 20:
        raise EmptyDocumentError(f"{path.name}: no extractable text (scanned PDF? OCR is not supported)")

    pages: list[list[str]] = [[] for _ in range(page_count)]
    for ln in lines:
        pages[ln.page - 1].append(ln.text)
    repeated = find_repeated_lines(pages)
    # table-of-contents pages repeat every heading and pollute retrieval
    toc_pages = {i + 1 for i, page_lines in enumerate(pages)
                 if any(ln.lower() in _TOC_TITLES for ln in page_lines)}

    body_size = _body_font_size(lines)
    heading_sizes = sorted({ln.size for ln in lines if ln.size >= body_size + _SIZE_DELTA}, reverse=True)
    size_level = {s: min(i + 1, _MAX_SIZE_LEVELS) for i, s in enumerate(heading_sizes)}
    bold_level = min(len(heading_sizes), _MAX_SIZE_LEVELS) + 1

    lines_per_block = Counter((ln.page, ln.block) for ln in lines)

    def heading_level(ln: _Line) -> int | None:
        if not _could_be_heading(ln.text):
            return None
        if ln.size in size_level:
            return size_level[ln.size]
        if ln.bold:
            standalone = lines_per_block[(ln.page, ln.block)] == 1
            if heading_level_from_text(ln.text) or (
                standalone and len(ln.text) <= 80 and not ln.text.endswith((".", ":", "?"))
            ):
                return bold_level
        return None

    blocks: list[TextBlock] = []
    buffer: list[str] = []
    buffer_page = 1

    def flush() -> None:
        nonlocal buffer
        if buffer:
            prev = blocks[-1] if blocks else None
            continues = bool(
                prev
                and not prev.is_heading
                and prev.page == buffer_page - 1  # i.e. first block on this page
                and not prev.text.endswith(_SENTENCE_END)
            )
            blocks.append(TextBlock(text=join_wrapped_lines(buffer), page=buffer_page, continues=continues))
            buffer = []

    prev_key = None
    last_heading_key = None
    for ln in lines:
        if ln.page in toc_pages or is_page_number(ln.text) or repeated_line_key(ln.text) in repeated:
            continue
        key = (ln.page, ln.block)
        if key != prev_key:
            flush()
            prev_key = key
        level = heading_level(ln)
        if level is not None:
            flush()
            last = blocks[-1] if blocks else None
            # merge a heading that wraps onto several lines of the same block
            if last and last.heading_level == level and last_heading_key == key:
                last.text = f"{last.text} {ln.text}"
            else:
                blocks.append(TextBlock(text=ln.text, page=ln.page, heading_level=level))
                last_heading_key = key
            continue
        if not buffer:
            buffer_page = ln.page
        buffer.append(ln.text)
    flush()

    header_text = "\n".join(pages[0]) if pages else ""
    return ParsedDocument(
        filename=path.name,
        file_type="pdf",
        blocks=blocks,
        page_count=page_count,
        title_hint=normalize_text(title_hint) if title_hint else None,
        header_text=header_text,
    )

"""DOCX parsing with python-docx: paragraphs and tables in document order.

Headings come from paragraph styles ('Title', 'Heading 1'...). Documents written without
heading styles fall back to wording-based detection ('Section 4: ...').
DOCX has no fixed pages, so page is always None and citations use the section instead.
"""
import re
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from document_processing.models import EmptyDocumentError, ParsedDocument, TextBlock
from document_processing.text_cleaner import heading_level_from_text, normalize_text

_HEADING_STYLE = re.compile(r"^heading\s*(\d+)$", re.IGNORECASE)
_HEADER_PARAGRAPHS = 40


def _style_heading_level(paragraph: Paragraph) -> int | None:
    name = (paragraph.style.name if paragraph.style is not None else "") or ""
    if name.lower() == "title":
        return 0
    m = _HEADING_STYLE.match(name.strip())
    return int(m.group(1)) if m else None


def _table_text(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            text = normalize_text(cell.text)
            if text and (not cells or cells[-1] != text):  # merged cells repeat their text
                cells.append(text)
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def parse_docx(path: Path | str) -> ParsedDocument:
    path = Path(path)
    document = Document(str(path))

    blocks: list[TextBlock] = []
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            text = normalize_text(item.text)
            if not text:
                continue
            level = _style_heading_level(item)
            if level is None and len(text) <= 120:
                level = heading_level_from_text(text)
            blocks.append(TextBlock(text=text, heading_level=level))
        elif isinstance(item, Table):
            text = _table_text(item)
            if text:
                blocks.append(TextBlock(text=text))

    if sum(len(b.text) for b in blocks) < 20:
        raise EmptyDocumentError(f"{path.name}: no extractable text")

    title_hint = normalize_text(document.core_properties.title or "") or None
    header_text = "\n".join(b.text for b in blocks[:_HEADER_PARAGRAPHS])
    return ParsedDocument(
        filename=path.name,
        file_type="docx",
        blocks=blocks,
        page_count=0,
        title_hint=title_hint,
        header_text=header_text,
    )

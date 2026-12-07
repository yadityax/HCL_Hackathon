"""Plain-text parsing.

- Blank lines separate paragraphs; heading-like lines ('Section 4: ...', ALL CAPS) start sections.
- Lines inside a paragraph are kept on separate lines, because policy text files usually put
  one clause per line.
- Form feeds (\\f) are treated as page breaks, so exported text can still carry page numbers.
"""
from pathlib import Path

from document_processing.models import EmptyDocumentError, ParsedDocument, TextBlock
from document_processing.text_cleaner import heading_level_from_text, normalize_text

_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")
_HEADER_LINES = 40


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in _ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_txt(path: Path | str) -> ParsedDocument:
    path = Path(path)
    raw = _read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    raw_pages = raw.split("\f")
    has_pages = len(raw_pages) > 1

    blocks: list[TextBlock] = []
    for page_no, page_text in enumerate(raw_pages, start=1):
        page = page_no if has_pages else None
        paragraph: list[str] = []

        def flush() -> None:
            if paragraph:
                blocks.append(TextBlock(text="\n".join(paragraph), page=page))
                paragraph.clear()

        for raw_line in page_text.split("\n"):
            line = normalize_text(raw_line)
            if not line:
                flush()
                continue
            level = heading_level_from_text(line)
            if level is not None:
                flush()
                blocks.append(TextBlock(text=line, page=page, heading_level=level))
            else:
                paragraph.append(line)
        flush()

    if sum(len(b.text) for b in blocks) < 20:
        raise EmptyDocumentError(f"{path.name}: no extractable text")

    header_lines = normalize_text(raw).split("\n")[:_HEADER_LINES]
    return ParsedDocument(
        filename=path.name,
        file_type="txt",
        blocks=blocks,
        page_count=len(raw_pages) if has_pages else 0,
        title_hint=None,
        header_text="\n".join(header_lines),
    )

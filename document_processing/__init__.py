"""Document processing: parse PDF/DOCX/TXT, extract metadata, clean and chunk text."""
from pathlib import Path

from document_processing.docx_parser import parse_docx
from document_processing.models import ParsedDocument, UnsupportedFileTypeError
from document_processing.pdf_parser import parse_pdf
from document_processing.txt_parser import parse_txt

PARSERS = {".pdf": parse_pdf, ".docx": parse_docx, ".txt": parse_txt}


def parse_file(path: Path | str) -> ParsedDocument:
    """Dispatch to the right parser by file extension."""
    suffix = Path(path).suffix.lower()
    parser = PARSERS.get(suffix)
    if parser is None:
        raise UnsupportedFileTypeError(f"Unsupported file type '{suffix}'. Supported: {', '.join(PARSERS)}")
    return parser(path)

"""Text normalisation and line-level heuristics shared by all parsers.

Normalisation matters beyond looks: BM25 matching and the exact-quote grounding check
both compare strings, so ligatures (ﬁ, ﬀ), curly quotes and soft hyphens must be
folded to plain ASCII-equivalent forms before indexing.
"""
import re
import unicodedata
from collections import Counter

_CHAR_MAP = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"',
    "–": "-", "—": "-", "−": "-",
    " ": " ", " ": " ", " ": " ",
    "­": "",  # soft hyphen
    "​": "",  # zero-width space
    "﻿": "",  # BOM
})
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE = re.compile(r"[ \t]+")

_PAGE_NUMBER = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.IGNORECASE)
_BULLET_START = re.compile(r"^[•●▪‣⁃*\-–•]\s*")

# "Section 4: ...", "CHAPTER 2 - ...", "Part III", "Article 7 ..."
_NAMED_HEADING = re.compile(
    r"^(section|chapter|part|article|annex|appendix|schedule)\s+([0-9]+|[IVXLC]+|[A-Z])\b",
    re.IGNORECASE,
)
# "4. Expense Claims", "4.2 Receipts" (short, no sentence-ending period)
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+[A-Z][^.!?]{1,80}$")

# Lines like "Version: 2.0" or "Effective Date: ..." are document metadata, never headings.
METADATA_LINE = re.compile(
    r"^\s*(version|effective\s*date|status|policy\s*owner|owner|supersedes|classification|"
    r"document\s*id|approved\s*by|review\s*date|last\s*updated)\s*[:\-]",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    """Unicode-normalise one line or paragraph and collapse whitespace (newlines kept)."""
    text = unicodedata.normalize("NFKC", text).translate(_CHAR_MAP)
    text = _CONTROL_CHARS.sub("", text)
    lines = [_MULTI_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def join_wrapped_lines(lines: list[str]) -> str:
    """Join visually wrapped lines into one paragraph, repairing end-of-line hyphenation."""
    out = ""
    for line in (ln.strip() for ln in lines):
        if not line:
            continue
        if not out:
            out = line
        elif out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        else:
            out = f"{out} {line}"
    return out


def is_page_number(line: str) -> bool:
    return bool(_PAGE_NUMBER.match(line.strip()))


def is_bullet(line: str) -> bool:
    return bool(_BULLET_START.match(line.strip()))


def heading_level_from_text(line: str) -> int | None:
    """Detect headings from wording alone (used for TXT and as a DOCX/PDF fallback).

    Returns a level (1 = top) or None if the line does not look like a heading.
    """
    line = line.strip()
    if not line or len(line) > 120 or METADATA_LINE.match(line):
        return None
    if _NAMED_HEADING.match(line) and not line.endswith((".", ",", ";")):
        return 1
    m = _NUMBERED_HEADING.match(line)
    if m:
        return m.group(1).count(".") + 1
    letters = [c for c in line if c.isalpha()]
    if len(letters) >= 4 and all(c.isupper() for c in letters) and len(line) <= 80:
        return 1
    return None


def find_repeated_lines(pages: list[list[str]], min_ratio: float = 0.4, min_pages: int = 3) -> set[str]:
    """Find running headers/footers: short lines that recur on many pages.

    Digits are masked so 'Page 3 of 10' and 'Page 4 of 10' count as the same line.
    Returns the set of masked keys; check membership with `repeated_line_key`.
    """
    if len(pages) < min_pages:
        return set()
    counts: Counter[str] = Counter()
    for lines in pages:
        counts.update({repeated_line_key(ln) for ln in lines if 0 < len(ln) <= 100})
    threshold = max(min_pages, int(len(pages) * min_ratio))
    return {key for key, n in counts.items() if n >= threshold}


def repeated_line_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())

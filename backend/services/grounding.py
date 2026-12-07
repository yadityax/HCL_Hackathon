"""Exact-quote grounding check (FR-03, "every claim traceable to an actual passage").

A citation's quote must appear in the cited passage after normalisation (Unicode, quotes,
case, whitespace). Quotes split with "..." are checked piece by piece, in order. A small
tolerance (>= 90% of the quote matching contiguously) absorbs trivial differences such as
a dropped trailing period, but not paraphrases.
"""
import re
from difflib import SequenceMatcher

from document_processing.text_cleaner import normalize_text

_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")
_EDGE_CHARS = " \"'.,;:"
MIN_FUZZY_RATIO = 0.9


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(text).lower()).strip()


def _fragment_found(fragment: str, text: str, start: int) -> int:
    """Return the end offset of fragment in text (searching from start), or -1."""
    idx = text.find(fragment, start)
    if idx >= 0:
        return idx + len(fragment)
    if len(fragment) < 20:
        return -1
    match = SequenceMatcher(None, fragment, text[start:], autojunk=False).find_longest_match(
        0, len(fragment), 0, len(text) - start
    )
    if match.size >= MIN_FUZZY_RATIO * len(fragment):
        return start + match.b + match.size
    return -1


def verify_quote(quote: str, passage: str) -> bool:
    text = _norm(passage)
    fragments = [f.strip(_EDGE_CHARS) for f in _ELLIPSIS.split(_norm(quote))]
    fragments = [f for f in fragments if f]
    if not fragments:
        return False
    position = 0
    for fragment in fragments:
        position = _fragment_found(fragment, text, position)
        if position < 0:
            return False
    return True

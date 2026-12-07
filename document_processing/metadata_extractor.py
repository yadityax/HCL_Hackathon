"""Extract version metadata from document text and merge it with upload-form values.

Precedence per field: upload form > document text > filename > 'unknown'.
Disagreements between the form and the document are returned as warnings rather than
silently resolved (FR-04). For access level the most restrictive value always wins (FR-07).
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from document_processing.models import ParsedDocument

UNKNOWN = "unknown"

_VERSION_LINE = re.compile(
    r"^\s*version\s*(?:no\.?|number)?\s*[:\-]\s*v?(\d+(?:\.\d+)*)", re.IGNORECASE | re.MULTILINE
)
_VERSION_INLINE = re.compile(r"\b(?:version|ver\.?|v)\s?(\d+\.\d+(?:\.\d+)*)\b", re.IGNORECASE)
_VERSION_FILENAME = re.compile(r"(?:^|[_\-\s])v(?:er(?:sion)?)?[_\-]?(\d+(?:[._]\d+)*)", re.IGNORECASE)
_SUPERSEDES = re.compile(
    r"supersedes\s*[:\-]?\s*(?:version\s*)?v?(\d+(?:\.\d+)*)", re.IGNORECASE
)
_EFFECTIVE = re.compile(r"effective\s*(?:date|from|on)?\s*[:\-]?\s*(.{6,40})", re.IGNORECASE)
_DATE_SHAPES = re.compile(
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+\d{4}"
    r"|[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
)
_DATE_FORMATS = (
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
    "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y",
)
_STATUS = re.compile(r"^\s*status\s*[:\-]\s*([A-Za-z]+)", re.IGNORECASE | re.MULTILINE)
_STATUS_MAP = {
    "approved": "approved", "active": "approved", "current": "approved", "final": "approved",
    "superseded": "superseded", "obsolete": "superseded", "retired": "superseded", "archived": "superseded",
    "draft": "draft", "proposed": "draft",
}
_CLASSIFICATION = re.compile(
    r"^\s*(?:classification|access(?:\s*level)?|sensitivity)\s*[:\-]\s*(.+)$", re.IGNORECASE | re.MULTILINE
)
_RESTRICTED_WORDS = re.compile(r"\b(restricted|confidential|secret|internal only)\b", re.IGNORECASE)


@dataclass
class ExtractedMetadata:
    title: str | None = None
    version: str | None = None
    effective_date: str | None = None
    status: str | None = None
    access_level: str | None = None
    supersedes_version: str | None = None
    sources: dict[str, str] = field(default_factory=dict)  # field -> 'document' | 'filename' | 'properties'


def parse_date(text: str) -> str | None:
    """Return an ISO date (YYYY-MM-DD) for the first date found in text, else None."""
    m = _DATE_SHAPES.search(text)
    if not m:
        return None
    candidate = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", m.group(0)).replace(",", "")
    candidate = re.sub(r"\s+", " ", candidate).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _first_heading(parsed: ParsedDocument) -> str | None:
    for block in parsed.blocks[:10]:
        if block.is_heading and len(block.text) <= 120:
            return block.text
    return None


def extract_metadata(parsed: ParsedDocument) -> ExtractedMetadata:
    header = parsed.header_text
    meta = ExtractedMetadata()

    title = parsed.title_hint or _first_heading(parsed)
    if title:
        meta.title = title
        meta.sources["title"] = "properties" if parsed.title_hint else "document"

    version_lines = [ln for ln in header.split("\n") if "supersede" not in ln.lower()]
    m = _VERSION_LINE.search("\n".join(version_lines)) or _VERSION_INLINE.search("\n".join(version_lines))
    if m:
        meta.version, meta.sources["version"] = m.group(1), "document"
    else:
        m = _VERSION_FILENAME.search(Path(parsed.filename).stem)
        if m:
            meta.version, meta.sources["version"] = m.group(1).replace("_", "."), "filename"

    m = _SUPERSEDES.search(header)
    if m:
        meta.supersedes_version = m.group(1)

    for m in _EFFECTIVE.finditer(header):
        date = parse_date(m.group(1))
        if date:
            meta.effective_date, meta.sources["effective_date"] = date, "document"
            break

    m = _STATUS.search(header)
    if m and m.group(1).lower() in _STATUS_MAP:
        meta.status, meta.sources["status"] = _STATUS_MAP[m.group(1).lower()], "document"

    m = _CLASSIFICATION.search(header)
    if m:
        meta.access_level = "restricted" if _RESTRICTED_WORDS.search(m.group(1)) else "public"
        meta.sources["access_level"] = "document"

    return meta


def make_policy_family(title: str) -> str:
    """Stable slug shared by all versions of one policy, e.g. 'travel_and_expense_policy'."""
    text = re.sub(r"\b(v|ver|version)\s*\.?\s*\d+(\.\d+)*\b", " ", title, flags=re.IGNORECASE)
    text = re.sub(r"\(.*?\)", " ", text)
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "unknown_policy"


def _clean_title(filename: str) -> str:
    stem = _VERSION_FILENAME.sub("", Path(filename).stem)
    return re.sub(r"[_\-]+", " ", stem).strip().title() or filename


def merge_metadata(
    form: dict[str, str | None],
    extracted: ExtractedMetadata,
    filename: str,
) -> tuple[dict[str, str], list[str]]:
    """Combine upload-form metadata with extracted metadata.

    Returns (final_metadata, warnings). final_metadata always has: title, policy_family,
    version, effective_date, status, access_level.
    """
    form = {k: (v.strip() if isinstance(v, str) else v) for k, v in form.items()}
    # an explicit 'unknown' in the form means "not provided", so document values can fill it
    form = {k: v for k, v in form.items() if v and str(v).lower() != UNKNOWN}
    warnings: list[str] = []

    def pick(name: str, default: str = UNKNOWN, warn_on_conflict: bool = True) -> str:
        form_value = form.get(name)
        doc_value = getattr(extracted, name)
        if warn_on_conflict and form_value and doc_value and str(form_value).lower() != str(doc_value).lower():
            warnings.append(
                f"{name}: form says '{form_value}' but the document says '{doc_value}'; using the form value."
            )
        return form_value or doc_value or default

    # a different title in the form is a deliberate rename, not a version conflict
    title = pick("title", default=_clean_title(filename), warn_on_conflict=False)
    version = pick("version")
    effective_date = pick("effective_date")
    if effective_date != UNKNOWN and form.get("effective_date"):
        effective_date = parse_date(effective_date) or effective_date
    status = pick("status")

    # access level: most restrictive wins, never silently downgraded
    form_access = form.get("access_level")
    doc_access = extracted.access_level
    if "restricted" in (form_access, doc_access):
        access_level = "restricted"
        if form_access == "public" and doc_access == "restricted":
            warnings.append("access_level: form says 'public' but the document is marked restricted; using 'restricted'.")
    else:
        access_level = form_access or doc_access or "public"

    for name, value in (("version", version), ("effective_date", effective_date), ("status", status)):
        if value == UNKNOWN:
            warnings.append(f"{name} is unknown: not provided in the form or found in the document.")

    final = {
        "title": title,
        "policy_family": form.get("policy_family") or make_policy_family(title),
        "version": version,
        "effective_date": effective_date,
        "status": status,
        "access_level": access_level,
    }
    if extracted.supersedes_version:
        final["supersedes_version"] = extracted.supersedes_version
    return final, warnings

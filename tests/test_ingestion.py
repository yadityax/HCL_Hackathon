from pathlib import Path

import pytest

from document_processing import parse_file
from document_processing.chunking import chunk_document
from document_processing.metadata_extractor import (
    extract_metadata,
    make_policy_family,
    merge_metadata,
    parse_date,
)
from document_processing.models import EmptyDocumentError, UnsupportedFileTypeError
from document_processing.text_cleaner import (
    find_repeated_lines,
    heading_level_from_text,
    join_wrapped_lines,
    normalize_text,
    repeated_line_key,
)

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "sample_policies"
SYN = SAMPLES / "synthetic"
PUB = SAMPLES / "public"


def chunks_for(path: Path, form: dict | None = None):
    parsed = parse_file(path)
    meta, _ = merge_metadata(form or {}, extract_metadata(parsed), parsed.filename)
    return chunk_document(parsed, "doc1", meta, chunk_size=800, chunk_overlap=120)


# ---------- text cleaning ----------

def test_normalize_text_folds_ligatures_quotes_and_soft_hyphens():
    assert normalize_text("Eﬀective “policy” de­fined—now") == 'Effective "policy" defined-now'
    assert normalize_text("a   b\t c\n\n  d ") == "a b c\n\nd"


def test_join_wrapped_lines_repairs_hyphenation():
    assert join_wrapped_lines(["reim-", "bursement is", "allowed"]) == "reimbursement is allowed"
    assert join_wrapped_lines(["Pre-", "Approval"]) == "Pre- Approval"


@pytest.mark.parametrize("line, expected", [
    ("Section 4: Expense Claim Submission", 1),
    ("CHAPTER 2 - WHEN AN EMPLOYEE NEEDS FMLA LEAVE", 1),
    ("4. Expense Claims", 1),
    ("4.2 Receipts and Evidence", 2),
    ("LEAVE POLICY", 1),
    ("4.1 Claims must be submitted within 15 days of trip completion.", None),
    ("Version: 2.0", None),
    ("Effective Date: 01 January 2025", None),
    ("Employees must book through the portal", None),
])
def test_heading_level_from_text(line, expected):
    assert heading_level_from_text(line) == expected


def test_find_repeated_lines_masks_page_numbers():
    pages = [["Guide header", f"Page {i} of 4", f"body text {i * 7}"] for i in range(1, 5)]
    repeated = find_repeated_lines(pages)
    assert repeated_line_key("Guide header") in repeated
    assert repeated_line_key("Page 9 of 4") in repeated


@pytest.mark.parametrize("text, expected", [
    ("Effective Date: 01 January 2025", "2025-01-01"),
    ("15th March 2024", "2024-03-15"),
    ("March 15, 2024", "2024-03-15"),
    ("2024-07-01", "2024-07-01"),
    ("01/04/2023", "2023-04-01"),
    ("no date here", None),
])
def test_parse_date(text, expected):
    assert parse_date(text) == expected


# ---------- parsing + metadata on the sample policies ----------

@pytest.mark.parametrize("filename, version, effective_date, status, access", [
    ("travel_expense_policy_v1.pdf", "1.0", "2023-04-01", "superseded", None),
    ("travel_expense_policy_v2.docx", "2.0", "2025-01-01", "approved", None),
    ("leave_policy_v3.1.txt", "3.1", "2024-07-01", "approved", None),
    ("disciplinary_investigation_sop.pdf", "1.2", "2024-03-15", "approved", "restricted"),
    ("remote_work_guidelines.docx", None, None, None, None),
])
def test_extract_metadata_from_synthetic_docs(filename, version, effective_date, status, access):
    meta = extract_metadata(parse_file(SYN / filename))
    assert meta.version == version
    assert meta.effective_date == effective_date
    assert meta.status == status
    assert meta.access_level == access


def test_supersedes_is_detected_and_not_mistaken_for_version():
    meta = extract_metadata(parse_file(SYN / "travel_expense_policy_v2.docx"))
    assert meta.version == "2.0"
    assert meta.supersedes_version == "1.0"


def test_versions_of_one_policy_share_a_family():
    v1 = extract_metadata(parse_file(SYN / "travel_expense_policy_v1.pdf"))
    v2 = extract_metadata(parse_file(SYN / "travel_expense_policy_v2.docx"))
    assert make_policy_family(v1.title) == make_policy_family(v2.title)
    assert make_policy_family("Leave Policy v3.1") == make_policy_family("Leave Policy (v2)") == "leave_policy"


def test_merge_metadata_form_wins_and_conflicts_are_warned():
    extracted = extract_metadata(parse_file(SYN / "travel_expense_policy_v2.docx"))
    final, warnings = merge_metadata({"version": "2.1", "policy_family": "travel_expense"}, extracted, "x.docx")
    assert final["version"] == "2.1"
    assert final["policy_family"] == "travel_expense"
    assert any("version" in w for w in warnings)


def test_merge_metadata_never_downgrades_restricted_documents():
    extracted = extract_metadata(parse_file(SYN / "disciplinary_investigation_sop.pdf"))
    final, warnings = merge_metadata({"access_level": "public"}, extracted, "sop.pdf")
    assert final["access_level"] == "restricted"
    assert any("restricted" in w for w in warnings)


def test_merge_metadata_flags_unknown_fields():
    extracted = extract_metadata(parse_file(SYN / "remote_work_guidelines.docx"))
    final, warnings = merge_metadata({}, extracted, "remote_work_guidelines.docx")
    assert (final["version"], final["effective_date"], final["status"]) == ("unknown",) * 3
    assert len(warnings) == 3


def test_parse_file_rejects_unsupported_and_empty_files(tmp_path):
    with pytest.raises(UnsupportedFileTypeError):
        parse_file(tmp_path / "policy.xlsx")
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n\n")
    with pytest.raises(EmptyDocumentError):
        parse_file(empty)


def test_txt_form_feed_creates_pages(tmp_path):
    f = tmp_path / "p.txt"
    f.write_text("Section 1: Intro\nFirst page clause text.\fSection 2: More\nSecond page clause text.")
    chunks = chunks_for(f)
    assert [(c.section, c.page_start) for c in chunks] == [("Section 1: Intro", 1), ("Section 2: More", 2)]


# ---------- chunking ----------

def test_chunk_keeps_section_and_page_for_citation():
    chunks = chunks_for(SYN / "travel_expense_policy_v1.pdf")
    claim = next(c for c in chunks if "30 days" in c.text)
    assert claim.section == "Section 4: Expense Claim Submission"
    assert (claim.page_start, claim.page_end) == (1, 2)
    # the clause split by the page break is re-joined, so exact-quote checks still work
    assert "every expense above INR 500" in claim.text
    assert claim.citation_label.endswith("Section 4: Expense Claim Submission, pp. 1-2")


def test_docx_chunks_cite_by_section_without_pages():
    chunks = chunks_for(SYN / "travel_expense_policy_v2.docx")
    claim = next(c for c in chunks if "15 days" in c.text)
    assert claim.section == "Section 4: Expense Claim Submission"
    assert claim.page_start is None
    assert claim.doc_metadata["version"] == "2.0"


def test_chunks_respect_size_and_have_unique_ids():
    chunks = chunks_for(PUB / "dol_fmla_employer_guide.pdf")
    assert len(chunks) > 100
    assert all(len(c.text) <= 800 for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_table_of_contents_is_not_indexed():
    chunks = chunks_for(PUB / "dol_fmla_employer_guide.pdf")
    assert not any(c.section and c.section.upper() == "CONTENTS" for c in chunks)
    eligibility = next(c for c in chunks if "1,250 hours" in c.text)
    assert eligibility.section == "Employee Eligibility"


def test_chunk_metadata_is_flat_and_vector_store_safe():
    for chunk in chunks_for(SYN / "travel_expense_policy_v2.docx"):
        meta = chunk.to_metadata()
        assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())
        for key in ("doc_id", "chunk_id", "title", "version", "status", "access_level",
                    "policy_family", "section", "page_start", "citation_label"):
            assert key in meta

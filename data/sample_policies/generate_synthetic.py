"""Regenerate the synthetic policy documents (fictional company: Nimbus Retail Pvt Ltd).

Run from project root:  python data/sample_policies/generate_synthetic.py
"""
import json
from pathlib import Path

import pymupdf
from docx import Document

OUT = Path(__file__).resolve().parent
SYN = OUT / "synthetic"
SYN.mkdir(parents=True, exist_ok=True)

DISCLAIMER = "SYNTHETIC DOCUMENT - created for the HCLTech hackathon. Nimbus Retail Pvt Ltd is a fictional company."

# Each doc: title, header lines, list of (section heading, [clauses])
TRAVEL_V1 = {
    "title": "Nimbus Retail - Travel and Expense Policy",
    "header": ["Version: 1.0", "Effective Date: 01 April 2023", "Status: Superseded by Version 2.0",
               "Policy Owner: Finance Department"],
    "sections": [
        ("Section 1: Purpose", [
            "1.1 This policy defines the rules for business travel and the reimbursement of travel-related expenses incurred by employees of Nimbus Retail Pvt Ltd.",
        ]),
        ("Section 2: Scope", [
            "2.1 This policy applies to all permanent and contract employees who travel on company business within India or abroad.",
        ]),
        ("Section 3: Travel Booking", [
            "3.1 All air and rail tickets must be booked through the company travel desk.",
            "3.2 Employees below Grade M3 must travel in economy class on all flights.",
            "3.3 Hotel bookings must be made at least 5 days before the travel date where possible.",
        ]),
        ("Section 4: Expense Claim Submission", [
            "4.1 Claims must be submitted within 30 days of trip completion.",
            "4.2 Claims must include original receipts for every expense above INR 500.",
            "4.3 Claims submitted after the deadline will be reimbursed only with written approval from the Finance Controller.",
        ]),
        ("Section 5: Per Diem Allowance", [
            "5.1 The daily allowance for domestic travel is INR 2,000 per day.",
            "5.2 The daily allowance for international travel is USD 60 per day.",
        ]),
        ("Section 6: Approvals", [
            "6.1 Any single trip with an estimated cost above INR 50,000 requires prior approval from the reporting manager.",
        ]),
        ("Section 7: Non-Reimbursable Expenses", [
            "7.1 Alcohol, personal entertainment, traffic fines and laundry for trips shorter than 3 days are not reimbursable.",
        ]),
    ],
}

TRAVEL_V2 = {
    "title": "Nimbus Retail - Travel and Expense Policy",
    "header": ["Version: 2.0", "Effective Date: 01 January 2025", "Status: Approved",
               "Supersedes: Version 1.0 (01 April 2023)", "Policy Owner: Finance Department"],
    "sections": [
        ("Section 1: Purpose", [
            "1.1 This policy defines the rules for business travel and the reimbursement of travel-related expenses incurred by employees of Nimbus Retail Pvt Ltd.",
        ]),
        ("Section 2: Scope", [
            "2.1 This policy applies to all permanent and contract employees who travel on company business within India or abroad.",
            "2.2 Interns may travel only with written approval from their department head.",
        ]),
        ("Section 3: Travel Booking", [
            "3.1 All air and rail tickets must be booked through the company travel portal.",
            "3.2 Employees below Grade M3 must travel in economy class on all flights. Employees in Grade M3 and above may book premium economy for flights longer than 6 hours.",
            "3.3 Hotel bookings must be made at least 7 days before the travel date where possible.",
        ]),
        ("Section 4: Expense Claim Submission", [
            "4.1 Claims must be submitted within 15 days of trip completion.",
            "4.2 Claims must include digital copies of receipts for every expense above INR 300.",
            "4.3 Claims submitted after the deadline will not be reimbursed unless an exception is granted under Section 8.",
        ]),
        ("Section 5: Per Diem Allowance", [
            "5.1 The daily allowance for domestic travel is INR 2,500 per day.",
            "5.2 The daily allowance for international travel is USD 75 per day.",
        ]),
        ("Section 6: Approvals", [
            "6.1 Any single trip with an estimated cost above INR 25,000 requires prior approval from the department head.",
            "6.2 All international travel requires approval from the Chief Financial Officer.",
        ]),
        ("Section 7: Non-Reimbursable Expenses", [
            "7.1 Alcohol, personal entertainment, traffic fines and laundry for trips shorter than 3 days are not reimbursable.",
            "7.2 Home internet and mobile data charges are not reimbursable under this policy.",
        ]),
        ("Section 8: Exceptions", [
            "8.1 Exceptions to this policy are handled under the separate Travel Exception Procedure maintained by the Finance Department.",
            "8.2 Employees requesting an exception must submit a written justification to their department head.",
        ]),
    ],
}

LEAVE = {
    "title": "Nimbus Retail - Leave Policy",
    "header": ["Version: 3.1", "Effective Date: 01 July 2024", "Status: Approved", "Policy Owner: Human Resources"],
    "sections": [
        ("Section 1: Purpose", [
            "1.1 This policy sets out the types of leave available to employees and the process for requesting leave.",
        ]),
        ("Section 2: Annual Leave", [
            "2.1 Full-time employees are entitled to 18 days of paid annual leave per calendar year.",
            "2.2 Annual leave accrues at 1.5 days per completed month of service.",
            "2.3 A maximum of 10 unused annual leave days may be carried forward to the next calendar year.",
        ]),
        ("Section 3: Sick Leave", [
            "3.1 Employees are entitled to 12 days of paid sick leave per calendar year.",
            "3.2 A medical certificate is required for sick leave longer than 2 consecutive days.",
            "3.3 Unused sick leave cannot be carried forward or encashed.",
        ]),
        ("Section 4: Parental Leave", [
            "4.1 Birthing parents are entitled to 26 weeks of paid maternity leave.",
            "4.2 Non-birthing parents are entitled to 10 working days of paid paternity leave, to be taken within 3 months of the child's birth or adoption.",
        ]),
        ("Section 5: Requesting Leave", [
            "5.1 Planned leave must be requested in the HR portal at least 7 days in advance.",
            "5.2 Leave requests are approved by the reporting manager.",
            "5.3 Unplanned leave must be reported to the reporting manager before 10:00 AM on the day of absence.",
        ]),
    ],
}

DISCIPLINARY = {
    "title": "Nimbus Retail - Disciplinary Investigation SOP",
    "header": ["Version: 1.2", "Effective Date: 15 March 2024", "Status: Approved",
               "Classification: RESTRICTED - HR and Audit only", "Policy Owner: Human Resources - Employee Relations"],
    "sections": [
        ("Section 1: Purpose", [
            "1.1 This standard operating procedure describes how allegations of employee misconduct are investigated.",
        ]),
        ("Section 2: Initiating an Investigation", [
            "2.1 An investigation is opened when a written complaint is received by Employee Relations or the Ethics Hotline.",
            "2.2 An investigating officer must be assigned within 3 working days of receiving the complaint.",
        ]),
        ("Section 3: Investigation Timeline", [
            "3.1 The investigation must be completed within 21 working days of the officer being assigned.",
            "3.2 An extension of up to 10 working days may be granted by the Head of HR.",
        ]),
        ("Section 4: Suspension Pending Inquiry", [
            "4.1 An employee may be suspended pending inquiry only with approval from the Head of HR.",
            "4.2 An employee suspended pending inquiry receives 50% of basic salary as subsistence allowance during the suspension.",
        ]),
        ("Section 5: Confidentiality and Records", [
            "5.1 Investigation records are retained for 7 years and are accessible only to Employee Relations and Internal Audit.",
            "5.2 The identity of the complainant must not be disclosed to the employee under investigation.",
        ]),
    ],
}

REMOTE = {
    "title": "Nimbus Retail - Remote Work Guidelines",
    "header": ["Draft prepared by: IT and Administration", "(No version number or effective date recorded)"],
    "sections": [
        ("Section 1: Eligibility", [
            "1.1 Employees whose roles do not require on-site presence may work remotely up to 2 days per week with manager approval.",
        ]),
        ("Section 2: Equipment", [
            "2.1 The company provides a laptop and headset to remote-eligible employees.",
            "2.2 Employees must connect to company systems only through the corporate VPN.",
        ]),
        ("Section 3: Reimbursement", [
            "3.1 Remote-eligible employees may claim home internet charges up to INR 1,000 per month.",
        ]),
        ("Section 4: Availability", [
            "4.1 Remote employees must be reachable on company chat between 10:00 AM and 6:00 PM on working days.",
        ]),
    ],
}


def write_pdf(doc: dict, path: Path) -> None:
    parts = [f"<p style='font-size:8pt;color:#888'>{DISCLAIMER}</p>", f"<h1>{doc['title']}</h1>"]
    parts += [f"<p><b>{h}</b></p>" for h in doc["header"]]
    for heading, clauses in doc["sections"]:
        parts.append(f"<h2>{heading}</h2>")
        parts += [f"<p>{c}</p>" for c in clauses]
    css = "body{font-family:sans-serif;font-size:11pt;} h1{font-size:18pt;} h2{font-size:13pt;margin-top:14pt;} p{margin:4pt 0;}"
    story = pymupdf.Story(html="".join(parts), user_css=css)
    writer = pymupdf.DocumentWriter(str(path))
    # A5-sized pages so multi-page citations are realistic
    mediabox = pymupdf.paper_rect("a5")
    where = mediabox + (40, 40, -40, -40)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()


def write_docx(doc: dict, path: Path) -> None:
    d = Document()
    d.add_paragraph(DISCLAIMER)
    d.add_heading(doc["title"], level=0)
    for h in doc["header"]:
        d.add_paragraph(h)
    for heading, clauses in doc["sections"]:
        d.add_heading(heading, level=1)
        for c in clauses:
            d.add_paragraph(c)
    d.save(path)


def write_txt(doc: dict, path: Path) -> None:
    lines = [DISCLAIMER, "", doc["title"].upper(), *doc["header"], ""]
    for heading, clauses in doc["sections"]:
        lines += [heading, *clauses, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


write_pdf(TRAVEL_V1, SYN / "travel_expense_policy_v1.pdf")
write_docx(TRAVEL_V2, SYN / "travel_expense_policy_v2.docx")
write_txt(LEAVE, SYN / "leave_policy_v3.1.txt")
write_pdf(DISCIPLINARY, SYN / "disciplinary_investigation_sop.pdf")
write_docx(REMOTE, SYN / "remote_work_guidelines.docx")

metadata = [
    {"filename": "synthetic/travel_expense_policy_v1.pdf", "title": "Travel and Expense Policy",
     "policy_family": "travel_expense", "version": "1.0", "effective_date": "2023-04-01",
     "status": "superseded", "access_level": "public", "source": "synthetic"},
    {"filename": "synthetic/travel_expense_policy_v2.docx", "title": "Travel and Expense Policy",
     "policy_family": "travel_expense", "version": "2.0", "effective_date": "2025-01-01",
     "status": "approved", "access_level": "public", "source": "synthetic"},
    {"filename": "synthetic/leave_policy_v3.1.txt", "title": "Leave Policy",
     "policy_family": "leave", "version": "3.1", "effective_date": "2024-07-01",
     "status": "approved", "access_level": "public", "source": "synthetic"},
    {"filename": "synthetic/disciplinary_investigation_sop.pdf", "title": "Disciplinary Investigation SOP",
     "policy_family": "disciplinary", "version": "1.2", "effective_date": "2024-03-15",
     "status": "approved", "access_level": "restricted", "source": "synthetic"},
    {"filename": "synthetic/remote_work_guidelines.docx", "title": "Remote Work Guidelines",
     "policy_family": "remote_work", "version": "unknown", "effective_date": "unknown",
     "status": "unknown", "access_level": "public", "source": "synthetic"},
    {"filename": "public/dol_fmla_employer_guide.pdf", "title": "The Employer's Guide to the Family and Medical Leave Act",
     "policy_family": "fmla_us", "version": "unknown", "effective_date": "unknown",
     "status": "approved", "access_level": "public", "source": "public",
     "source_url": "https://www.govinfo.gov/content/pkg/GOVPUB-L-PURL-gpo84393/pdf/GOVPUB-L-PURL-gpo84393.pdf",
     "license": "US Government work (public domain)"},
    {"filename": "public/irs_p463.pdf", "title": "IRS Publication 463 - Travel, Gift, and Car Expenses",
     "policy_family": "irs_travel_tax", "version": "2025", "effective_date": "unknown",
     "status": "approved", "access_level": "public", "source": "public",
     "source_url": "https://www.irs.gov/pub/irs-pdf/p463.pdf",
     "license": "US Government work (public domain)"},
]
(OUT / "seed_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
print("done")

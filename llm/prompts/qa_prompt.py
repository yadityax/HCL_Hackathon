QA_PROMPT = """Question:
{question}

Policy passages (the only evidence you may use):
{passages}

{version_notes}

Answer the question following the system rules. Cite passages by their chunk_id."""

PASSAGE_TEMPLATE = """<passage chunk_id="{chunk_id}">
document: {title} | version: {version} | status: {status} | effective date: {effective_date}
section: {section} | pages: {pages}
text:
{text}
</passage>"""

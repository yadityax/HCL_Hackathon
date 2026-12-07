"""Version awareness (FR-04).

Given the retrieved passages, consult the document registry (the source of truth for
status) and:
- flag passages from superseded documents and name the current approved version,
- pull in the best passage from the current approved version when only an older version
  was retrieved, so the model can see the rule that applies today,
- flag documents whose version or approval status is unknown / draft,
- flag documents that are not yet effective,
- flag families with more than one approved version (a registry conflict).

Warnings are produced per document; the API shows only those for documents the answer
actually cites, while the LLM receives all of them as context.
"""
from dataclasses import dataclass, field
from datetime import date

from database.models import DocStatus, DocumentRecord
from database.repositories import DocumentRepository
from retrieval.vector_store import RetrievedChunk, VectorStore, build_where

UNKNOWN = "unknown"


@dataclass
class VersionResolution:
    chunks: list[RetrievedChunk]
    doc_warnings: dict[str, list[str]] = field(default_factory=dict)     # doc_id -> warnings
    family_warnings: dict[str, list[str]] = field(default_factory=dict)  # policy_family -> warnings
    added_chunk_ids: list[str] = field(default_factory=list)

    def all_warnings(self) -> list[str]:
        return self._dedupe([*self.family_warnings.values(), *self.doc_warnings.values()])

    def warnings_for(self, doc_ids: list[str], families: list[str]) -> list[str]:
        return self._dedupe(
            [self.family_warnings.get(f, []) for f in families] + [self.doc_warnings.get(d, []) for d in doc_ids]
        )

    @staticmethod
    def _dedupe(groups: list[list[str]]) -> list[str]:
        return list(dict.fromkeys(w for group in groups for w in group))


def _label(doc: DocumentRecord) -> str:
    version = f"v{doc.version}" if doc.version != UNKNOWN else "(version unknown)"
    return f"'{doc.title}' {version}"


def _date_key(doc: DocumentRecord) -> str:
    return doc.effective_date if doc.effective_date != UNKNOWN else ""


class VersionService:
    def __init__(self, doc_repo: DocumentRepository, vector_store: VectorStore):
        self.doc_repo = doc_repo
        self.vector_store = vector_store

    @staticmethod
    def current_version(family_docs: list[DocumentRecord]) -> DocumentRecord | None:
        """The approved document with the latest known effective date."""
        approved = [d for d in family_docs if d.status == DocStatus.APPROVED]
        return max(approved, key=_date_key) if approved else None

    def resolve(
        self,
        chunks: list[RetrievedChunk],
        query_embedding: list[float],
        access_levels: list[str],
        today: date | None = None,
    ) -> VersionResolution:
        today_iso = (today or date.today()).isoformat()
        result = VersionResolution(chunks=list(chunks))
        retrieved_ids = list(dict.fromkeys(c.doc_id for c in chunks))
        docs = {d.doc_id: d for d in (self.doc_repo.get(i) for i in retrieved_ids) if d is not None}

        for family in dict.fromkeys(d.policy_family for d in docs.values()):
            family_docs = self.doc_repo.list_documents(access_levels=access_levels, policy_family=family)
            current = self.current_version(family_docs)
            approved = [d for d in family_docs if d.status == DocStatus.APPROVED]
            if len(approved) > 1:
                versions = ", ".join(f"v{d.version} (effective {d.effective_date})" for d in approved)
                result.family_warnings[family] = [
                    f"Version conflict: {len(approved)} approved versions of '{current.title}' are registered "
                    f"({versions}). The latest effective version {_label(current)} is treated as current; "
                    f"confirm with the policy owner."
                ]

            for doc in (d for d in docs.values() if d.policy_family == family):
                warnings = result.doc_warnings.setdefault(doc.doc_id, [])
                is_old = doc.status == DocStatus.SUPERSEDED or (
                    current is not None and doc.status == DocStatus.APPROVED and doc.doc_id != current.doc_id
                )
                if is_old and current is not None:
                    warnings.append(
                        f"{_label(doc)} is superseded by {_label(current)} "
                        f"(effective {current.effective_date}); older passages are for reference only."
                    )
                    if current.doc_id not in docs:
                        self._add_current_version_passage(result, current, query_embedding, access_levels)
                elif is_old:
                    warnings.append(f"{_label(doc)} is superseded and no approved replacement is indexed.")
                elif doc.status in (DocStatus.UNKNOWN, DocStatus.DRAFT):
                    warnings.append(
                        f"{_label(doc)} has {doc.status} approval status"
                        + (" and no recorded version" if doc.version == UNKNOWN else "")
                        + "; verify with the policy owner before relying on it."
                    )
                elif doc.version == UNKNOWN or doc.effective_date == UNKNOWN:
                    missing = [n for n, v in (("version", doc.version), ("effective date", doc.effective_date))
                               if v == UNKNOWN]
                    warnings.append(f"{_label(doc)}: {' and '.join(missing)} not recorded.")
                if doc.effective_date != UNKNOWN and doc.effective_date > today_iso:
                    warnings.append(f"{_label(doc)} is not effective until {doc.effective_date}.")
        return result

    def _add_current_version_passage(
        self,
        result: VersionResolution,
        current: DocumentRecord,
        query_embedding: list[float],
        access_levels: list[str],
    ) -> None:
        hits = self.vector_store.search(
            query_embedding, k=1, where=build_where(access_levels=access_levels, doc_ids=[current.doc_id])
        )
        known = {c.chunk_id for c in result.chunks}
        for hit in hits:
            if hit.chunk_id not in known:
                result.chunks.append(hit)
                result.added_chunk_ids.append(hit.chunk_id)

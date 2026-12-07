"""Ingestion pipeline (FR-01, FR-02).

    bytes -> size/type checks -> SHA-256 duplicate check -> save copy to uploads/
          -> parse -> extract + merge metadata -> section-aware chunks
          -> embed -> Chroma (vectors + metadata) -> SQLite `documents` registry

The vector store and the registry are kept consistent: if any step fails, everything
written for that document is rolled back.

CLI (run from project root):
    python -m backend.services.ingestion_service --seed           # index data/sample_policies
    python -m backend.services.ingestion_service --seed --reset   # wipe index + DB first
"""
import argparse
import hashlib
import json
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from backend.core.config import PROJECT_ROOT, Settings, get_settings
from database.db_manager import init_db, reset_db
from database.models import DocumentRecord
from database.repositories import DocumentRepository, new_id
from document_processing import parse_file
from document_processing.chunking import chunk_document
from document_processing.metadata_extractor import extract_metadata, merge_metadata
from document_processing.models import UnsupportedFileTypeError
from retrieval.embeddings import embed_documents
from retrieval.vector_store import VectorStore

logger = logging.getLogger(__name__)

FORM_FIELDS = ("title", "policy_family", "version", "effective_date", "status", "access_level")


class FileTooLargeError(ValueError):
    pass


@dataclass
class IngestionResult:
    document: DocumentRecord
    chunk_count: int
    duplicate: bool = False
    warnings: list[str] = field(default_factory=list)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _relative(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


class IngestionService:
    def __init__(
        self,
        settings: Settings | None = None,
        doc_repo: DocumentRepository | None = None,
        vector_store: VectorStore | None = None,
    ):
        self.settings = settings or get_settings()
        self.settings.ensure_dirs()
        init_db(self.settings.sqlite_path)
        self.doc_repo = doc_repo or DocumentRepository(self.settings.sqlite_path)
        self.vector_store = vector_store or VectorStore(self.settings.chroma_dir, self.settings.chroma_collection)

    # ---------- public API ----------

    def ingest_bytes(
        self,
        filename: str,
        content: bytes,
        form_metadata: dict[str, str | None] | None = None,
        uploaded_by_role: str = "auditor",
        source: str = "upload",
        source_url: str | None = None,
    ) -> IngestionResult:
        """Ingest one uploaded file. Re-uploading identical bytes returns the existing document."""
        filename = Path(filename).name
        suffix = Path(filename).suffix.lower()
        if suffix not in self.settings.allowed_extensions:
            raise UnsupportedFileTypeError(
                f"Unsupported file type '{suffix}'. Allowed: {', '.join(self.settings.allowed_extensions)}"
            )
        if len(content) > self.settings.max_upload_mb * 1024 * 1024:
            raise FileTooLargeError(f"{filename} exceeds the {self.settings.max_upload_mb} MB upload limit")

        file_hash = sha256_bytes(content)
        existing = self.doc_repo.get_by_hash(file_hash)
        if existing:
            return IngestionResult(
                document=existing,
                chunk_count=existing.chunk_count,
                duplicate=True,
                warnings=[f"Identical file already indexed as '{existing.title}' (doc_id={existing.doc_id})."],
            )

        doc_id = new_id()
        stored_path = self.settings.upload_dir / f"{doc_id}{suffix}"
        stored_path.write_bytes(content)
        try:
            return self._index(
                doc_id=doc_id,
                stored_path=stored_path,
                filename=filename,
                file_hash=file_hash,
                form_metadata=form_metadata or {},
                uploaded_by_role=uploaded_by_role,
                source=source,
                source_url=source_url,
            )
        except Exception:
            self.vector_store.delete_document(doc_id)
            self.doc_repo.delete(doc_id)
            stored_path.unlink(missing_ok=True)
            raise

    def ingest_path(self, path: Path | str, **kwargs) -> IngestionResult:
        path = Path(path)
        return self.ingest_bytes(path.name, path.read_bytes(), **kwargs)

    def delete_document(self, doc_id: str) -> bool:
        doc = self.doc_repo.get(doc_id)
        if doc is None:
            return False
        self.vector_store.delete_document(doc_id)
        self.doc_repo.delete(doc_id)
        (PROJECT_ROOT / doc.file_path).unlink(missing_ok=True)
        return True

    def seed_sample_policies(self, reset: bool = False) -> list[IngestionResult]:
        """Index every file listed in data/sample_policies/seed_metadata.json."""
        if reset:
            self.reset_all()
        sample_dir = self.settings.sample_policies_dir
        entries = json.loads((sample_dir / "seed_metadata.json").read_text(encoding="utf-8"))
        results = []
        for entry in entries:
            form = {k: entry.get(k) for k in FORM_FIELDS}
            result = self.ingest_path(
                sample_dir / entry["filename"],
                form_metadata=form,
                uploaded_by_role="system",
                source=entry.get("source", "upload"),
                source_url=entry.get("source_url"),
            )
            results.append(result)
        return results

    def reset_all(self) -> None:
        """Wipe the vector index, the SQLite DB and stored uploads."""
        self.vector_store.reset()
        reset_db(self.settings.sqlite_path)
        for f in self.settings.upload_dir.iterdir():
            if f.is_file() and f.name != ".gitkeep":
                f.unlink()

    # ---------- internals ----------

    def _index(
        self,
        doc_id: str,
        stored_path: Path,
        filename: str,
        file_hash: str,
        form_metadata: dict[str, str | None],
        uploaded_by_role: str,
        source: str,
        source_url: str | None,
    ) -> IngestionResult:
        parsed = parse_file(stored_path)
        parsed.filename = filename  # keep the original name for metadata and citations

        final_meta, warnings = merge_metadata(form_metadata, extract_metadata(parsed), filename)
        final_meta["source"] = source

        chunks = chunk_document(
            parsed,
            doc_id=doc_id,
            doc_metadata=final_meta,
            chunk_size=self.settings.chunk_size,
            chunk_overlap=self.settings.chunk_overlap,
        )
        if not chunks:
            raise ValueError(f"{filename}: no indexable text after parsing")

        embeddings = embed_documents([c.embedding_text for c in chunks], self.settings.embedding_model)
        self.vector_store.add_chunks(chunks, embeddings)

        record = DocumentRecord(
            doc_id=doc_id,
            title=final_meta["title"],
            policy_family=final_meta["policy_family"],
            version=final_meta["version"],
            effective_date=final_meta["effective_date"],
            status=final_meta["status"],
            access_level=final_meta["access_level"],
            filename=filename,
            file_path=_relative(stored_path),
            file_type=parsed.file_type,
            file_hash=file_hash,
            source=source,
            source_url=source_url,
            page_count=parsed.page_count,
            chunk_count=len(chunks),
            uploaded_by_role=uploaded_by_role,
        )
        self.doc_repo.insert(record)
        logger.info("Indexed %s as %s (%d chunks)", filename, doc_id, len(chunks))
        return IngestionResult(document=record, chunk_count=len(chunks), warnings=warnings)


def _main() -> None:
    parser = argparse.ArgumentParser(description="Index policy documents")
    parser.add_argument("--seed", action="store_true", help="index data/sample_policies")
    parser.add_argument("--reset", action="store_true", help="wipe index and DB before seeding")
    parser.add_argument("files", nargs="*", help="extra files to ingest")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    service = IngestionService()
    results: list[IngestionResult] = []
    if args.seed:
        results += service.seed_sample_policies(reset=args.reset)
    for f in args.files:
        results.append(service.ingest_path(f))

    for r in results:
        d = r.document
        flag = "duplicate" if r.duplicate else "indexed"
        print(f"[{flag:9}] {d.title[:45]:45} v{d.version:8} {d.status:10} {d.access_level:10} "
              f"chunks={r.chunk_count:4}  doc_id={d.doc_id}")
        for w in r.warnings:
            print(f"             ! {w}")
    print(f"\nTotal chunks in vector store: {service.vector_store.count()}")


if __name__ == "__main__":
    _main()

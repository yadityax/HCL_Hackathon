from pydantic import BaseModel, Field

from database.models import DocumentRecord


class DocumentOut(BaseModel):
    """Public view of a registry row (storage path and hash are internal)."""

    doc_id: str
    title: str
    policy_family: str
    version: str
    effective_date: str
    status: str
    access_level: str
    filename: str
    file_type: str
    source: str
    source_url: str | None = None
    page_count: int
    chunk_count: int
    uploaded_at: str

    @classmethod
    def from_record(cls, record: DocumentRecord) -> "DocumentOut":
        return cls.model_validate(record.model_dump(mode="json"))


class UploadResponse(BaseModel):
    document: DocumentOut
    chunk_count: int
    duplicate: bool
    warnings: list[str] = Field(default_factory=list)


class DocumentList(BaseModel):
    documents: list[DocumentOut]
    count: int

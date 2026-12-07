from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=20, description="Override the default number of passages.")
    doc_ids: list[str] | None = Field(default=None, description="Optionally limit the search to these documents.")

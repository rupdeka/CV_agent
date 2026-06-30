from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DocumentInfo(BaseModel):
    doc_id: str
    filename: str
    sha256: str
    num_chunks: int
    created_at: str


class IngestResponse(BaseModel):
    ingested: list[DocumentInfo]


class Citation(BaseModel):
    doc_id: str
    filename: str
    chunk_id: str
    page: int | None = None
    start_char: int | None = None
    end_char: int | None = None
    snippet: str
    score: float | None = None


class AskRequest(BaseModel):
    query: str = Field(min_length=1)
    include_global_knowledge: bool = False
    top_k: int = Field(default=6, ge=1, le=20)
    model: str = Field(default="llama3")


class AskResponse(BaseModel):
    answer: str
    mode: Literal["grounded", "grounded_plus_general"]
    citations: list[Citation]
    refusal: bool = False


class SyncStatus(BaseModel):
    sync_folder: str
    last_sync_at: str | None = None
    last_error: str | None = None

